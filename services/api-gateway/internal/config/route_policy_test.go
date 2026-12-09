package config

import (
	"testing"
	"time"

	"github.com/stretchr/testify/require"
)

func TestRoutePolicyOverridesOnlyTheNamedPrefix(t *testing.T) {
	t.Setenv("CB_TIMEOUT_SECONDS", "42")
	t.Setenv("ROUTE_FILES_TIMEOUT_SECONDS", "12")
	t.Setenv("ROUTE_FILES_MAX_IN_FLIGHT", "24")
	t.Setenv("ROUTE_FILES_CB_MAX_REQUESTS", "3")
	t.Setenv("ROUTE_FILES_CB_INTERVAL_SECONDS", "0")
	t.Setenv("ROUTE_FILES_CB_TIMEOUT_SECONDS", "7")
	t.Setenv("ROUTE_FILES_CB_FAILURE_RATIO", "0.75")
	t.Setenv("ROUTE_SOCKET_IO_TIMEOUT_SECONDS", "29")
	t.Setenv("ROUTE_FOLDERS_MAX_IN_FLIGHT", "-1")
	t.Setenv("ROUTE_FOLDERS_CB_FAILURE_RATIO", "NaN")
	cfg := Load()
	require.Equal(t, RoutePolicy{
		Timeout:        12 * time.Second,
		MaxInFlight:    24,
		CBMaxRequests:  3,
		CBInterval:     0,
		CBTimeout:      7 * time.Second,
		CBFailureRatio: 0.75,
	}, cfg.RoutePolicy("/api/v1/files"))

	folders := cfg.RoutePolicy("/api/v1/folders")
	require.Equal(t, 25*time.Second, folders.Timeout)
	require.Equal(t, 256, folders.MaxInFlight)
	require.Equal(t, 42*time.Second, folders.CBTimeout)
	require.Equal(t, cfg.CBFailureRatio, folders.CBFailureRatio)
	socket := cfg.RoutePolicy("/socket.io")
	require.True(t, socket.HeadersOnly)
	require.Equal(t, 29*time.Second, socket.Timeout)
	require.Equal(t, 1024, socket.MaxInFlight)
}

func TestRoutePolicyBreakerProbeLimitFitsUint32(t *testing.T) {
	t.Setenv("CB_MAX_REQUESTS", "5")
	cfg := Load()
	t.Setenv("ROUTE_FILES_CB_MAX_REQUESTS", "4294967295")
	require.Equal(t, ^uint32(0), cfg.RoutePolicy("/api/v1/files").CBMaxRequests)
	t.Setenv("ROUTE_FILES_CB_MAX_REQUESTS", "4294967296")
	require.Equal(t, uint32(5), cfg.RoutePolicy("/api/v1/files").CBMaxRequests)
}
