use std::collections::HashMap;
use std::env;

use opentelemetry::propagation::TextMapCompositePropagator;
use opentelemetry::trace::TracerProvider as _;
use opentelemetry::{global, KeyValue};
use opentelemetry_appender_tracing::layer::OpenTelemetryTracingBridge;
use opentelemetry_otlp::{LogExporter, MetricExporter, Protocol, SpanExporter, WithExportConfig};
use opentelemetry_sdk::logs::LoggerProvider;
use opentelemetry_sdk::metrics::{PeriodicReader, SdkMeterProvider};
use opentelemetry_sdk::propagation::{BaggagePropagator, TraceContextPropagator};
use opentelemetry_sdk::resource::{EnvResourceDetector, ResourceDetector};
use opentelemetry_sdk::trace::TracerProvider;
use opentelemetry_sdk::{runtime, Resource};
use tracing_subscriber::layer::SubscriberExt;
use tracing_subscriber::util::SubscriberInitExt;

pub struct TelemetryGuard {
    tracer_provider: Option<TracerProvider>,
    meter_provider: Option<SdkMeterProvider>,
    logger_provider: Option<LoggerProvider>,
}

impl TelemetryGuard {
    pub fn shutdown(mut self) {
        if let Some(tp) = self.tracer_provider.take() {
            let _ = tp.shutdown();
        }
        if let Some(mp) = self.meter_provider.take() {
            let _ = mp.shutdown();
        }
        if let Some(lp) = self.logger_provider.take() {
            let _ = lp.shutdown();
        }
    }
}

pub fn otel_enabled() -> bool {
    if env::var("OTEL_SDK_DISABLED")
        .map(|v| v.eq_ignore_ascii_case("true"))
        .unwrap_or(false)
    {
        return false;
    }
    env::var("OTEL_EXPORTER_OTLP_ENDPOINT")
        .map(|v| !v.is_empty())
        .unwrap_or(false)
        || env::var("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
            .map(|v| !v.is_empty())
            .unwrap_or(false)
        || env::var("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")
            .map(|v| !v.is_empty())
            .unwrap_or(false)
        || env::var("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT")
            .map(|v| !v.is_empty())
            .unwrap_or(false)
}

fn build_resource(service_name: &str) -> Resource {
    let resolved_name = env::var("OTEL_SERVICE_NAME")
        .ok()
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| service_name.to_string());

    let defaults = Resource::new(vec![
        KeyValue::new("service.name", resolved_name),
        KeyValue::new("service.namespace", "otterworks"),
        KeyValue::new("deployment.environment", "clickhouse"),
    ]);
    let env_res = EnvResourceDetector::new().detect(std::time::Duration::from_secs(1));
    defaults.merge(&env_res)
}

fn signal_endpoint(signal_env: &str, suffix: &str) -> Option<String> {
    if let Ok(ep) = env::var(signal_env) {
        if !ep.is_empty() {
            return Some(ep);
        }
    }
    let base = env::var("OTEL_EXPORTER_OTLP_ENDPOINT").ok()?;
    if base.is_empty() {
        return None;
    }
    Some(format!("{}{}", base.trim_end_matches('/'), suffix))
}

