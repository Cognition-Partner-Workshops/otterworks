"""Share-link tokens for read-only document links.

A share link is stateless: the token is an HMAC-SHA256 of the document id keyed
with the server-held ``SHARE_LINK_SECRET``, so any replica holding the secret can
validate a link without a shared lookup table, and nobody without it can derive
one.
"""

from __future__ import annotations

import hashlib
import hmac
import os

import structlog

logger = structlog.get_logger()

TOKEN_LENGTH = 32
_DOMAIN = b"otterworks-share-link:v1:"


class ShareLinkNotConfiguredError(RuntimeError):
    """Raised when a share token is requested but no signing secret is set."""


class ShareLinkService:
    """Mints and validates read-only share tokens for documents."""

    def __init__(self, secret: str | None = None):
        self._secret = (secret or os.environ.get("SHARE_LINK_SECRET", "")).encode()

    def _digest(self, document_id: str) -> str:
        if not self._secret:
            raise ShareLinkNotConfiguredError("SHARE_LINK_SECRET is not set")
        mac = hmac.new(self._secret, _DOMAIN + document_id.encode(), hashlib.sha256)
        return mac.hexdigest()[:TOKEN_LENGTH]

    def mint_token(self, document_id: str) -> str:
        """Return the share token for a document."""
        return self._digest(document_id)

    def verify_token(self, document_id: str, token: str) -> bool:
        """Return True when the token is a valid share token for the document."""
        try:
            expected = self._digest(document_id)
        except ShareLinkNotConfiguredError:
            logger.warning("share_link_secret_missing", document_id=document_id)
            return False
        ok = hmac.compare_digest(expected.encode(), token.encode())
        if not ok:
            logger.info("share_token_rejected", document_id=document_id)
        return ok
