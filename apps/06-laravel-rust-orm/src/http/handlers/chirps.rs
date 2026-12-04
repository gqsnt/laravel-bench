use laravel::db::is_foreign_key_violation;
use laravel::model::create;
use laravel::prelude::*;
use laravel::time::Dates;
use laravel::validation::Validate;
use serde_json::json;

use crate::contract::{self, Item};
use crate::models::Chirp;

#[laravel::query]
pub struct Feed {
    pub limit: Option<String>,
    pub cursor: Option<String>,
}

#[laravel::input(fills = Chirp)]
#[validate(anyone)]
pub struct StoreChirp {
    #[validate(min_value(1))]
    pub author_id: i64,
    #[validate(required, max_length(280))]
    pub body: String,
}

pub async fn index(Query(feed): Query<Feed>) -> laravel::Result<Response> {
    let limit = contract::limit(feed.limit.as_deref().unwrap_or_default());
    let mut query = Chirp::query()
        .with(Chirp::author)
        .order_by(Chirp::id.desc())
        .limit((limit + 1) as u64);
    if let Some(cursor) = feed.cursor.as_deref().and_then(contract::id) {
        query = query.filter(Chirp::id.lt(cursor));
    }
    let chirps = query.get().await?;
    let items = chirps.into_iter().map(item).collect();
    Ok(Json(contract::page(items, limit)).into_response())
}

pub async fn show(Params(id): Params<String>) -> laravel::Result<Response> {
    if let Some(id) = contract::id(&id)
        && let Some(chirp) = Chirp::query().with(Chirp::author).find(id).await?
    {
        return Ok(Json(item(chirp)).into_response());
    }
    Ok(error(StatusCode::NOT_FOUND, "not_found"))
}

pub async fn store(request: Request) -> laravel::Result<Response> {
    let Some(mut form) = request
        .content()
        .and_then(|bytes| serde_json::from_slice::<StoreChirp>(bytes).ok())
    else {
        return Ok(error(StatusCode::UNPROCESSABLE_ENTITY, "validation"));
    };
    form.body = form.body.trim().to_owned();
    if !contract::valid_body(&form.body) || form.validate().await.is_err() {
        return Ok(error(StatusCode::UNPROCESSABLE_ENTITY, "validation"));
    }
    let mut chirp = match create!(Chirp { ..form }).await {
        Ok(chirp) => chirp,
        Err(err) if is_foreign_key_violation(&err) => {
            return Ok(error(StatusCode::UNPROCESSABLE_ENTITY, "validation"));
        }
        Err(err) => return Err(err),
    };
    chirp.load(Chirp::author).await?;
    Ok((StatusCode::CREATED, Json(item(chirp))).into_response())
}

fn item(chirp: Chirp) -> Item {
    Item {
        id: chirp.id,
        body: chirp.body,
        created_at: chirp.created_at.format("%Y-%m-%dT%H:%M:%SZ"),
        author: contract::Author {
            id: chirp.author.id,
            name: chirp.author.name.clone(),
            handle: chirp.author.handle.clone(),
        },
    }
}

fn error(status: StatusCode, message: &'static str) -> Response {
    (status, Json(json!({ "error": message }))).into_response()
}
