"""Gunicorn configuration with post_fork OpenTelemetry initialization."""

from __future__ import annotations

preload_app = False


def post_fork(_server, _worker) -> None:  # type: ignore[no-untyped-def]
    """Initialize OpenTelemetry SDK inside each forked worker process."""
    from app.telemetry import init_telemetry_providers

    init_telemetry_providers()
