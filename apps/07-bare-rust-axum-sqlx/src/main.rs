#[path = "../../shared/rust/chirps.rs"]
mod contract;

use axum::extract::{Path, Query, State, rejection::JsonRejection};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::{Json, Router, routing::get};
use chrono::{DateTime, SecondsFormat, Utc};
use serde::Deserialize;
use serde_json::json;
use sqlx::postgres::{PgConnectOptions, PgPoolOptions, PgRow};
use sqlx::{ConnectOptions, PgPool, Row};
use tokio::signal::unix::{SignalKind, signal};

use contract::{Author, Item};

const FEED: &str = include_str!("../../../db/sql/feed.sql");
const FEED_CURSOR: &str = include_str!("../../../db/sql/feed_cursor.sql");
const DETAIL: &str = include_str!("../../../db/sql/detail.sql");
const CREATE: &str = include_str!("../../../db/sql/create.sql");

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let options = std::env::var("DATABASE_URL")?
        .parse::<PgConnectOptions>()?
        .disable_statement_logging();
    let pool = PgPoolOptions::new()
        .max_connections(20)
        .test_before_acquire(false)
        .idle_timeout(None)
        .max_lifetime(None)
        .connect_with(options)
        .await?;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:8080").await?;
    let api = Router::new()
        .route("/health", get(async || Json(json!({ "ok": true }))))
        .route("/api/v1/chirps", get(index).post(store))
        .route("/api/v1/chirps/{id}", get(show))
        .with_state(pool.clone());
    let mut term = signal(SignalKind::terminate())?;
    axum::serve(listener, api)
        .with_graceful_shutdown(async move {
            tokio::select! {
                _ = term.recv() => {},
                _ = tokio::signal::ctrl_c() => {},
            }
        })
        .await?;
    pool.close().await;
    Ok(())
}

#[derive(Deserialize)]
struct Feed {
    limit: Option<String>,
    cursor: Option<String>,
}

async fn index(State(pool): State<PgPool>, Query(feed): Query<Feed>) -> Result<Response, ApiError> {
    let limit = contract::limit(feed.limit.as_deref().unwrap_or_default());
    let fetch_size = (limit + 1) as i64;
    let query = match feed.cursor.as_deref().and_then(contract::id) {
        Some(id) => sqlx::query(FEED_CURSOR).bind(id).bind(fetch_size),
        None => sqlx::query(FEED).bind(fetch_size),
    };
    let items = query.try_map(item).fetch_all(&pool).await?;
    Ok(Json(contract::page(items, limit)).into_response())
}

async fn show(State(pool): State<PgPool>, Path(id): Path<String>) -> Result<Response, ApiError> {
    let id = contract::id(&id).ok_or(ApiError(StatusCode::NOT_FOUND, "not_found"))?;
    let chirp = sqlx::query(DETAIL)
        .bind(id)
        .try_map(item)
        .fetch_one(&pool)
        .await?;
    Ok(Json(chirp).into_response())
}

#[derive(Deserialize)]
struct StoreChirp {
    author_id: i64,
    body: String,
}

async fn store(
    State(pool): State<PgPool>,
    input: Result<Json<StoreChirp>, JsonRejection>,
) -> Result<Response, ApiError> {
    let invalid = ApiError(StatusCode::UNPROCESSABLE_ENTITY, "validation");
    let Json(input) = input.map_err(|_| invalid)?;
    let body = input.body.trim();
    if input.author_id <= 0 || !contract::valid_body(body) {
        return Err(invalid);
    }
    let chirp = sqlx::query(CREATE)
        .bind(input.author_id)
        .bind(body)
        .try_map(item)
        .fetch_one(&pool)
        .await?;
    Ok((StatusCode::CREATED, Json(chirp)).into_response())
}

fn item(row: PgRow) -> Result<Item, sqlx::Error> {
    let created_at: DateTime<Utc> = row.try_get("created_at")?;
    Ok(Item {
        id: row.try_get("id")?,
        body: row.try_get("body")?,
        created_at: created_at.to_rfc3339_opts(SecondsFormat::Secs, true),
        author: Author {
            id: row.try_get("author_id")?,
            name: row.try_get("author_name")?,
            handle: row.try_get("author_handle")?,
        },
    })
}

#[derive(Clone, Copy)]
struct ApiError(StatusCode, &'static str);

impl From<sqlx::Error> for ApiError {
    fn from(error: sqlx::Error) -> Self {
        match error {
            sqlx::Error::RowNotFound => Self(StatusCode::NOT_FOUND, "not_found"),
            sqlx::Error::Database(ref error) if error.is_foreign_key_violation() => {
                Self(StatusCode::UNPROCESSABLE_ENTITY, "validation")
            }
            error => {
                eprintln!("{error}");
                Self(StatusCode::INTERNAL_SERVER_ERROR, "server_error")
            }
        }
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.0, Json(json!({ "error": self.1 }))).into_response()
    }
}
