"""Authentication middleware for the search service.

Public endpoints (health, metrics) are exempt. All other endpoints accept
either of two authentication modes:

* A valid service-to-service token via ``Authorization: Bearer <token>``
  (used by trusted internal callers such as the SQS indexer or admin
  reindex jobs).
* The ``X-User-ID`` header injected by the API gateway after it has
  validated the caller's JWT (used by user-facing requests proxied
  through the gateway).

If a service token is configured the middleware will accept it on any
endpoint; if it is not configured (e.g. local dev), only the gateway
identity path is available and internal endpoints become reachable only
via the gateway.
"""

from __future__ import annotations

import hmac

import structlog
from flask import current_app, jsonify, request

logger = structlog.get_logger()

PUBLIC_PREFIXES = ("/health", "/metrics")
USER_ROLES_HEADER = "X-User-Roles"
ADMIN_ROLE = "ADMIN"


def require_auth(app):
    """Register a ``before_request`` hook that enforces authentication.

    * Requests to health/metrics paths are always allowed.
    * All other requests must present either a valid service token in
      the ``Authorization`` header or an ``X-User-ID`` header set by
      the API gateway after JWT validation.
    """
    auth_config = app.config["APP_CONFIG"].auth

    @app.before_request
    def _check_auth():
        if not auth_config.require_auth:
            return None

        path = request.path
        if any(path.startswith(p) for p in PUBLIC_PREFIXES):
            return None

        # Accept a valid service token if one is configured.
        if auth_config.service_token:
            token = _extract_bearer_token()
            if token and token == auth_config.service_token:
                return None

        # Otherwise require gateway-injected user identity.
        user_id = request.headers.get("X-User-ID", "").strip()
        if user_id:
            return None

        endpoint = request.endpoint or ""
        logger.warning("auth_rejected", endpoint=endpoint, path=path)
        return jsonify({"error": "unauthorized"}), 401


def caller_is_admin() -> bool:
    """Return True if the caller may use admin-only endpoints.

    Trusted callers are holders of the service token, or users whose
    gateway-set ``X-User-Roles`` header (taken from the validated JWT and
    always overwritten by the gateway) contains the admin role.
    """
    auth_config = current_app.config["APP_CONFIG"].auth
    if not auth_config.require_auth:
        return True
    if auth_config.service_token:
        token = _extract_bearer_token()
        if token and hmac.compare_digest(token, auth_config.service_token):
            return True
    roles = {r.strip().upper() for r in request.headers.get(USER_ROLES_HEADER, "").split(",")}
    return ADMIN_ROLE in roles


def _extract_bearer_token() -> str:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""
