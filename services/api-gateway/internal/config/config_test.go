package config

import (
	"os"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestRequiredConfig(t *testing.T) {
	required := map[string]string{
		"JWT_SECRET":               "test-signing-key",
		"AUTH_SERVICE_URL":         "http://auth-service:8081",
		"FILE_SERVICE_URL":         "http://file-service:8082",
		"DOCUMENT_SERVICE_URL":     "http://document-service:8083",
		"COLLAB_SERVICE_URL":       "http://collab-service:8084",
		"NOTIFICATION_SERVICE_URL": "http://notification-service:8086",
		"SEARCH_SERVICE_URL":       "http://search-service:8087",
		"ANALYTICS_SERVICE_URL":    "http://analytics-service:8088",
		"ADMIN_SERVICE_URL":        "http://admin-service:8089",
		"AUDIT_SERVICE_URL":        "http://audit-service:8090",
		"REPORT_SERVICE_URL":       "http://report-service:8091",
	}
	for key, value := range required {
		t.Setenv(key, value)
	}
	t.Setenv("REDIS_HOST", "")
	t.Setenv("JWT_PEER_SECRET", "")
	require.NoError(t, Load().Validate())

	for key := range required {
		t.Run(key+"/missing", func(t *testing.T) {
			t.Setenv(key, "")
			require.NoError(t, os.Unsetenv(key))
			require.EqualError(t, Load().Validate(), key+" must be set")
		})
		t.Run(key+"/empty", func(t *testing.T) {
			t.Setenv(key, "")
			require.EqualError(t, Load().Validate(), key+" must be set")
		})
		t.Run(key+"/blank", func(t *testing.T) {
			t.Setenv(key, " \t ")
			require.EqualError(t, Load().Validate(), key+" must be set")
		})
	}
}
