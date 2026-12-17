package config

import (
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestServiceRoutes_MapsEveryPrefixToOwningService(t *testing.T) {
	cfg := &Config{
		AuthServiceURL:         "http://auth",
		FileServiceURL:         "http://file",
		DocumentServiceURL:     "http://document",
		CollabServiceURL:       "http://collab",
		NotificationServiceURL: "http://notification",
		SearchServiceURL:       "http://search",
		AnalyticsServiceURL:    "http://analytics",
		AdminServiceURL:        "http://admin",
		AuditServiceURL:        "http://audit",
		ReportServiceURL:       "http://report",
	}

	expected := map[string]string{
		"/api/v1/auth":          "http://auth",
		"/api/v1/settings":      "http://auth",
		"/api/v1/files":         "http://file",
		"/api/v1/folders":       "http://file",
		"/api/v1/documents":     "http://document",
		"/api/v1/templates":     "http://document",
		"/api/v1/collab":        "http://collab",
		"/socket.io":            "http://collab",
		"/api/v1/notifications": "http://notification",
		"/api/v1/preferences":   "http://notification",
		"/api/v1/search":        "http://search",
		"/api/v1/analytics":     "http://analytics",
		"/api/v1/admin":         "http://admin",
		"/api/v1/audit":         "http://audit",
		"/api/v1/reports":       "http://report",
	}

	assert.Equal(t, expected, cfg.ServiceRoutes())
}

func TestValidate_RequiresJWTSecret(t *testing.T) {
	assert.Error(t, (&Config{}).Validate())
	assert.NoError(t, (&Config{JWTSecret: "configured"}).Validate())
}

func TestLoad_DefaultsDoNotIncludeJWTSecret(t *testing.T) {
	t.Setenv("JWT_SECRET", "")
	cfg := Load()

	assert.Empty(t, cfg.JWTSecret)
	assert.Error(t, cfg.Validate(), "gateway must refuse to start without a JWT secret")
	assert.Equal(t, "8080", cfg.Port)
	assert.Equal(t, "http://auth-service:8081", cfg.AuthServiceURL)
	assert.Equal(t, 100, cfg.RateLimitRPS)
	assert.Equal(t, 30*time.Second, cfg.ShutdownTimeout)
	assert.Equal(t, 0.6, cfg.CBFailureRatio)
}

func TestLoad_ReadsOverridesFromEnvironment(t *testing.T) {
	t.Setenv("PORT", "9999")
	t.Setenv("FILE_SERVICE_URL", "http://files.internal:1234")
	t.Setenv("RATE_LIMIT_RPS", "7")
	t.Setenv("CB_FAILURE_RATIO", "0.25")
	t.Setenv("CB_TIMEOUT_SECONDS", "3")
	t.Setenv("CORS_ALLOWED_ORIGINS", "https://a.example,https://b.example")

	cfg := Load()

	assert.Equal(t, "9999", cfg.Port)
	assert.Equal(t, "http://files.internal:1234", cfg.FileServiceURL)
	assert.Equal(t, "http://files.internal:1234", cfg.ServiceRoutes()["/api/v1/folders"])
	assert.Equal(t, 7, cfg.RateLimitRPS)
	assert.Equal(t, 0.25, cfg.CBFailureRatio)
	assert.Equal(t, 3*time.Second, cfg.CBTimeout)
	assert.Equal(t, []string{"https://a.example", "https://b.example"}, cfg.CORSAllowedOrigins)
}

func TestLoad_InvalidNumericEnvFallsBackToDefault(t *testing.T) {
	t.Setenv("RATE_LIMIT_RPS", "not-a-number")
	t.Setenv("CB_FAILURE_RATIO", "abc")

	cfg := Load()

	assert.Equal(t, 100, cfg.RateLimitRPS)
	assert.Equal(t, 0.6, cfg.CBFailureRatio)
}

func TestLoad_EmptyCORSOriginsKeepsDefaults(t *testing.T) {
	t.Setenv("CORS_ALLOWED_ORIGINS", "")
	cfg := Load()
	require.NotEmpty(t, cfg.CORSAllowedOrigins)
	assert.Contains(t, cfg.CORSAllowedOrigins, "http://localhost:3000")
}

func TestRedisAddr(t *testing.T) {
	assert.Equal(t, "", (&Config{RedisPort: "6379"}).RedisAddr(), "chaos disabled when host unset")
	assert.Equal(t, "redis:6380", (&Config{RedisHost: "redis", RedisPort: "6380"}).RedisAddr())
}
