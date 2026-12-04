mod app;
#[path = "../../shared/rust/chirps.rs"]
mod contract;
mod http;
mod models;
mod routes;

pub use app::configure;