pub fn init_telemetry(service_name: &str) -> TelemetryGuard {
    global::set_text_map_propagator(TextMapCompositePropagator::new(vec![
        Box::new(TraceContextPropagator::new()),
        Box::new(BaggagePropagator::new()),
    ]));

    let env_filter = tracing_subscriber::EnvFilter::new(
        env::var("RUST_LOG").unwrap_or_else(|_| "file_service=debug,actix_web=info".into()),
    );

    if !otel_enabled() {
        tracing_subscriber::registry()
            .with(env_filter)
            .with(tracing_subscriber::fmt::layer().json())
            .init();
        return TelemetryGuard {
            tracer_provider: None,
            meter_provider: None,
            logger_provider: None,
        };
    }

    let resource = build_resource(service_name);

    let tracer_provider = signal_endpoint("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "/v1/traces")
        .and_then(|endpoint| {
            SpanExporter::builder()
                .with_http()
                .with_protocol(Protocol::HttpBinary)
                .with_endpoint(endpoint)
                .build()
                .ok()
        })
        .map(|exporter| {
            let tp = TracerProvider::builder()
                .with_resource(resource.clone())
                .with_batch_exporter(exporter, runtime::Tokio)
                .build();
            global::set_tracer_provider(tp.clone());
            tp
        });

    let meter_provider = signal_endpoint("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT", "/v1/metrics")
        .and_then(|endpoint| {
            MetricExporter::builder()
                .with_http()
                .with_protocol(Protocol::HttpBinary)
                .with_endpoint(endpoint)
                .build()
                .ok()
        })
        .map(|exporter| {
            let reader = PeriodicReader::builder(exporter, runtime::Tokio).build();
            let mp = SdkMeterProvider::builder()
                .with_resource(resource.clone())
                .with_reader(reader)
                .build();
            global::set_meter_provider(mp.clone());
            mp
        });

    let logger_provider = signal_endpoint("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "/v1/logs")
        .and_then(|endpoint| {
            LogExporter::builder()
                .with_http()
                .with_protocol(Protocol::HttpBinary)
                .with_endpoint(endpoint)
                .build()
                .ok()
        })
        .map(|exporter| {
            LoggerProvider::builder()
                .with_resource(resource.clone())
                .with_batch_exporter(exporter, runtime::Tokio)
                .build()
        });

    let otel_trace_layer = tracer_provider
        .as_ref()
        .map(|tp| tracing_opentelemetry::layer().with_tracer(tp.tracer(service_name.to_string())));

    let otel_log_layer = logger_provider
        .as_ref()
        .map(OpenTelemetryTracingBridge::new);

    tracing_subscriber::registry()
        .with(env_filter)
        .with(tracing_subscriber::fmt::layer().json())
        .with(otel_trace_layer)
        .with(otel_log_layer)
        .init();

    TelemetryGuard {
        tracer_provider,
        meter_provider,
        logger_provider,
    }
}

pub struct HeaderMapExtractor<'a>(pub &'a actix_web::http::header::HeaderMap);

impl<'a> opentelemetry::propagation::Extractor for HeaderMapExtractor<'a> {
    fn get(&self, key: &str) -> Option<&str> {
        self.0.get(key).and_then(|v| v.to_str().ok())
    }

    fn keys(&self) -> Vec<&str> {
        self.0.keys().map(|k| k.as_str()).collect()
    }
}

pub fn extract_context(headers: &actix_web::http::header::HeaderMap) -> opentelemetry::Context {
    global::get_text_map_propagator(|propagator| {
        propagator.extract(&HeaderMapExtractor(headers))
    })
}

pub fn extract_from_map(map: &HashMap<String, String>) -> opentelemetry::Context {
    global::get_text_map_propagator(|propagator| propagator.extract(map))
}

#[cfg(test)]
mod tests {
    use super::*;
    use opentelemetry::trace::TraceContextExt;

    #[test]
    fn test_w3c_traceparent_extraction() {
        global::set_text_map_propagator(TextMapCompositePropagator::new(vec![
            Box::new(TraceContextPropagator::new()),
            Box::new(BaggagePropagator::new()),
        ]));

        let mut headers = HashMap::new();
        headers.insert(
            "traceparent".to_string(),
            "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01".to_string(),
        );
        let cx = extract_from_map(&headers);
        let span_cx = cx.span().span_context().clone();
        assert!(span_cx.is_valid());
        assert_eq!(
            span_cx.trace_id().to_string(),
            "4bf92f3577b34da6a3ce929d0e0e4736"
        );
        assert_eq!(span_cx.span_id().to_string(), "00f067aa0ba902b7");
    }
}
