use actix_web::body::{EitherBody, MessageBody};
use actix_web::dev::{Service, ServiceRequest, ServiceResponse, Transform};
use actix_web::{middleware::Next, web, Error, HttpResponse};
use futures_util::future::{ok, LocalBoxFuture, Ready};
use lazy_static::lazy_static;
use prometheus::{
    register_histogram_vec, register_int_counter_vec, Encoder, HistogramVec, IntCounterVec,
    TextEncoder,
};
use std::task::{Context, Poll};
use subtle::ConstantTimeEq;
use uuid::Uuid;

pub struct BackendAuth(pub String);

pub async fn require_backend_auth<B: MessageBody>(
    req: ServiceRequest,
    next: Next<B>,
) -> Result<ServiceResponse<EitherBody<B>>, Error> {
    let authorized = req
        .app_data::<web::Data<BackendAuth>>()
        .is_some_and(|auth| {
            !auth.0.is_empty()
                && req
                    .headers()
                    .get("X-Gateway-Backend-Token")
                    .is_some_and(|header| bool::from(auth.0.as_bytes().ct_eq(header.as_bytes())))
        });
    if !authorized {
        return Ok(req
            .into_response(HttpResponse::Unauthorized().finish())
            .map_into_right_body());
    }
    Ok(next.call(req).await?.map_into_left_body())
}

#[cfg(test)]
mod auth_tests {
    use super::*;
    use actix_web::{http::StatusCode, middleware::from_fn, test, App, HttpRequest};

    #[actix_rt::test]
    async fn file_routes_require_authenticated_backend_identity() {
        for (configured, supplied, expected) in [
            ("backend-test-token", None, StatusCode::UNAUTHORIZED),
            (
                "backend-test-token",
                Some("wrong"),
                StatusCode::UNAUTHORIZED,
            ),
            ("", Some(""), StatusCode::UNAUTHORIZED),
            (
                "backend-test-token",
                Some("backend-test-token"),
                StatusCode::OK,
            ),
        ] {
            let app = test::init_service(
                App::new()
                    .app_data(web::Data::new(BackendAuth(configured.into())))
                    .service(
                        web::scope("/api/v1/files")
                            .wrap(from_fn(require_backend_auth))
                            .route(
                                "",
                                web::get().to(|req: HttpRequest| async move {
                                    HttpResponse::Ok().body(
                                        req.headers()
                                            .get("X-User-ID")
                                            .unwrap()
                                            .to_str()
                                            .unwrap()
                                            .to_owned(),
                                    )
                                }),
                            ),
                    ),
            )
            .await;
            let mut request = test::TestRequest::get()
                .uri("/api/v1/files")
                .insert_header(("X-User-ID", "test-user"));
            if let Some(token) = supplied {
                request = request.insert_header(("X-Gateway-Backend-Token", token));
            }
            let response = test::call_service(&app, request.to_request()).await;
            assert_eq!(response.status(), expected);
            if expected == StatusCode::OK {
                assert_eq!(test::read_body(response).await, "test-user");
            }
        }
    }
}

lazy_static! {
    pub static ref HTTP_REQUESTS_TOTAL: IntCounterVec = register_int_counter_vec!(
        "http_requests_total",
        "Total HTTP requests",
        &["method", "path", "status"]
    )
    .expect("metric can be created");
    pub static ref HTTP_REQUEST_DURATION: HistogramVec = register_histogram_vec!(
        "http_request_duration_seconds",
        "HTTP request duration in seconds",
        &["method", "path"],
        vec![0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0]
    )
    .expect("metric can be created");
}

pub fn render_metrics() -> String {
    let encoder = TextEncoder::new();
    let metric_families = prometheus::gather();
    let mut buffer = Vec::new();
    encoder.encode(&metric_families, &mut buffer).unwrap();
    String::from_utf8(buffer).unwrap()
}

// -- Request ID Middleware --

pub struct RequestId;

impl<S, B> Transform<S, ServiceRequest> for RequestId
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error>,
    S::Future: 'static,
    B: 'static,
{
    type Response = ServiceResponse<B>;
    type Error = Error;
    type Transform = RequestIdMiddleware<S>;
    type InitError = ();
    type Future = Ready<Result<Self::Transform, Self::InitError>>;

    fn new_transform(&self, service: S) -> Self::Future {
        ok(RequestIdMiddleware { service })
    }
}

pub struct RequestIdMiddleware<S> {
    service: S,
}

impl<S, B> Service<ServiceRequest> for RequestIdMiddleware<S>
where
    S: Service<ServiceRequest, Response = ServiceResponse<B>, Error = Error>,
    S::Future: 'static,
    B: 'static,
{
    type Response = ServiceResponse<B>;
    type Error = Error;
    type Future = LocalBoxFuture<'static, Result<Self::Response, Self::Error>>;

    fn poll_ready(&self, cx: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        self.service.poll_ready(cx)
    }

    fn call(&self, req: ServiceRequest) -> Self::Future {
        let request_id = req
            .headers()
            .get("x-request-id")
            .and_then(|v| v.to_str().ok())
            .map(|s| s.to_string())
            .unwrap_or_else(|| Uuid::new_v4().to_string());

        let method = req.method().to_string();
        let path = req
            .match_pattern()
            .unwrap_or_else(|| "unmatched".to_string());
        let start = std::time::Instant::now();

        let fut = self.service.call(req);

        Box::pin(async move {
            let res = fut.await?;
            let elapsed = start.elapsed().as_secs_f64();
            let status = res.status().as_u16().to_string();

            HTTP_REQUESTS_TOTAL
                .with_label_values(&[&method, &path, &status])
                .inc();
            HTTP_REQUEST_DURATION
                .with_label_values(&[&method, &path])
                .observe(elapsed);

            tracing::info!(
                request_id = %request_id,
                method = %method,
                path = %path,
                status = %status,
                duration_ms = %(elapsed * 1000.0),
                "Request completed"
            );

            Ok(res)
        })
    }
}
