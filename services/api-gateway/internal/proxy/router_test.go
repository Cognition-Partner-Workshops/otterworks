package proxy

import (
	"crypto/rand"
	"encoding/hex"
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

type capturedRequest struct {
	path     string
	rawQuery string
	method   string
	userID   string
}

func newBackend(t *testing.T, status int) (*httptest.Server, chan capturedRequest) {
	t.Helper()
	captured := make(chan capturedRequest, 16)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		captured <- capturedRequest{
			path:     r.URL.Path,
			rawQuery: r.URL.RawQuery,
			method:   r.Method,
			userID:   r.Header.Get("X-User-ID"),
		}
		w.WriteHeader(status)
	}))
	t.Cleanup(srv.Close)
	return srv, captured
}

func randomSecret(t *testing.T) string {
	t.Helper()
	buf := make([]byte, 32)
	_, err := rand.Read(buf)
	require.NoError(t, err)
	return hex.EncodeToString(buf)
}

func signToken(t *testing.T, secret string, claims middleware.JWTClaims) string {
	t.Helper()
	tokenStr, err := jwt.NewWithClaims(jwt.SigningMethodHS256, claims).SignedString([]byte(secret))
	require.NoError(t, err)
	return tokenStr
}

func testRouterConfig(routes []Route) RouterConfig {
	return RouterConfig{
		Routes:    routes,
		CBManager: NewCircuitBreakerManager(defaultTestConfig()),
		Logger:    zerolog.Nop(),
	}
}

// withJWT wraps the router with the gateway's JWT middleware so the proxy sees
// claims exactly as it does in production.
func withJWT(secret string, next http.Handler) http.Handler {
	return middleware.JWTAuth(middleware.JWTConfig{
		Secret:     secret,
		PublicPath: middleware.DefaultPublicPaths(),
		PrefixPath: middleware.DefaultPrefixPaths(),
	})(next)
}

func decodeJSON(t *testing.T, rec *httptest.ResponseRecorder) map[string]string {
	t.Helper()
	assert.Equal(t, "application/json", rec.Header().Get("Content-Type"))
	var body map[string]string
	require.NoError(t, json.Unmarshal(rec.Body.Bytes(), &body))
	return body
}

func TestRouter_ForwardsFullPathAndQueryToMatchingBackend(t *testing.T) {
	files, filesReqs := newBackend(t, http.StatusOK)
	docs, docsReqs := newBackend(t, http.StatusCreated)

	router := NewRouter(testRouterConfig([]Route{
		{Prefix: "/api/v1/files", TargetURL: files.URL},
		{Prefix: "/api/v1/documents", TargetURL: docs.URL},
	}))

	req := httptest.NewRequest(http.MethodGet, "/api/v1/files/abc/versions?page=2", nil)
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	got := <-filesReqs
	assert.Equal(t, "/api/v1/files/abc/versions", got.path)
	assert.Equal(t, "page=2", got.rawQuery)
	assert.Equal(t, http.MethodGet, got.method)

	req = httptest.NewRequest(http.MethodPost, "/api/v1/documents/", nil)
	rec = httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusCreated, rec.Code)
	got = <-docsReqs
	assert.Equal(t, "/api/v1/documents/", got.path)
	assert.Equal(t, http.MethodPost, got.method)
	assert.Empty(t, filesReqs, "documents request must not reach the file backend")
}

func TestRouter_UnknownRouteReturnsJSON404(t *testing.T) {
	backend, reqs := newBackend(t, http.StatusOK)
	router := NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}}))

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/unknown", nil))

	assert.Equal(t, http.StatusNotFound, rec.Code)
	assert.Equal(t, "route not found", decodeJSON(t, rec)["error"])
	assert.Empty(t, reqs)
}

