"""Enforce backend authentication for document collection reads."""

import os
from hmac import compare_digest

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

COLLECTION_PATHS = {
    "/api/v1/documents",
    "/api/v1/documents/",
    "/api/v1/documents/search",
}


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def authenticate_backend(request: Request, call_next):
        expected = os.environ.get("GATEWAY_BACKEND_TOKEN", "")
        supplied = request.headers.get("X-Gateway-Backend-Token", "")
        if not expected or not compare_digest(expected.encode(), supplied.encode()):
            if request.method == "GET" and request.url.path in COLLECTION_PATHS:
                return JSONResponse({"detail": "Backend authentication required"}, status_code=401)

            request.scope["headers"] = [
                (name, value)
                for name, value in request.scope["headers"]
                if name != b"x-user-id"
            ]
        return await call_next(request)
