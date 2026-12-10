package main

import (
	"context"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/go-chi/chi/v5"
	chimw "github.com/go-chi/chi/v5/middleware"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"github.com/rs/zerolog"
	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"

	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/chaos"
	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/config"
	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/health"
	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/middleware"
	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/proxy"
	"github.com/Cognition-Partner-Workshops/otterworks/services/api-gateway/internal/telemetry"
)

func main() {
	cfg := config.Load()
	if err := cfg.Validate(); err != nil {
		l := zerolog.New(os.Stdout).With().Timestamp().Logger()
		l.Fatal().Err(err).Msg("invalid configuration")
	}

	// Structured JSON logging
	zerolog.TimeFieldFormat = zerolog.TimeFormatUnix
	logger := zerolog.New(os.Stdout).With().
		Timestamp().
		Str("service", "api-gateway").
		Logger()

	middleware.SetLogLevel(cfg.LogLevel)

	// OpenTelemetry traces, metrics, and logs
	logHook, shutdownTelemetry := telemetry.Init(context.Background(), "api-gateway")
	if logHook != nil {
		logger = logger.Hook(logHook)
	}

	// Circuit breaker manager
	cbManager := proxy.NewCircuitBreakerManager(proxy.CircuitBreakerConfig{
		MaxRequests:  cfg.CBMaxRequests,
		Interval:     cfg.CBInterval,
		Timeout:      cfg.CBTimeout,
		FailureRatio: cfg.CBFailureRatio,
	})

	// Build routes
	var routes []proxy.Route
	for prefix, target := range cfg.ServiceRoutes() {
		routes = append(routes, proxy.Route{
			Prefix:    prefix,
			TargetURL: target,
		})
	}

	// Create main router
	r := chi.NewRouter()

	// Global middleware stack
	r.Use(func(next http.Handler) http.Handler {
		return otelhttp.NewHandler(next, "api-gateway")
	})
	r.Use(middleware.RequestID)
	r.Use(chimw.RealIP)
	r.Use(middleware.Metrics)
	r.Use(middleware.Logger(logger))
	r.Use(chimw.Recoverer)
	r.Use(chimw.Compress(5))

	// Rate limiting
	rateLimiter := middleware.NewRateLimiter(cfg.RateLimitRPS)
	r.Use(rateLimiter.Handler)

	// CORS
	r.Use(middleware.CORS(middleware.CORSConfig{
		AllowedOrigins:   cfg.CORSAllowedOrigins,
		AllowedMethods:   cfg.CORSAllowedMethods,
		AllowedHeaders:   cfg.CORSAllowedHeaders,
		ExposedHeaders:   []string{"Link", "X-Request-ID"},
		AllowCredentials: true,
		MaxAge:           cfg.CORSMaxAge,
	}))

	// JWT validation
	r.Use(middleware.JWTAuth(middleware.JWTConfig{
		Secret:              cfg.JWTSecret,
		PeerSecret:          cfg.JWTPeerSecret,
		PublicPath:          middleware.DefaultPublicPaths(),
		PrefixPath:          middleware.DefaultPrefixPaths(),
		ProtectedPrefixPath: routePrefixes(routes),
	}))

	// Health check
	r.Get("/health", health.Handler())

	// Prometheus metrics
	r.Handle("/metrics", promhttp.Handler())

	// Mount reverse proxy routes
	proxyRouter := proxy.NewRouter(proxy.RouterConfig{
		Routes:        routes,
		CBManager:     cbManager,
		Logger:        logger,
		EnableTracing: true,
	})
	// Chaos: mobile-latency (scripts/bug-catalog.yaml). Runs after auth so a
	// rejected request is never delayed.
	chaosFlags := chaos.NewRedis(cfg.RedisAddr())
	r.Mount("/", middleware.MobileLatency(chaosFlags)(proxyRouter))

	// HTTP server
	srv := &http.Server{
		Addr:         ":" + cfg.Port,
		Handler:      r,
		ReadTimeout:  15 * time.Second,
		WriteTimeout: 30 * time.Second,
		IdleTimeout:  60 * time.Second,
	}

	// Start server in background
	go func() {
		logger.Info().Str("port", cfg.Port).Msg("API Gateway starting")
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			logger.Fatal().Err(err).Msg("server failed")
		}
	}()

	// Graceful shutdown
	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGINT, syscall.SIGTERM)
	<-quit
	logger.Info().Msg("shutting down server...")

	ctx, cancel := context.WithTimeout(context.Background(), cfg.ShutdownTimeout)
	defer cancel()

	if err := srv.Shutdown(ctx); err != nil {
		logger.Fatal().Err(err).Msg("server forced to shutdown")
	}

	if shutdownTelemetry != nil {
		if err := shutdownTelemetry(ctx); err != nil {
			logger.Error().Err(err).Msg("failed to shutdown telemetry")
		}
	}

	logger.Info().Msg("server exited")
}

func routePrefixes(routes []proxy.Route) []string {
	prefixes := make([]string, 0, len(routes))
	for _, route := range routes {
		prefixes = append(prefixes, route.Prefix)
	}
	return prefixes
}
