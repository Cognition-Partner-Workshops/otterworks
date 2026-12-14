package proxy

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/rs/zerolog"
	"github.com/stretchr/testify/require"
)

func testRouter(routes ...Route) http.Handler {
	return NewRouter(RouterConfig{
		Routes:        routes,
		CBManager:     NewCircuitBreakerManager(defaultTestConfig()),
		Logger:        zerolog.Nop(),
		EnableTracing: true,
	})
}

func TestRouterIsolatesSaturatedRouteAndCancelsTimedOutUpstream(t *testing.T) {
	started := make(chan struct{})
	canceled := make(chan struct{})
	stop := make(chan struct{})
	var calls atomic.Int32
	slow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if calls.Add(1) != 1 {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		close(started)
		select {
		case <-r.Context().Done():
			close(canceled)
		case <-stop:
		}
	}))
	defer slow.Close()
	defer close(stop)
	healthy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.RequestURI() != "/api/v1/documents?draft=true" ||
			r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "unexpected request", http.StatusBadRequest)
			return
		}
		body, err := io.ReadAll(r.Body)
		if err != nil || string(body) != `{"title":"Draft"}` {
			http.Error(w, "unexpected body", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Location", "/api/v1/documents/1")
		w.WriteHeader(http.StatusCreated)
		_, _ = io.WriteString(w, `{"id":"1"}`)
	}))
	defer healthy.Close()

	router := testRouter(
		Route{Prefix: "/api/v1/files", TargetURL: slow.URL, Timeout: time.Second, MaxInFlight: 1},
		Route{Prefix: "/api/v1/documents", TargetURL: healthy.URL, Timeout: 2 * time.Second, MaxInFlight: 1},
	)
	slowRequest := func() *httptest.ResponseRecorder {
		rec := httptest.NewRecorder()
		router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files", nil))
		return rec
	}
	pending := make(chan *httptest.ResponseRecorder, 1)
	go func() { pending <- slowRequest() }()
	select {
	case <-started:
	case <-time.After(5 * time.Second):
		t.Fatal("slow backend did not receive the request")
	}

	rejected := slowRequest()
	require.Equal(t, http.StatusServiceUnavailable, rejected.Code)
	require.JSONEq(t, `{"error":"service temporarily unavailable","service":"/api/v1/files","reason":"route concurrency limit reached"}`, rejected.Body.String())
	require.EqualValues(t, 1, calls.Load())

	created := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/api/v1/documents?draft=true", strings.NewReader(`{"title":"Draft"}`))
	req.Header.Set("Content-Type", "application/json")
	router.ServeHTTP(created, req)
	require.Equal(t, http.StatusCreated, created.Code)
	require.Equal(t, "application/json", created.Header().Get("Content-Type"))
	require.Equal(t, "/api/v1/documents/1", created.Header().Get("Location"))
	require.Equal(t, `{"id":"1"}`, created.Body.String())
	select {
	case <-canceled:
		t.Fatal("healthy request did not complete while the slow route was occupied")
	default:
	}

	select {
	case timedOut := <-pending:
		require.Equal(t, http.StatusGatewayTimeout, timedOut.Code)
		require.JSONEq(t, `{"error":"service timed out","target":"/api/v1/files"}`, timedOut.Body.String())
	case <-time.After(5 * time.Second):
		t.Fatal("gateway did not time out the slow request")
	}
	select {
	case <-canceled:
	case <-time.After(5 * time.Second):
		t.Fatal("request was not canceled upstream")
	}
	require.Equal(t, http.StatusNoContent, slowRequest().Code, "timeout must release the slot")
}

func TestRouterBreakerUsesRouteOverrideAndDoesNotOpenOtherPrefixes(t *testing.T) {
	var failures atomic.Int32
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/api/v1/files/broken" {
			failures.Add(1)
			http.Error(w, "backend failure", http.StatusInternalServerError)
			return
		}
		http.Error(w, "missing", http.StatusNotFound)
	}))
	defer backend.Close()
	breaker := defaultTestConfig()
	breaker.FailureRatio = 0.8
	router := testRouter(
		Route{Prefix: "/api/v1/files", TargetURL: backend.URL, Breaker: &breaker},
		Route{Prefix: "/api/v1/folders", TargetURL: backend.URL},
	)
	get := func(path string) *httptest.ResponseRecorder {
		rec := httptest.NewRecorder()
		router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
		return rec
	}
	require.Equal(t, http.StatusNotFound, get("/api/v1/files/missing").Code)
	require.Equal(t, http.StatusNotFound, get("/api/v1/files/missing").Code)
	for range 8 {
		failed := get("/api/v1/files/broken")
		require.Equal(t, http.StatusInternalServerError, failed.Code)
		require.Equal(t, "backend failure\n", failed.Body.String())
	}
	rejected := get("/api/v1/files/broken")
	require.Equal(t, http.StatusServiceUnavailable, rejected.Code)
	require.JSONEq(t, `{"error":"service temporarily unavailable","service":"/api/v1/files","reason":"circuit breaker open"}`, rejected.Body.String())
	require.EqualValues(t, 8, failures.Load())
	other := get("/api/v1/folders/missing")
	require.Equal(t, http.StatusNotFound, other.Code)
	require.Equal(t, "missing\n", other.Body.String())
}

func TestRouterSocketIOTimeoutOnlyAppliesBeforeResponseHeaders(t *testing.T) {
	const timeout = 200 * time.Millisecond
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("transport") != "websocket" {
			<-r.Context().Done()
			return
		}
		conn, rw, err := http.NewResponseController(w).Hijack()
		if err != nil {
			t.Error(err)
			return
		}
		defer conn.Close()
		_, _ = rw.WriteString("HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n")
		if err := rw.Flush(); err != nil {
			return
		}
		payload := make([]byte, 4)
		if _, err := io.ReadFull(rw, payload); err == nil {
			_, _ = conn.Write(payload)
		}
	}))
	defer backend.Close()
	gateway := httptest.NewServer(testRouter(Route{
		Prefix: "/socket.io", TargetURL: backend.URL, HeadersOnly: true, Timeout: timeout, MaxInFlight: 2,
	}))
	defer gateway.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, gateway.URL+"/socket.io/?transport=websocket", nil)
	require.NoError(t, err)
	req.Header.Set("Connection", "Upgrade")
	req.Header.Set("Upgrade", "websocket")
	req.Header.Set("Sec-WebSocket-Key", "dGhlIHNhbXBsZSBub25jZQ==")
	req.Header.Set("Sec-WebSocket-Version", "13")
	resp, err := gateway.Client().Do(req)
	require.NoError(t, err)
	defer resp.Body.Close()
	require.Equal(t, http.StatusSwitchingProtocols, resp.StatusCode)
	require.Equal(t, "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", resp.Header.Get("Sec-WebSocket-Accept"))

	poll, err := http.NewRequestWithContext(ctx, http.MethodGet, gateway.URL+"/socket.io/?transport=polling", nil)
	require.NoError(t, err)
	pollResp, err := gateway.Client().Do(poll)
	require.NoError(t, err)
	defer pollResp.Body.Close()
	require.Equal(t, http.StatusGatewayTimeout, pollResp.StatusCode)

	tunnel, ok := resp.Body.(io.ReadWriteCloser)
	require.True(t, ok)
	_, err = io.WriteString(tunnel, "ping")
	require.NoError(t, err)
	echo := make([]byte, 4)
	_, err = io.ReadFull(tunnel, echo)
	require.NoError(t, err)
	require.Equal(t, "ping", string(echo))
}
