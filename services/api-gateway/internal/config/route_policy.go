package config

import (
	"strconv"
	"strings"
	"time"
)

type RoutePolicy struct {
	Timeout        time.Duration
	HeadersOnly    bool
	MaxInFlight    int
	CBMaxRequests  uint32
	CBInterval     time.Duration
	CBTimeout      time.Duration
	CBFailureRatio float64
}

func (c *Config) RoutePolicy(prefix string) RoutePolicy {
	name := strings.TrimPrefix(strings.TrimPrefix(prefix, "/api/v1/"), "/")
	key := "ROUTE_" + strings.ToUpper(strings.NewReplacer("/", "_", ".", "_", "-", "_").Replace(name))
	policy := RoutePolicy{
		Timeout:        25 * time.Second,
		MaxInFlight:    256,
		CBMaxRequests:  c.CBMaxRequests,
		CBInterval:     c.CBInterval,
		CBTimeout:      c.CBTimeout,
		CBFailureRatio: c.CBFailureRatio,
	}
	switch prefix {
	case "/api/v1/files", "/api/v1/reports":
		policy.Timeout = 28 * time.Second
	case "/socket.io":
		policy.Timeout = 28 * time.Second
		policy.HeadersOnly = true
		policy.MaxInFlight = 1024
	}

	if v := routeSeconds(key + "_TIMEOUT_SECONDS"); v > 0 {
		policy.Timeout = v
	}
	if v := getEnvInt(key+"_MAX_IN_FLIGHT", 0); v > 0 {
		policy.MaxInFlight = v
	}
	if v, err := strconv.ParseUint(getEnv(key+"_CB_MAX_REQUESTS", ""), 10, 32); err == nil && v > 0 {
		policy.CBMaxRequests = uint32(v)
	}
	if v := routeSeconds(key + "_CB_INTERVAL_SECONDS"); v >= 0 {
		policy.CBInterval = v
	}
	if v := routeSeconds(key + "_CB_TIMEOUT_SECONDS"); v > 0 {
		policy.CBTimeout = v
	}
	if v := getEnvFloat(key+"_CB_FAILURE_RATIO", 0); v > 0 && v <= 1 {
		policy.CBFailureRatio = v
	}
	return policy
}

func routeSeconds(key string) time.Duration {
	const maxSeconds = (1<<63 - 1) / int64(time.Second)
	v := int64(getEnvInt(key, -1))
	if v < 0 || v > maxSeconds {
		return -1
	}
	return time.Duration(v) * time.Second
}
