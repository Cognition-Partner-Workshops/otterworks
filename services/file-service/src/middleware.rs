use actix_web::dev::{Service, ServiceRequest, ServiceResponse, Transform};
use actix_web::Error;
use futures_util::future::{ok, LocalBoxFuture, Ready};
use opentelemetry::trace::{FutureExt as OtelFutureExt, SpanKind, TraceContextExt, Tracer};
use opentelemetry::KeyValue;
use std::task::{Context, Poll};
use uuid::Uuid;

use lazy_static::lazy_static;
use prometheus::{
    register_histogram_vec, register_int_counter_vec, Encoder, HistogramVec, IntCounterVec,
    TextEncoder,
};

use crate::telemetry;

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
        let parent_cx = telemetry::extract_context(req.headers());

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
        let tracer = opentelemetry::global::tracer("file-service");
        let otel_span = tracer
            .span_builder(format!("{} {}", method, path))
            .with_kind(SpanKind::Server)
            .with_attributes(vec![
                KeyValue::new("http.request.method", method.clone()),
                KeyValue::new("http.route", path.clone()),
            ])
            .start_with_context(&tracer, &parent_cx);
        let otel_cx = parent_cx.with_span(otel_span);
        let start = std::time::Instant::now();

        let fut = self.service.call(req).with_context(otel_cx.clone());

        Box::pin(async move {
            let res = fut.await?;
            let elapsed = start.elapsed().as_secs_f64();
            let status_code = res.status().as_u16();
            let status = status_code.to_string();

            HTTP_REQUESTS_TOTAL
                .with_label_values(&[&method, &path, &status])
                .inc();
            HTTP_REQUEST_DURATION
                .with_label_values(&[&method, &path])
                .observe(elapsed);

            let meter = opentelemetry::global::meter("file-service");
            let attrs = [
                KeyValue::new("http.request.method", method.clone()),
                KeyValue::new("http.route", path.clone()),
                KeyValue::new("http.response.status_code", status.clone()),
            ];
            meter
                .u64_counter("http.server.requests")
                .build()
                .add(1, &attrs);
            meter
                .f64_histogram("http.server.request.duration")
                .with_unit("s")
                .build()
                .record(elapsed, &attrs);

            {
                let _otel_guard = otel_cx.clone().attach();
                tracing::info!(
                    request_id = %request_id,
                    method = %method,
                    path = %path,
                    status = %status,
                    duration_ms = %(elapsed * 1000.0),
                    "Request completed"
                );
            }
            otel_cx.span().set_attribute(KeyValue::new(
                "http.response.status_code",
                status_code as i64,
            ));
            otel_cx.span().end();

            Ok(res)
        })
    }
}
