package proxy

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/rs/zerolog"
	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/propagation"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	"go.opentelemetry.io/otel/trace"
)

func TestProxyTracingSingleInboundServerSpanAndPropagatedClientSpan(t *testing.T) {
	exporter := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exporter))
	prevTP := otel.GetTracerProvider()
	prevProp := otel.GetTextMapPropagator()
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(
		propagation.TraceContext{},
		propagation.Baggage{},
	))
	t.Cleanup(func() {
		otel.SetTracerProvider(prevTP)
		otel.SetTextMapPropagator(prevProp)
		_ = tp.Shutdown(context.Background())
	})

	var upstreamTraceparent string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		upstreamTraceparent = r.Header.Get("Traceparent")
		w.WriteHeader(http.StatusOK)
	}))
	defer upstream.Close()

	cbManager := NewCircuitBreakerManager(CircuitBreakerConfig{
		MaxRequests:  5,
		Interval:     time.Minute,
		Timeout:      time.Minute,
		FailureRatio: 0.6,
	})
	proxyRouter := NewRouter(RouterConfig{
		Routes: []Route{
			{Prefix: "/api/v1/documents", TargetURL: upstream.URL},
		},
		CBManager:     cbManager,
		Logger:        zerolog.Nop(),
		EnableTracing: true,
	})

	// Mirrors cmd/server/main.go: exactly one inbound otelhttp server handler.
	rootHandler := otelhttp.NewHandler(proxyRouter, "api-gateway")

	incomingTraceID := "4bf92f3577b34da6a3ce929d0e0e4736"
	req := httptest.NewRequest(http.MethodGet, "/api/v1/documents/", nil)
	req.Header.Set("Traceparent", "00-"+incomingTraceID+"-00f067aa0ba902b7-01")
	rec := httptest.NewRecorder()

	rootHandler.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d", rec.Code)
	}

	spans := exporter.GetSpans()
	var serverSpans, clientSpans []tracetest.SpanStub
	for _, sp := range spans {
		switch sp.SpanKind {
		case trace.SpanKindServer:
			serverSpans = append(serverSpans, sp)
		case trace.SpanKindClient:
			clientSpans = append(clientSpans, sp)
		}
		if strings.HasPrefix(sp.Name, "proxy:") {
			t.Fatalf("unexpected duplicate proxy server span %q", sp.Name)
		}
	}

	if len(serverSpans) != 1 {
		t.Fatalf("expected exactly 1 inbound server span, got %d", len(serverSpans))
	}
	if serverSpans[0].SpanContext.TraceID().String() != incomingTraceID {
		t.Fatalf("inbound server span lost incoming trace id: got %s want %s",
			serverSpans[0].SpanContext.TraceID().String(), incomingTraceID)
	}
	if len(clientSpans) != 1 {
		t.Fatalf("expected exactly 1 outbound client span, got %d", len(clientSpans))
	}
	if clientSpans[0].Parent.SpanID() != serverSpans[0].SpanContext.SpanID() {
		t.Fatalf("outbound client span parent %s != inbound server span %s",
			clientSpans[0].Parent.SpanID(), serverSpans[0].SpanContext.SpanID())
	}
	if !strings.Contains(upstreamTraceparent, incomingTraceID) {
		t.Fatalf("upstream did not receive propagated traceparent for %s; got %q",
			incomingTraceID, upstreamTraceparent)
	}
}
