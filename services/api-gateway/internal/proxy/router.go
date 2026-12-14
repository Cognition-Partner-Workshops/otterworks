package proxy

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/rs/zerolog"
	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"

	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/middleware"
)

// Route defines a mapping from a URL prefix to a backend service.
type Route struct {
	Prefix      string
	TargetURL   string
	Timeout     time.Duration
	HeadersOnly bool
	MaxInFlight int
	Breaker     *CircuitBreakerConfig
}

// RouterConfig holds configuration for the reverse proxy router.
type RouterConfig struct {
	Routes        []Route
	CBManager     *CircuitBreakerManager
	Logger        zerolog.Logger
	EnableTracing bool
}

// NewRouter creates a chi router with all service routes mounted.
func NewRouter(cfg RouterConfig) chi.Router {
	r := chi.NewRouter()

	for _, route := range cfg.Routes {
		route := route // capture loop var
		r.Route(route.Prefix, func(sub chi.Router) {
			handler := newProxyHandler(route, cfg)
			sub.HandleFunc("/*", handler)
			sub.HandleFunc("/", handler)
		})
	}
	r.NotFound(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusNotFound)
		json.NewEncoder(w).Encode(map[string]string{
			"error": "route not found",
		})
	})

	return r
}

func newProxyHandler(route Route, cfg RouterConfig) http.HandlerFunc {
	// The full request path (e.g. /api/v1/auth/register) is preserved in
	// req.URL.Path, so the target URL should be just the backend host.
	// httputil.ReverseProxy joins the target path with req.URL.Path.
	target, err := url.Parse(route.TargetURL)
	if err != nil {
		cfg.Logger.Fatal().Err(err).Str("target", route.TargetURL).Msg("invalid proxy target URL")
	}

	proxy := httputil.NewSingleHostReverseProxy(target)
	if route.HeadersOnly && route.Timeout > 0 {
		transport := http.DefaultTransport.(*http.Transport).Clone()
		transport.ResponseHeaderTimeout = route.Timeout
		proxy.Transport = transport
	}

	// Wrap the default director to forward authenticated user identity.
	// The auth-service issues JWTs with the user ID in the standard "sub" claim
	// (claims.Subject). Fall back to the custom "user_id" claim for compatibility.
	defaultDirector := proxy.Director
	proxy.Director = func(req *http.Request) {
		defaultDirector(req)
		if claims := middleware.GetJWTClaims(req.Context()); claims != nil {
			userID := claims.Subject
			if userID == "" {
				userID = claims.UserID
			}
			if userID != "" {
				req.Header.Set("X-User-ID", userID)
			}
		}
	}

	proxy.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
		cfg.Logger.Error().
			Err(err).
			Str("target", route.TargetURL).
			Str("path", r.URL.Path).
			Str("method", r.Method).
			Msg("proxy error")

		status, message := http.StatusBadGateway, "service unavailable"
		var upstreamErr net.Error
		if errors.Is(r.Context().Err(), context.DeadlineExceeded) ||
			(route.HeadersOnly && errors.As(err, &upstreamErr) && upstreamErr.Timeout()) {
			status, message = http.StatusGatewayTimeout, "service timed out"
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		_ = json.NewEncoder(w).Encode(map[string]string{
			"error":  message,
			"target": route.Prefix,
		})
	}

	var handler http.Handler = proxy
	if cfg.EnableTracing {
		handler = otelhttp.NewHandler(proxy, "proxy:"+route.Prefix)
	}

	breakerConfig := cfg.CBManager.config
	if route.Breaker != nil {
		breakerConfig = *route.Breaker
	}
	cb := cfg.CBManager.get(route.Prefix, breakerConfig)
	var slots chan struct{}
	if route.MaxInFlight > 0 {
		slots = make(chan struct{}, route.MaxInFlight)
	}

	return func(w http.ResponseWriter, r *http.Request) {
		if slots != nil {
			select {
			case slots <- struct{}{}:
				defer func() { <-slots }()
			default:
				writeRejection(w, route.Prefix, "route concurrency limit reached")
				return
			}
		}
		if !route.HeadersOnly && route.Timeout > 0 {
			ctx, cancel := context.WithTimeout(r.Context(), route.Timeout)
			defer cancel()
			r = r.WithContext(ctx)
		}
		if err := cb.Execute(handler, w, r); err != nil {
			cfg.Logger.Warn().
				Str("circuit_breaker", route.Prefix).
				Str("state", cb.State().String()).
				Msg("circuit breaker rejected request")

			writeRejection(w, route.Prefix, "circuit breaker open")
		}
	}
}

func writeRejection(w http.ResponseWriter, prefix, reason string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusServiceUnavailable)
	_ = json.NewEncoder(w).Encode(map[string]string{
		"error":   "service temporarily unavailable",
		"service": prefix,
		"reason":  reason,
	})
}
