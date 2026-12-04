use laravel::prelude::*;
use serde_json::json;

use crate::http::handlers::chirps;

pub fn routes(route: &mut Router) {
    route.get("/chirps", chirps::index);
    route.get("/chirps/{id}", chirps::show);
    route.post("/chirps", chirps::store);
}

pub fn health(route: &mut Router) {
    route.get("/health", async || Json(json!({ "ok": true })));
}
