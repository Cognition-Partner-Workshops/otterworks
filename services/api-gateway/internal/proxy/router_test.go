package proxy

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/rs/zerolog"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/middleware"
)

const routerTestSecret = "router-test-secret-key-for-jwt-signing"

type capturedRequest struct {
	path    string
	query   string
	userID  string
	hasUser bool
}

func newBackend(t *testing.T) (*httptest.Server, *capturedRequest) {
	t.Helper()
	captured := &capturedRequest{}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		captured.path = r.URL.Path
		captured.query = r.URL.RawQuery
		_, captured.hasUser = r.Header["X-User-Id"]
		captured.userID = r.Header.Get("X-User-ID")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	t.Cleanup(srv.Close)
	return srv, captured
}

func newTestRouter(routes []Route, cbCfg CircuitBreakerConfig) http.Handler {
	return NewRouter(RouterConfig{
		Routes:    routes,
		CBManager: NewCircuitBreakerManager(cbCfg),
		Logger:    zerolog.Nop(),
	})
}

func withJWT(handler http.Handler, prefixes []string) http.Handler {
	return middleware.JWTAuth(middleware.JWTConfig{
		Secret:              routerTestSecret,
		PublicPath:          middleware.DefaultPublicPaths(),
		PrefixPath:          middleware.DefaultPrefixPaths(),
		ProtectedPrefixPath: prefixes,
	})(handler)
}

func signToken(t *testing.T, claims middleware.JWTClaims) string {
	t.Helper()
	tok := jwt.NewWithClaims(jwt.SigningMethodHS256, claims)
	s, err := tok.SignedString([]byte(routerTestSecret))
	require.NoError(t, err)
	return s
}

func validClaims(subject string) middleware.JWTClaims {
	return middleware.JWTClaims{
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   subject,
			ExpiresAt: jwt.NewNumericDate(time.Now().Add(time.Hour)),
		},
	}
}

func decodeBody(t *testing.T, rec *httptest.ResponseRecorder) map[string]string {
	t.Helper()
	var body map[string]string
	require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &body))
	return body
}

func TestRouter_ForwardsFullPathAndQueryToBackend(t *testing.T) {
	backend, captured := newBackend(t)
	router := newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig())

	req := httptest.NewRequest(http.MethodGet, "/api/v1/files/abc/versions?limit=5", nil)
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "/api/v1/files/abc/versions", captured.path)
	assert.Equal(t, "limit=5", captured.query)
}

func TestRouter_RoutesEachPrefixToItsOwnBackend(t *testing.T) {
	filesBackend, filesCaptured := newBackend(t)
	docsBackend, docsCaptured := newBackend(t)
	router := newTestRouter([]Route{
		{Prefix: "/api/v1/files", TargetURL: filesBackend.URL},
		{Prefix: "/api/v1/documents", TargetURL: docsBackend.URL},
	}, defaultTestConfig())

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/documents/d1", nil))

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "/api/v1/documents/d1", docsCaptured.path)
	assert.Empty(t, filesCaptured.path)
}

func TestRouter_UnknownRouteReturnsJSON404(t *testing.T) {
	backend, _ := newBackend(t)
	router := newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig())

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/unknown", nil))

	assert.Equal(t, http.StatusNotFound, rec.Code)
	assert.Equal(t, "application/json", rec.Header().Get("Content-Type"))
	assert.Equal(t, "route not found", decodeBody(t, rec)["error"])
}

func TestRouter_UnreachableBackendReturns502(t *testing.T) {
	dead := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {}))
	deadURL := dead.URL
	dead.Close()

	router := newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: deadURL}}, defaultTestConfig())

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil))

	assert.Equal(t, http.StatusBadGateway, rec.Code)
	body := decodeBody(t, rec)
	assert.Equal(t, "service unavailable", body["error"])
	assert.Equal(t, "/api/v1/files", body["target"])
}

func TestRouter_OpenCircuitReturns503WithoutHittingBackend(t *testing.T) {
	hits := 0
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits++
		w.WriteHeader(http.StatusInternalServerError)
	}))
	t.Cleanup(backend.Close)

	router := newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig())

	for i := 0; i < 6; i++ {
		router.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil))
	}
	hitsBeforeOpen := hits

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil))

	assert.Equal(t, http.StatusServiceUnavailable, rec.Code)
	body := decodeBody(t, rec)
	assert.Equal(t, "circuit breaker open", body["reason"])
	assert.Equal(t, "/api/v1/files", body["service"])
	assert.Equal(t, hitsBeforeOpen, hits, "open breaker must not forward to backend")
}

func TestRouter_CircuitBreakersAreIsolatedPerRoute(t *testing.T) {
	failing := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
	}))
	t.Cleanup(failing.Close)
	healthy, _ := newBackend(t)

	router := newTestRouter([]Route{
		{Prefix: "/api/v1/files", TargetURL: failing.URL},
		{Prefix: "/api/v1/documents", TargetURL: healthy.URL},
	}, defaultTestConfig())

	for i := 0; i < 6; i++ {
		router.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil))
	}

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/documents/d1", nil))
	assert.Equal(t, http.StatusOK, rec.Code)
}

func TestRouter_ForwardsJWTSubjectAsXUserID(t *testing.T) {
	backend, captured := newBackend(t)
	prefixes := []string{"/api/v1/files"}
	handler := withJWT(newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig()), prefixes)

	req := httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil)
	req.Header.Set("Authorization", "Bearer "+signToken(t, validClaims("user-123")))
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "user-123", captured.userID)
}

func TestRouter_FallsBackToUserIDClaimWhenSubjectMissing(t *testing.T) {
	backend, captured := newBackend(t)
	prefixes := []string{"/api/v1/files"}
	handler := withJWT(newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig()), prefixes)

	claims := validClaims("")
	claims.UserID = "legacy-user-7"
	req := httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil)
	req.Header.Set("Authorization", "Bearer "+signToken(t, claims))
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "legacy-user-7", captured.userID)
}

func TestRouter_ClientSuppliedXUserIDIsOverwrittenByJWTSubject(t *testing.T) {
	backend, captured := newBackend(t)
	prefixes := []string{"/api/v1/files"}
	handler := withJWT(newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig()), prefixes)

	req := httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil)
	req.Header.Set("Authorization", "Bearer "+signToken(t, validClaims("real-user")))
	req.Header.Set("X-User-ID", "victim-user")
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "real-user", captured.userID)
}

func TestRouter_ProtectedRouteWithoutTokenNeverReachesBackend(t *testing.T) {
	backend, captured := newBackend(t)
	prefixes := []string{"/api/v1/files"}
	handler := withJWT(newTestRouter([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}, defaultTestConfig()), prefixes)

	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files/x", nil))

	assert.Equal(t, http.StatusUnauthorized, rec.Code)
	assert.Empty(t, captured.path)
}

func TestRouter_PublicAuthRouteProxiesWithoutUserHeader(t *testing.T) {
	backend, captured := newBackend(t)
	prefixes := []string{"/api/v1/auth"}
	handler := withJWT(newTestRouter([]Route{{Prefix: "/api/v1/auth", TargetURL: backend.URL}}, defaultTestConfig()), prefixes)

	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/api/v1/auth/login", nil))

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "/api/v1/auth/login", captured.path)
	assert.False(t, captured.hasUser)
}
