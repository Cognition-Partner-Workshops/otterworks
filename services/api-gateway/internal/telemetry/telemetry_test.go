package telemetry

import (
	"bytes"
	"context"
	"testing"

	"github.com/rs/zerolog"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	sdklog "go.opentelemetry.io/otel/sdk/log"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/trace"
)

type recordingLogExporter struct {
	records []sdklog.Record
}

func (e *recordingLogExporter) Export(_ context.Context, records []sdklog.Record) error {
	for _, r := range records {
		e.records = append(e.records, r.Clone())
	}
	return nil
}

func (e *recordingLogExporter) Shutdown(context.Context) error   { return nil }
func (e *recordingLogExporter) ForceFlush(context.Context) error { return nil }

func TestEnabled(t *testing.T) {
	t.Setenv("OTEL_SDK_DISABLED", "")
	t.Setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
	t.Setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "")
	t.Setenv("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT", "")
	t.Setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "")
	assert.False(t, Enabled())

	t.Setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://baseline-log-collector:4318")
	assert.True(t, Enabled())

	t.Setenv("OTEL_SDK_DISABLED", "true")
	assert.False(t, Enabled())
}

func TestLogHookPreservesStdoutBytesAndCorrelatesTrace(t *testing.T) {
	exp := &recordingLogExporter{}
	lp := sdklog.NewLoggerProvider(sdklog.WithProcessor(sdklog.NewSimpleProcessor(exp)))
	defer lp.Shutdown(context.Background())

	tp := sdktrace.NewTracerProvider()
	defer tp.Shutdown(context.Background())

	ctx, span := tp.Tracer("test").Start(context.Background(), "incoming-request")
	defer span.End()
	sc := trace.SpanContextFromContext(ctx)
	require.True(t, sc.IsValid())

	var plainBuf, hookedBuf bytes.Buffer
	plainLogger := zerolog.New(&plainBuf).With().Str("service", "api-gateway").Logger()
	hookedLogger := zerolog.New(&hookedBuf).With().Str("service", "api-gateway").Logger().
		Hook(&otelLogHook{logger: lp.Logger("api-gateway")})

	plainLogger.Info().Ctx(ctx).Str("method", "GET").Int("status", 200).Msg("request completed")
	hookedLogger.Info().Ctx(ctx).Str("method", "GET").Int("status", 200).Msg("request completed")

	assert.Equal(t, plainBuf.Bytes(), hookedBuf.Bytes(), "stdout JSON log line must be byte-for-byte identical")
	require.Len(t, exp.records, 1)
	assert.Equal(t, sc.TraceID(), exp.records[0].TraceID())
	assert.Equal(t, sc.SpanID(), exp.records[0].SpanID())
	assert.Equal(t, "request completed", exp.records[0].Body().AsString())
}
