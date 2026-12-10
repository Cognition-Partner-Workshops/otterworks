package telemetry

import (
	"context"
	"errors"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/rs/zerolog"
	"go.opentelemetry.io/contrib/instrumentation/runtime"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/exporters/otlp/otlplog/otlploghttp"
	"go.opentelemetry.io/otel/exporters/otlp/otlpmetric/otlpmetrichttp"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	otellog "go.opentelemetry.io/otel/log"
	"go.opentelemetry.io/otel/log/global"
	"go.opentelemetry.io/otel/propagation"
	sdklog "go.opentelemetry.io/otel/sdk/log"
	sdkmetric "go.opentelemetry.io/otel/sdk/metric"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	semconv "go.opentelemetry.io/otel/semconv/v1.26.0"
)

// Enabled reports whether OTLP export is configured via standard OTEL env vars.
func Enabled() bool {
	if strings.EqualFold(os.Getenv("OTEL_SDK_DISABLED"), "true") {
		return false
	}
	return os.Getenv("OTEL_EXPORTER_OTLP_ENDPOINT") != "" ||
		os.Getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") != "" ||
		os.Getenv("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT") != "" ||
		os.Getenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT") != ""
}

// Init configures OpenTelemetry traces, metrics, and logs over OTLP/HTTP
// protobuf when an OTLP endpoint is configured. W3C TraceContext and Baggage
// propagation are always registered.
func Init(ctx context.Context, serviceName string) (zerolog.Hook, func(context.Context) error) {
	otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(
		propagation.TraceContext{},
		propagation.Baggage{},
	))

	if !Enabled() {
		return nil, func(context.Context) error { return nil }
	}

	l := zerolog.New(os.Stdout).With().Timestamp().Str("service", serviceName).Logger()

	res, err := resource.New(ctx,
		resource.WithAttributes(
			semconv.ServiceName(serviceName),
			semconv.ServiceNamespace("otterworks"),
			semconv.ServiceVersion("0.1.0"),
			attribute.String("deployment.environment", "clickhouse"),
		),
		resource.WithFromEnv(),
	)
	if err != nil {
		l.Warn().Err(err).Msg("failed to build OTel resource, using default")
		res = resource.Default()
	}

	var shutdowns []func(context.Context) error

	if traceExp, err := otlptracehttp.New(ctx); err != nil {
		l.Warn().Err(err).Msg("failed to create OTLP trace exporter")
	} else {
		tp := sdktrace.NewTracerProvider(
			sdktrace.WithBatcher(NewRedactingSpanExporter(traceExp)),
			sdktrace.WithResource(res),
		)
		otel.SetTracerProvider(tp)
		shutdowns = append(shutdowns, tp.Shutdown)
	}

	if metricExp, err := otlpmetrichttp.New(ctx); err != nil {
		l.Warn().Err(err).Msg("failed to create OTLP metric exporter")
	} else {
		mp := sdkmetric.NewMeterProvider(
			sdkmetric.WithReader(sdkmetric.NewPeriodicReader(metricExp)),
			sdkmetric.WithResource(res),
		)
		otel.SetMeterProvider(mp)
		if err := runtime.Start(runtime.WithMeterProvider(mp)); err != nil {
			l.Warn().Err(err).Msg("failed to start Go runtime metrics")
		}
		shutdowns = append(shutdowns, mp.Shutdown)
	}

	var hook zerolog.Hook
	if logExp, err := otlploghttp.New(ctx); err != nil {
		l.Warn().Err(err).Msg("failed to create OTLP log exporter")
	} else {
		lp := sdklog.NewLoggerProvider(
			sdklog.WithProcessor(sdklog.NewBatchProcessor(logExp)),
			sdklog.WithResource(res),
		)
		global.SetLoggerProvider(lp)
		hook = &otelLogHook{logger: lp.Logger(serviceName)}
		shutdowns = append(shutdowns, lp.Shutdown)
	}

	return hook, func(shutdownCtx context.Context) error {
		var errs []error
		for _, fn := range shutdowns {
			if err := fn(shutdownCtx); err != nil {
				errs = append(errs, err)
			}
		}
		return errors.Join(errs...)
	}
}

type otelLogHook struct {
	logger otellog.Logger
}

func (h *otelLogHook) Run(e *zerolog.Event, level zerolog.Level, msg string) {
	if h == nil || h.logger == nil || level == zerolog.NoLevel || level == zerolog.Disabled {
		return
	}
	var rec otellog.Record
	now := time.Now()
	rec.SetTimestamp(now)
	rec.SetObservedTimestamp(now)
	rec.SetSeverity(zerologSeverity(level))
	rec.SetSeverityText(strings.ToUpper(level.String()))
	rec.SetBody(otellog.StringValue(msg))
	ctx := e.GetCtx()
	if ctx == nil {
		ctx = context.Background()
	}
	h.logger.Emit(ctx, rec)
}

