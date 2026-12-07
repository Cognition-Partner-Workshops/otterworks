package proxy

import (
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

const rolesTestSecret = "router-test-key"

func signedToken(t *testing.T, subject string, roles []string) string {
	t.Helper()
	claims := middleware.JWTClaims{
		Roles: roles,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   subject,
			ExpiresAt: jwt.NewNumericDate(time.Now().Add(time.Hour)),
		},
	}
	token, err := jwt.NewWithClaims(jwt.SigningMethodHS256, claims).SignedString([]byte(rolesTestSecret))
	require.NoError(t, err)
	return token
}

// forwardedHeaders sends a request through the JWT middleware and proxy and
// returns the headers the backend received.
func forwardedHeaders(t *testing.T, bearer string, clientHeaders map[string]string) http.Header {
	t.Helper()
	var got http.Header
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		got = r.Header.Clone()
		w.WriteHeader(http.StatusOK)
	}))
	defer backend.Close()

	logger := zerolog.Nop()
	router := NewRouter(RouterConfig{
		Routes:    []Route{{Prefix: "/api/v1/search", TargetURL: backend.URL}},
		CBManager: NewCircuitBreakerManager(CircuitBreakerConfig{}),
		Logger:    logger,
	})
	handler := middleware.JWTAuth(middleware.JWTConfig{Secret: rolesTestSecret})(router)

	req := httptest.NewRequest(http.MethodGet, "/api/v1/search/analytics", nil)
	if bearer != "" {
		req.Header.Set("Authorization", "Bearer "+bearer)
	}
	for k, v := range clientHeaders {
		req.Header.Set(k, v)
	}
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	require.Equal(t, http.StatusOK, rec.Code)
	return got
}

func TestProxy_ForwardsRolesFromJWT(t *testing.T) {
	got := forwardedHeaders(t, signedToken(t, "admin-1", []string{"ADMIN", "USER"}), nil)

	assert.Equal(t, "admin-1", got.Get("X-User-ID"))
	assert.Equal(t, "ADMIN,USER", got.Get("X-User-Roles"))
}

func TestProxy_OverwritesClientSentRoles(t *testing.T) {
	got := forwardedHeaders(t, signedToken(t, "user-1", []string{"USER"}),
		map[string]string{"X-User-Roles": "ADMIN"})

	assert.Equal(t, []string{"USER"}, got.Values("X-User-Roles"))
}

func TestProxy_StripsClientSentRolesWhenTokenHasNone(t *testing.T) {
	got := forwardedHeaders(t, signedToken(t, "user-1", nil),
		map[string]string{"X-User-Roles": "ADMIN"})

	assert.Empty(t, got.Values("X-User-Roles"))
}

func TestProxy_ConnectionHeaderCannotStripIdentity(t *testing.T) {
	got := forwardedHeaders(t, signedToken(t, "admin-1", []string{"ADMIN"}),
		map[string]string{"Connection": "X-User-ID, X-User-Roles"})

	assert.Equal(t, "admin-1", got.Get("X-User-ID"))
	assert.Equal(t, "ADMIN", got.Get("X-User-Roles"))
}

func TestProxy_AppendsClientIPToForwardedFor(t *testing.T) {
	got := forwardedHeaders(t, signedToken(t, "user-1", []string{"USER"}),
		map[string]string{"X-Forwarded-For": "203.0.113.7"})

	assert.Equal(t, "203.0.113.7, 192.0.2.1", got.Get("X-Forwarded-For"))
}
