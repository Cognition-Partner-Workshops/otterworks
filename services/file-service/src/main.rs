#![allow(dead_code)]

use actix_web::{middleware as actix_middleware, web, App, HttpServer};
use std::io;
use tracing_subscriber::{layer::SubscriberExt, util::SubscriberInitExt};

mod config;
mod errors;
mod events;
mod handlers;
mod metadata;
mod middleware;
mod models;
mod storage;

fn redis_url(host: Option<&str>, port: &str) -> io::Result<String> {
    let host = host
        .map(str::trim)
        .filter(|host| !host.is_empty())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "REDIS_HOST must be set"))?;
    Ok(format!("redis://{host}:{port}"))
}

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    dotenvy::dotenv().ok();

    tracing_subscriber::registry()
        .with(tracing_subscriber::EnvFilter::new(
            std::env::var("RUST_LOG")
                .unwrap_or_else(|_| "file_service=debug,actix_web=info".into()),
        ))
        .with(tracing_subscriber::fmt::layer().json())
        .init();

    let redis_host = std::env::var("REDIS_HOST").ok();
    let redis_port = std::env::var("REDIS_PORT").unwrap_or_else(|_| "6379".into());
    let redis_url = redis_url(redis_host.as_deref(), &redis_port)?;

    let app_config = config::AppConfig::from_env();
    let s3_client = storage::S3Client::new(&app_config.aws).await;
    let meta_client = metadata::MetadataClient::new(&app_config.aws).await;
    let event_publisher = events::EventPublisher::new(&app_config.sns, &app_config.aws).await;

    let redis_client = redis::Client::open(redis_url).expect("invalid Redis URL");
    let redis_cm = redis::aio::ConnectionManager::new(redis_client)
        .await
        .expect("failed to connect to Redis");

    let port = app_config.server.port;
    tracing::info!(port = %port, "File Service starting");

    let config_data = web::Data::new(app_config);
    let s3_data = web::Data::new(s3_client);
    let meta_data = web::Data::new(meta_client);
    let events_data = web::Data::new(event_publisher);
    let redis_data = web::Data::new(redis_cm);

    HttpServer::new(move || {
        App::new()
            .wrap(tracing_actix_web::TracingLogger::default())
            .wrap(actix_middleware::Compress::default())
            .wrap(middleware::RequestId)
            .app_data(config_data.clone())
            .app_data(s3_data.clone())
            .app_data(meta_data.clone())
            .app_data(events_data.clone())
            .app_data(redis_data.clone())
            .route("/health", web::get().to(handlers::health))
            .route("/metrics", web::get().to(handlers::metrics))
            .service(
                web::scope("/api/v1/files")
                    .route("/upload", web::post().to(handlers::upload_file))
                    .route("/shared", web::get().to(handlers::list_shared_files))
                    .route("/trash", web::get().to(handlers::list_trashed))
                    .route("/activity", web::get().to(handlers::list_activity))
                    .route("", web::get().to(handlers::list_files))
                    .route("/{file_id}", web::get().to(handlers::get_file_metadata))
                    .route("/{file_id}", web::delete().to(handlers::delete_file))
                    .route(
                        "/{file_id}/download",
                        web::get().to(handlers::download_file),
                    )
                    .route("/{file_id}/move", web::put().to(handlers::move_file))
                    .route("/{file_id}/rename", web::patch().to(handlers::rename_file))
                    .route(
                        "/{file_id}/versions",
                        web::get().to(handlers::list_versions),
                    )
                    .route("/{file_id}/trash", web::post().to(handlers::trash_file))
                    .route("/{file_id}/restore", web::post().to(handlers::restore_file))
                    .route("/{file_id}/share", web::post().to(handlers::share_file))
                    .route(
                        "/{file_id}/share/{user_id}",
                        web::delete().to(handlers::remove_share),
                    ),
            )
            .service(
                web::scope("/api/v1/folders")
                    .route("", web::get().to(handlers::list_folders))
                    .route("", web::post().to(handlers::create_folder))
                    .route("/{folder_id}", web::get().to(handlers::get_folder))
                    .route("/{folder_id}", web::put().to(handlers::update_folder))
                    .route("/{folder_id}", web::delete().to(handlers::delete_folder)),
            )
    })
    .bind(format!("0.0.0.0:{port}"))?
    .run()
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn redis_host_is_required() {
        for host in [None, Some(""), Some("  ")] {
            let error = redis_url(host, "6379").unwrap_err();
            assert_eq!(error.kind(), io::ErrorKind::InvalidInput);
            assert_eq!(error.to_string(), "REDIS_HOST must be set");
        }
    }

    #[test]
    fn redis_url_uses_the_configured_host_and_port() {
        assert_eq!(
            redis_url(Some("redis"), "6380").unwrap(),
            "redis://redis:6380"
        );
    }
}