func TestRouter_SetsUserIDHeaderFromSubjectClaim(t *testing.T) {
	secret := randomSecret(t)
	backend, reqs := newBackend(t, http.StatusOK)
	router := withJWT(secret, NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}})))

	token := signToken(t, secret, middleware.JWTClaims{
		UserID: "legacy-id",
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   "user-from-sub",
			ExpiresAt: jwt.NewNumericDate(time.Now().Add(time.Hour)),
		},
	})
	req := httptest.NewRequest(http.MethodGet, "/api/v1/files", nil)
	req.Header.Set("Authorization", "Bearer "+token)
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "user-from-sub", (<-reqs).userID, "sub claim takes precedence over user_id")
}

func TestRouter_FallsBackToUserIDClaimWhenSubjectMissing(t *testing.T) {
	secret := randomSecret(t)
	backend, reqs := newBackend(t, http.StatusOK)
	router := withJWT(secret, NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}})))

	token := signToken(t, secret, middleware.JWTClaims{
		UserID:           "legacy-id",
		RegisteredClaims: jwt.RegisteredClaims{ExpiresAt: jwt.NewNumericDate(time.Now().Add(time.Hour))},
	})
	req := httptest.NewRequest(http.MethodGet, "/api/v1/files", nil)
	req.Header.Set("Authorization", "Bearer "+token)
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "legacy-id", (<-reqs).userID)
}

func TestRouter_OverwritesClientSuppliedUserIDWithTokenIdentity(t *testing.T) {
	secret := randomSecret(t)
	backend, reqs := newBackend(t, http.StatusOK)
	router := withJWT(secret, NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}})))

	token := signToken(t, secret, middleware.JWTClaims{
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   "real-user",
			ExpiresAt: jwt.NewNumericDate(time.Now().Add(time.Hour)),
		},
	})
	req := httptest.NewRequest(http.MethodGet, "/api/v1/files", nil)
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("X-User-ID", "someone-else")
	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, req)

	assert.Equal(t, http.StatusOK, rec.Code)
	assert.Equal(t, "real-user", (<-reqs).userID)
}

func TestRouter_ProtectedRouteWithoutTokenNeverReachesBackend(t *testing.T) {
	backend, reqs := newBackend(t, http.StatusOK)
	router := withJWT(randomSecret(t), NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/files", TargetURL: backend.URL}})))

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files", nil))

	assert.Equal(t, http.StatusUnauthorized, rec.Code)
	assert.Empty(t, reqs)
}

func TestRouter_UnreachableBackendReturnsJSON502(t *testing.T) {
	dead := httptest.NewServer(http.NotFoundHandler())
	deadURL := dead.URL
	dead.Close()

	router := NewRouter(testRouterConfig([]Route{{Prefix: "/api/v1/search", TargetURL: deadURL}}))

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/search?q=otter", nil))

	assert.Equal(t, http.StatusBadGateway, rec.Code)
	body := decodeJSON(t, rec)
	assert.Equal(t, "service unavailable", body["error"])
	assert.Equal(t, "/api/v1/search", body["target"])
}

func TestRouter_CircuitBreakerOpensAfterRepeatedBackendFailures(t *testing.T) {
	failing, reqs := newBackend(t, http.StatusInternalServerError)
	healthy, healthyReqs := newBackend(t, http.StatusOK)
	router := NewRouter(testRouterConfig([]Route{
		{Prefix: "/api/v1/reports", TargetURL: failing.URL},
		{Prefix: "/api/v1/files", TargetURL: healthy.URL},
	}))

	// Minimum sample size before the breaker may trip is 5.
	for i := 0; i < 5; i++ {
		rec := httptest.NewRecorder()
		router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/reports", nil))
		assert.Equal(t, http.StatusInternalServerError, rec.Code)
		<-reqs
	}

	rec := httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/reports", nil))
	assert.Equal(t, http.StatusServiceUnavailable, rec.Code)
	body := decodeJSON(t, rec)
	assert.Equal(t, "circuit breaker open", body["reason"])
	assert.Equal(t, "/api/v1/reports", body["service"])
	assert.Empty(t, reqs, "open breaker must short-circuit before reaching the backend")

	// Breakers are per-route: a healthy backend keeps serving.
	rec = httptest.NewRecorder()
	router.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/v1/files", nil))
	assert.Equal(t, http.StatusOK, rec.Code)
	<-healthyReqs
}