func zerologSeverity(level zerolog.Level) otellog.Severity {
	switch level {
	case zerolog.TraceLevel:
		return otellog.SeverityTrace
	case zerolog.DebugLevel:
		return otellog.SeverityDebug
	case zerolog.InfoLevel:
		return otellog.SeverityInfo
	case zerolog.WarnLevel:
		return otellog.SeverityWarn
	case zerolog.ErrorLevel:
		return otellog.SeverityError
	case zerolog.FatalLevel, zerolog.PanicLevel:
		return otellog.SeverityFatal
	default:
		return otellog.SeverityInfo
	}
}

const redactedPlaceholder = "[redacted]"

var sensitiveQueryParams = map[string]struct{}{
	"token":         {},
	"share_token":   {},
	"access_token":  {},
	"refresh_token": {},
	"id_token":      {},
	"api_key":       {},
	"apikey":        {},
	"secret":        {},
	"signature":     {},
	"sig":           {},
	"key":           {},
	"password":      {},
	"passwd":        {},
	"auth":          {},
	"authorization": {},
	"code":          {},
}

var urlAttributeKeys = map[string]struct{}{
	"url.full":    {},
	"http.url":    {},
	"url.path":    {},
	"http.target": {},
	"http.route":  {},
	"url.query":   {},
}

// RedactPath replaces the token segment immediately following a share route
// segment ("shared" or "share") with "[redacted]".
func RedactPath(p string) string {
	if p == "" {
		return p
	}
	parts := strings.Split(p, "/")
	for i := 0; i < len(parts)-1; i++ {
		seg := strings.ToLower(parts[i])
		if (seg == "shared" || seg == "share") && parts[i+1] != "" {
			parts[i+1] = redactedPlaceholder
		}
	}
	return strings.Join(parts, "/")
}

// RedactQuery replaces values of sensitive query parameters with "[redacted]".
func RedactQuery(rawQuery string) string {
	if rawQuery == "" {
		return rawQuery
	}
	pairs := strings.Split(rawQuery, "&")
	changed := false
	for i, pair := range pairs {
		if pair == "" {
			continue
		}
		k, _, _ := strings.Cut(pair, "=")
		decodedKey, err := url.QueryUnescape(k)
		if err != nil {
			decodedKey = k
		}
		if _, sensitive := sensitiveQueryParams[strings.ToLower(decodedKey)]; sensitive {
			pairs[i] = k + "=" + redactedPlaceholder
			changed = true
		}
	}
	if !changed {
		return rawQuery
	}
	return strings.Join(pairs, "&")
}

// RedactURL redacts share-token path segments and sensitive query parameters
// from a full URL or path+query target.
func RedactURL(raw string) string {
	if raw == "" {
		return raw
	}
	if strings.Contains(raw, "://") {
		u, err := url.Parse(raw)
		if err == nil {
			u.User = nil
			u.Path = RedactPath(u.Path)
			u.RawPath = ""
			u.RawQuery = RedactQuery(u.RawQuery)
			return u.String()
		}
	}
	pathPart, queryPart, hasQuery := strings.Cut(raw, "?")
	redactedPath := RedactPath(pathPart)
	if !hasQuery {
		return redactedPath
	}
	return redactedPath + "?" + RedactQuery(queryPart)
}

func redactSpanName(name string) string {
	if !strings.Contains(name, "/") && !strings.Contains(name, "?") {
		return name
	}
	fields := strings.Fields(name)
	for i, f := range fields {
		if strings.Contains(f, "/") || strings.Contains(f, "?") {
			fields[i] = RedactURL(f)
		}
	}
	return strings.Join(fields, " ")
}

type redactingSpanExporter struct {
	inner sdktrace.SpanExporter
}

// NewRedactingSpanExporter wraps a SpanExporter so share-link tokens and
// sensitive query parameters are redacted from span names and URL/path/query/route
// attributes before export.
func NewRedactingSpanExporter(inner sdktrace.SpanExporter) sdktrace.SpanExporter {
	return &redactingSpanExporter{inner: inner}
}

func (e *redactingSpanExporter) ExportSpans(ctx context.Context, spans []sdktrace.ReadOnlySpan) error {
	redacted := make([]sdktrace.ReadOnlySpan, len(spans))
	for i, s := range spans {
		redacted[i] = &redactedSpan{ReadOnlySpan: s}
	}
	return e.inner.ExportSpans(ctx, redacted)
}

func (e *redactingSpanExporter) Shutdown(ctx context.Context) error {
	return e.inner.Shutdown(ctx)
}

type redactedSpan struct {
	sdktrace.ReadOnlySpan
}

func (s *redactedSpan) Name() string {
	return redactSpanName(s.ReadOnlySpan.Name())
}

func (s *redactedSpan) Attributes() []attribute.KeyValue {
	orig := s.ReadOnlySpan.Attributes()
	out := make([]attribute.KeyValue, len(orig))
	for i, kv := range orig {
		if kv.Value.Type() == attribute.STRING {
			key := string(kv.Key)
			val := kv.Value.AsString()
			if key == "url.query" {
				out[i] = attribute.String(key, RedactQuery(val))
				continue
			}
			if _, isURLAttr := urlAttributeKeys[key]; isURLAttr {
				out[i] = attribute.String(key, RedactURL(val))
				continue
			}
		}
		out[i] = kv
	}
	return out
}
