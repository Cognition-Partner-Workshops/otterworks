"""Authenticate gateway requests and internal service calls."""

from __future__ import annotations

from hmac import compare_digest

import structlog
from flask import g, jsonify, request

logger = structlog.get_logger()

PUBLIC_PATHS = {"/health", "/health/ready", "/metrics"}


def require_auth(app):
    """Only the authenticated gateway can assert a user identity."""
    auth_config = app.config["APP_CONFIG"].auth

    @app.before_request
    def _check_auth():
        if app.testing and not auth_config.require_auth:
            return None

        path = request.path
        if path in PUBLIC_PATHS:
            return None

        user_id = request.headers.get("X-User-ID", "").strip()
        gateway_token = request.headers.get("X-Gateway-Backend-Token", "")
        if user_id and auth_config.gateway_token and compare_digest(
            gateway_token.encode(), auth_config.gateway_token.encode()
        ):
            g.gateway_user_id = user_id
            return None

        if auth_config.service_token:
            token = _extract_bearer_token()
            if token and compare_digest(token.encode(), auth_config.service_token.encode()):
                return None

        endpoint = request.endpoint or ""
        logger.warning("auth_rejected", endpoint=endpoint, path=path)
        return jsonify({"error": "unauthorized"}), 401


def _extract_bearer_token() -> str:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""
