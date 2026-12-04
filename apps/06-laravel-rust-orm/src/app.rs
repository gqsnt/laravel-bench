use laravel::{Application, foundation::ApplicationBuilder};

use crate::routes;

pub fn configure() -> ApplicationBuilder {
    Application::configure().with_routing(|routing, _| {
        routing
            .api(routes::api::routes)
            .api_prefix("/api/v1")
            .routes(routes::api::health);
    })
}
