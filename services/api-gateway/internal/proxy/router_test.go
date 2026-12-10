package proxy

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/rs/zerolog"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"
	"go.opentelemetry.io/otel"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"

	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/telemetry"
)

func TestShareRequestRedactsTokensInServerAndClientSpans(t *testing.T) {
	queryToken := "share-query-secret-998877"
	pathToken := "share-path-secret-554433"
	apiKey := "secret-apikey-112233"

	var seenRequests []string
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenRequests = append(seenRequests, r.URL.RequestURI())
		w.WriteHeader(http.StatusOK)
		w.Write([]byte(`{"ok":true}`))
	}))
	defer backend.Close()

	memExp := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(
		sdktrace.WithSyncer(telemetry.NewRedactingSpanExporter(memExp)),
	)
	prevTP := otel.GetTracerProvider()
	otel.SetTracerProvider(tp)
	defer func() {
		tp.Shutdown(context.Background())
		otel.SetTracerProvider(prevTP)
	}()

	cbManager := NewCircuitBreakerManager(CircuitBreakerConfig{
		MaxRequests: 5,
		FailureRatio: 0.5,
	})
	router := NewRouter(RouterConfig{
		Routes: []Route{
			{Prefix: "/api/v1/documents", TargetURL: backend.URL},
		},
		CBManager:     cbManager,
		Logger:        zerolog.Nop(),
		EnableTracing: true,
	})
	serverHandler := otelhttp.NewHandler(router, "api-gateway")

	// 1. Query-param share token (/api/v1/documents/shared?document_id=...&token=...)
	req1 := httptest.NewRequest(
		http.MethodGet,
		"/api/v1/documents/shared?document_id=doc-42&token="+queryToken,
		nil,
	)
	rec1 := httptest.NewRecorder()
	serverHandler.ServeHTTP(rec1, req1)
	require.Equal(t, http.StatusOK, rec1.Code)

	// 2. Path-segment share token + sensitive query param (/api/v1/documents/shared/<token>?api_key=...)
	req2 := httptest.NewRequest(
		http.MethodGet,
		"/api/v1/documents/shared/"+pathToken+"?api_key="+apiKey,
		nil,
	)
	rec2 := httptest.NewRecorder()
	serverHandler.ServeHTTP(rec2, req2)
	require.Equal(t, http.StatusOK, rec2.Code)

	// Upstream backend must still receive the real tokens so document sharing works.
	require.Len(t, seenRequests, 2)
	assert.Contains(t, seenRequests[0], "token="+queryToken)
	assert.Contains(t, seenRequests[1], "/shared/"+pathToken)
	assert.Contains(t, seenRequests[1], "api_key="+apiKey)

	spans := memExp.GetSpans()
	require.GreaterOrEqual(t, len(spans), 4, "expected inbound server and outbound client spans")

	secrets := []string{queryToken, pathToken, apiKey}
	sawRedactedURLFull := false
	for _, sp := range spans {
		for _, secret := range secrets {
			assert.NotContains(t, sp.Name, secret, "span name leaked token: %s", sp.Name)
		}
		for _, attr := range sp.Attributes {
			val := attr.Value.Emit()
			for _, secret := range secrets {
				assert.NotContains(t, val, secret, "span %q attribute %s leaked token: %s", sp.Name, attr.Key, val)
			}
			if (string(attr.Key) == "url.full" || string(attr.Key) == "http.url") && strings.Contains(val, "[redacted]") {
				sawRedactedURLFull = true
			}
		}
	}
	assert.True(t, sawRedactedURLFull, "expected client span url.full to contain redacted placeholder")
}
