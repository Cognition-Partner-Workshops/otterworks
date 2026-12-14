package config

import (
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func TestValidate_RequiresJWTSecret(t *testing.T) {
	cfg := &Config{}
	err := cfg.Validate()
	require.Error(t, err)
	assert.Contains(t, err.Error(), "JWT_SECRET")

	cfg.JWTSecret = "set"
	assert.NoError(t, cfg.Validate())
}

func TestLoad_DefaultsWhenEnvUnset(t *testing.T) {
	t.Setenv("JWT_SECRET", "")
	cfg := Load()

	assert.Equal(t, "8080", cfg.Port)
	assert.Equal(t, "http://auth-service:8081", cfg.AuthServiceURL)
	assert.Equal(t, 100, cfg.RateLimitRPS)
	assert.Equal(t, 30*time.Second, cfg.ShutdownTimeout)
	assert.Equal(t, uint32(5), cfg.CBMaxRequests)
	assert.Equal(t, 0.6, cfg.CBFailureRatio)
	assert.Contains(t, cfg.CORSAllowedOrigins, "http://localhost:3000")
	assert.Error(t, cfg.Validate(), "empty JWT_SECRET must fail validation")
}

func TestLoad_ReadsOverridesFromEnv(t *testing.T) {
	t.Setenv("PORT", "9999")
	t.Setenv("JWT_SECRET", "s3cret")
	t.Setenv("RATE_LIMIT_RPS", "7")
	t.Setenv("CB_FAILURE_RATIO", "0.25")
	t.Setenv("SHUTDOWN_TIMEOUT_SECONDS", "3")
	t.Setenv("CORS_ALLOWED_ORIGINS", "https://a.example,https://b.example")
	t.Setenv("FILE_SERVICE_URL", "http://files.local:1")

	cfg := Load()

	assert.Equal(t, "9999", cfg.Port)
	assert.Equal(t, "s3cret", cfg.JWTSecret)
	assert.Equal(t, 7, cfg.RateLimitRPS)
	assert.Equal(t, 0.25, cfg.CBFailureRatio)
	assert.Equal(t, 3*time.Second, cfg.ShutdownTimeout)
	assert.Equal(t, []string{"https://a.example", "https://b.example"}, cfg.CORSAllowedOrigins)
	assert.Equal(t, "http://files.local:1", cfg.FileServiceURL)
	assert.NoError(t, cfg.Validate())
}

func TestLoad_InvalidNumbersFallBackToDefaults(t *testing.T) {
	t.Setenv("RATE_LIMIT_RPS", "not-a-number")
	t.Setenv("CB_FAILURE_RATIO", "abc")

	cfg := Load()

	assert.Equal(t, 100, cfg.RateLimitRPS)
	assert.Equal(t, 0.6, cfg.CBFailureRatio)
}

func TestLoad_EmptyCORSListFallsBackToDefault(t *testing.T) {
	t.Setenv("CORS_ALLOWED_ORIGINS", "")
	cfg := Load()
	assert.Contains(t, cfg.CORSAllowedOrigins, "http://localhost:4200")
}

func TestRedisAddr(t *testing.T) {
	assert.Equal(t, "", (&Config{RedisPort: "6379"}).RedisAddr())
	assert.Equal(t, "redis:6380", (&Config{RedisHost: "redis", RedisPort: "6380"}).RedisAddr())
}

func TestServiceRoutes_MapsEveryPrefixToItsService(t *testing.T) {
	cfg := &Config{
		AuthServiceURL:         "auth",
		FileServiceURL:         "file",
		DocumentServiceURL:     "doc",
		CollabServiceURL:       "collab",
		NotificationServiceURL: "notif",
		SearchServiceURL:       "search",
		AnalyticsServiceURL:    "analytics",
		AdminServiceURL:        "admin",
		AuditServiceURL:        "audit",
		ReportServiceURL:       "report",
	}

	expected := map[string]string{
		"/api/v1/auth":          "auth",
		"/api/v1/settings":      "auth",
		"/api/v1/files":         "file",
		"/api/v1/folders":       "file",
		"/api/v1/documents":     "doc",
		"/api/v1/templates":     "doc",
		"/api/v1/collab":        "collab",
		"/socket.io":            "collab",
		"/api/v1/notifications": "notif",
		"/api/v1/preferences":   "notif",
		"/api/v1/search":        "search",
		"/api/v1/analytics":     "analytics",
		"/api/v1/admin":         "admin",
		"/api/v1/audit":         "audit",
		"/api/v1/reports":       "report",
	}
	assert.Equal(t, expected, cfg.ServiceRoutes())
}
