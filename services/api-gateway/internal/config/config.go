package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

// Config holds all configuration for the API Gateway.
type Config struct {
	Port     string
	LogLevel string

	// Backend service URLs
	AuthServiceURL         string
	FileServiceURL         string
	DocumentServiceURL     string
	CollabServiceURL       string
	NotificationServiceURL string
	SearchServiceURL       string
	AnalyticsServiceURL    string
	AdminServiceURL        string
	AuditServiceURL        string
	ReportServiceURL       string

	// Tenant Redis holding the chaos flags; empty disables chaos.
	RedisHost string
	RedisPort string

	// Rate limiting
	RateLimitRPS int

	// JWT
	JWTSecret string
	// Optional second HMAC key tokens are also accepted under: the peer deployment's
	// JWT_SECRET, so its admin dashboard can read this deployment's archive.
	JWTPeerSecret string

	// CORS
	CORSAllowedOrigins []string
	CORSAllowedMethods []string
	CORSAllowedHeaders []string
	CORSMaxAge         int

	// Graceful shutdown
	ShutdownTimeout time.Duration

	// Circuit breaker
	CBMaxRequests   uint32
	CBInterval      time.Duration
	CBTimeout       time.Duration
	CBFailureRatio  float64
}

// Validate checks that required configuration is present.
func (c *Config) Validate() error {
	for _, field := range []struct {
		key, value string
	}{
		{"JWT_SECRET", c.JWTSecret},
		{"AUTH_SERVICE_URL", c.AuthServiceURL},
		{"FILE_SERVICE_URL", c.FileServiceURL},
		{"DOCUMENT_SERVICE_URL", c.DocumentServiceURL},
		{"COLLAB_SERVICE_URL", c.CollabServiceURL},
		{"NOTIFICATION_SERVICE_URL", c.NotificationServiceURL},
		{"SEARCH_SERVICE_URL", c.SearchServiceURL},
		{"ANALYTICS_SERVICE_URL", c.AnalyticsServiceURL},
		{"ADMIN_SERVICE_URL", c.AdminServiceURL},
		{"AUDIT_SERVICE_URL", c.AuditServiceURL},
		{"REPORT_SERVICE_URL", c.ReportServiceURL},
	} {
		if strings.TrimSpace(field.value) == "" {
			return fmt.Errorf("%s must be set", field.key)
		}
	}
	return nil
}

// Load reads configuration from environment variables with defaults for optional settings.
func Load() *Config {
	return &Config{
		Port:     getEnv("PORT", "8080"),
		LogLevel: getEnv("LOG_LEVEL", "info"),

		AuthServiceURL:         os.Getenv("AUTH_SERVICE_URL"),
		FileServiceURL:         os.Getenv("FILE_SERVICE_URL"),
		DocumentServiceURL:     os.Getenv("DOCUMENT_SERVICE_URL"),
		CollabServiceURL:       os.Getenv("COLLAB_SERVICE_URL"),
		NotificationServiceURL: os.Getenv("NOTIFICATION_SERVICE_URL"),
		SearchServiceURL:       os.Getenv("SEARCH_SERVICE_URL"),
		AnalyticsServiceURL:    os.Getenv("ANALYTICS_SERVICE_URL"),
		AdminServiceURL:        os.Getenv("ADMIN_SERVICE_URL"),
		AuditServiceURL:        os.Getenv("AUDIT_SERVICE_URL"),
		ReportServiceURL:       os.Getenv("REPORT_SERVICE_URL"),

		RedisHost: getEnv("REDIS_HOST", ""),
		RedisPort: getEnv("REDIS_PORT", "6379"),

		RateLimitRPS: getEnvInt("RATE_LIMIT_RPS", 100),

		JWTSecret:     os.Getenv("JWT_SECRET"),
		JWTPeerSecret: getEnv("JWT_PEER_SECRET", ""),

		CORSAllowedOrigins: getEnvSlice("CORS_ALLOWED_ORIGINS", []string{"http://localhost:3000", "http://localhost:4200", "https://localhost", "capacitor://localhost"}),
		CORSAllowedMethods: getEnvSlice("CORS_ALLOWED_METHODS", []string{"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}),
		CORSAllowedHeaders: getEnvSlice("CORS_ALLOWED_HEADERS", []string{"Accept", "Authorization", "Content-Type", "X-Request-ID"}),
		CORSMaxAge:         getEnvInt("CORS_MAX_AGE", 300),

		ShutdownTimeout: time.Duration(getEnvInt("SHUTDOWN_TIMEOUT_SECONDS", 30)) * time.Second,

		CBMaxRequests:  uint32(getEnvInt("CB_MAX_REQUESTS", 5)),
		CBInterval:     time.Duration(getEnvInt("CB_INTERVAL_SECONDS", 60)) * time.Second,
		CBTimeout:      time.Duration(getEnvInt("CB_TIMEOUT_SECONDS", 30)) * time.Second,
		CBFailureRatio: getEnvFloat("CB_FAILURE_RATIO", 0.6),
	}
}

// RedisAddr returns host:port of the chaos-flag Redis, or "" when unset.
func (c *Config) RedisAddr() string {
	if c.RedisHost == "" {
		return ""
	}
	return c.RedisHost + ":" + c.RedisPort
}

// ServiceRoutes returns a map of route prefix to backend service URL.
func (c *Config) ServiceRoutes() map[string]string {
	return map[string]string{
		"/api/v1/auth":          c.AuthServiceURL,
		"/api/v1/files":         c.FileServiceURL,
		"/api/v1/folders":       c.FileServiceURL,
		"/api/v1/documents":     c.DocumentServiceURL,
		"/api/v1/templates":     c.DocumentServiceURL,
		"/api/v1/collab":        c.CollabServiceURL,
		"/socket.io":            c.CollabServiceURL,
		"/api/v1/notifications": c.NotificationServiceURL,
		"/api/v1/preferences":   c.NotificationServiceURL,
		"/api/v1/search":        c.SearchServiceURL,
		"/api/v1/analytics":     c.AnalyticsServiceURL,
		"/api/v1/admin":         c.AdminServiceURL,
		"/api/v1/audit":         c.AuditServiceURL,
		"/api/v1/reports":       c.ReportServiceURL,
		"/api/v1/settings":      c.AuthServiceURL,
	}
}

func getEnv(key, fallback string) string {
	if val, ok := os.LookupEnv(key); ok {
		return val
	}
	return fallback
}

func getEnvInt(key string, fallback int) int {
	if val, ok := os.LookupEnv(key); ok {
		if i, err := strconv.Atoi(val); err == nil {
			return i
		}
	}
	return fallback
}

func getEnvFloat(key string, fallback float64) float64 {
	if val, ok := os.LookupEnv(key); ok {
		if f, err := strconv.ParseFloat(val, 64); err == nil {
			return f
		}
	}
	return fallback
}

func getEnvSlice(key string, fallback []string) []string {
	if val, ok := os.LookupEnv(key); ok && val != "" {
		return strings.Split(val, ",")
	}
	return fallback
}
