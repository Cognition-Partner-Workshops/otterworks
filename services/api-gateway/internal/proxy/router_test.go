package proxy

import (
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/golang-jwt/jwt/v5"
	"github.com/rs/zerolog"
	"github.com/stretchr/testify/require"

	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/middleware"
)

func TestProxyAuthenticatesBackendIdentity(t *testing.T) {
	const signingKey = "jwt-test-key"
	const backendToken = "backend-test-token"
	jwtToken, err := jwt.NewWithClaims(jwt.SigningMethodHS256, jwt.RegisteredClaims{
		Subject: "verified-user",
	}).SignedString([]byte(signingKey))
	require.NoError(t, err)

	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Test-User", r.Header.Get("X-User-ID"))
		w.Header().Set("Test-Backend-Token", r.Header.Get("X-Gateway-Backend-Token"))
		w.WriteHeader(http.StatusNoContent)
	}))
	defer upstream.Close()
	router := middleware.JWTAuth(middleware.JWTConfig{
		Secret: signingKey, PublicPath: []string{"/api/v1/auth/login"},
	})(NewRouter(RouterConfig{
		Routes: []Route{
			{Prefix: "/api/v1/files", TargetURL: upstream.URL},
			{Prefix: "/api/v1/documents", TargetURL: upstream.URL},
			{Prefix: "/api/v1/auth", TargetURL: upstream.URL},
		},
		CBManager:    NewCircuitBreakerManager(CircuitBreakerConfig{}),
		Logger:       zerolog.Nop(),
		BackendToken: backendToken,
	}))

	for _, tc := range []struct {
		path, authorization, userID, token string
		status                             int
	}{
		{"/api/v1/files", "", "", "", http.StatusUnauthorized},
		{"/api/v1/files", jwtToken, "verified-user", backendToken, http.StatusNoContent},
		{"/api/v1/documents/", jwtToken, "verified-user", backendToken, http.StatusNoContent},
		{"/api/v1/auth/settings", jwtToken, "verified-user", "", http.StatusNoContent},
		{"/api/v1/auth/login", "", "", "", http.StatusNoContent},
	} {
		req := httptest.NewRequest(http.MethodGet, tc.path, nil)
		req.Header.Set("X-User-ID", "spoofed")
		req.Header.Set("X-Gateway-Backend-Token", "spoofed")
		req.Header.Set("Connection", "X-User-ID, X-Gateway-Backend-Token")
		if tc.authorization != "" {
			req.Header.Set("Authorization", "Bearer "+tc.authorization)
		}
		resp := httptest.NewRecorder()
		router.ServeHTTP(resp, req)
		require.Equal(t, tc.status, resp.Code, tc.path)
		require.Equal(t, tc.userID, resp.Header().Get("Test-User"), tc.path)
		require.Equal(t, tc.token, resp.Header().Get("Test-Backend-Token"), tc.path)
	}
}
