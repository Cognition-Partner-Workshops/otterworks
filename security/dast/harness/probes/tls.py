"""TLS handshake attack cases: what the edge negotiates before any HTTP is sent."""

from __future__ import annotations

import os
import socket
import struct
from dataclasses import dataclass
from urllib.parse import urlsplit

from .base import Evidence, Result, Severity, Verdict, probe
from .context import ScanContext

#: IANA TLS Supported Groups. X25519MLKEM768 is the hybrid browsers ship: a
#: classical X25519 exchange combined with ML-KEM-768 (FIPS 203), so the session
#: key survives if either half is broken.
X25519MLKEM768 = 0x11EC
GROUP_NAMES = {
    X25519MLKEM768: "X25519MLKEM768",
    0x001D: "x25519",
    0x0017: "secp256r1",
    0x0018: "secp384r1",
}
#: Hybrid first, the way a post-quantum-capable client orders them.
OFFERED_GROUPS = tuple(GROUP_NAMES)

#: The ServerHello.random that marks a HelloRetryRequest (RFC 8446 section 4.1.3).
HELLO_RETRY_REQUEST = bytes.fromhex(
    "cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c"
)

_HANDSHAKE, _ALERT = 22, 21
_SERVER_HELLO = 2
_EXT_SERVER_NAME, _EXT_GROUPS, _EXT_SIG_ALGS = 0, 10, 13
_EXT_VERSIONS, _EXT_KEY_SHARE = 43, 51


@dataclass
class ServerAnswer:
    """What the server said to the ClientHello, reduced to what the verdict needs."""

    kind: str  # "retry" | "server_hello" | "alert" | "other"
    group: int | None = None
    alert: int | None = None

    def describe(self) -> str:
        if self.kind == "alert":
            return f"TLS alert {self.alert}"
        if self.group is None:
            return self.kind
        name = GROUP_NAMES.get(self.group, "unknown group")
        return f"{self.kind} selected_group={name} (0x{self.group:04x})"


def _vector(length_bytes: int, body: bytes) -> bytes:
    return len(body).to_bytes(length_bytes, "big") + body


def client_hello(host: str, groups: tuple[int, ...] = OFFERED_GROUPS) -> bytes:
    """A TLS 1.3 ClientHello that names its groups but sends no key share.

    An empty key_share makes the server answer with a HelloRetryRequest naming
    the group it would use (RFC 8446 section 4.2.8), so the probe learns the
    server's choice without implementing ML-KEM and without completing a session.
    """
    name = host.encode("idna")
    extensions = (
        (_EXT_SERVER_NAME, _vector(2, b"\x00" + _vector(2, name))),
        (_EXT_VERSIONS, _vector(1, b"\x03\x04")),
        (_EXT_GROUPS, _vector(2, b"".join(struct.pack(">H", g) for g in groups))),
        (
            _EXT_SIG_ALGS,
            _vector(2, bytes.fromhex("040308040401050308050501080606010807")),
        ),
        (_EXT_KEY_SHARE, _vector(2, b"")),
    )
    body = (
        b"\x03\x03"
        + os.urandom(32)
        + _vector(1, os.urandom(32))
        + _vector(2, bytes.fromhex("130113021303"))
        + _vector(1, b"\x00")
        + _vector(2, b"".join(struct.pack(">H", t) + _vector(2, data) for t, data in extensions))
    )
    handshake = b"\x01" + _vector(3, body)
    return b"\x16\x03\x01" + _vector(2, handshake)


def parse_answer(record: bytes) -> ServerAnswer:
    """Read the first TLS record of the server's reply."""
    if len(record) < 5:
        return ServerAnswer("other")
    content_type, payload = record[0], record[5 : 5 + int.from_bytes(record[3:5], "big")]
    if content_type == _ALERT and len(payload) >= 2:
        return ServerAnswer("alert", alert=payload[1])
    if content_type != _HANDSHAKE or len(payload) < 39 or payload[0] != _SERVER_HELLO:
        return ServerAnswer("other")
    random = payload[6:38]
    cursor = 38
    cursor += 1 + payload[cursor]  # legacy_session_id_echo
    cursor += 3  # cipher suite, compression method
    end = cursor + 2 + int.from_bytes(payload[cursor : cursor + 2], "big")
    cursor += 2
    group = None
    while cursor + 4 <= min(end, len(payload)):
        ext_type, ext_len = struct.unpack(">HH", payload[cursor : cursor + 4])
        if ext_type == _EXT_KEY_SHARE and ext_len >= 2:
            group = int.from_bytes(payload[cursor + 4 : cursor + 6], "big")
        cursor += 4 + ext_len
    return ServerAnswer("retry" if random == HELLO_RETRY_REQUEST else "server_hello", group)


def _read_record(sock: socket.socket) -> bytes:
    data = b""
    while len(data) < 5 or len(data) < 5 + int.from_bytes(data[3:5], "big"):
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def negotiate(host: str, port: int, timeout: float = 10.0) -> ServerAnswer:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(client_hello(host))
        return parse_answer(_read_record(sock))


@probe(
    finding_id="DAST-TLS-NO-PQ-KEY-EXCHANGE",
    title="TLS endpoint does not negotiate a post-quantum hybrid key exchange",
    # No attack on this exists today: the exposure is traffic recorded now and
    # decrypted once a large quantum computer exists.
    severity=Severity.LOW,
    owasp="API8:2023 Security Misconfiguration",
    cwe="CWE-327",
    service="ingress",
    remediation=(
        "Terminate TLS 1.3 on a stack that implements X25519MLKEM768 and keep it "
        "first in the ingress's curve preferences, ahead of the classical groups "
        "kept for older clients."
    ),
    requires_identity=False,
)
def tls_no_pq_key_exchange(ctx: ScanContext) -> Result:
    self = tls_no_pq_key_exchange.probe
    url = urlsplit(ctx.base_url)
    if url.scheme != "https" or not url.hostname:
        return self.result(
            Verdict.INCONCLUSIVE,
            f"{ctx.base_url} is not a TLS listener, so there is no key exchange to grade",
        )
    port = url.port or 443
    offered = ", ".join(GROUP_NAMES[g] for g in OFFERED_GROUPS)
    request = f"TLS 1.3 ClientHello {url.hostname}:{port} supported_groups=[{offered}] key_share=[]"
    try:
        answer = negotiate(url.hostname, port)
    except OSError as exc:
        return self.result(
            Verdict.INCONCLUSIVE,
            f"TLS handshake with {url.hostname}:{port} failed: {exc}",
            [Evidence(request=request, note=str(exc))],
        )
    evidence = [Evidence(request=request, response_excerpt=answer.describe())]
    if answer.kind != "retry" or answer.group is None:
        # An alert or a plain ServerHello means the server did not take part in
        # TLS 1.3 group selection at all; the offer was never weighed.
        return self.result(
            Verdict.INCONCLUSIVE,
            f"the server did not select a key-exchange group ({answer.describe()})",
            evidence,
        )
    name = GROUP_NAMES.get(answer.group, f"0x{answer.group:04x}")
    if answer.group == X25519MLKEM768:
        return self.result(
            Verdict.SECURE, f"offered {offered}; the server selected {name}", evidence
        )
    return self.result(
        Verdict.VULNERABLE,
        f"offered X25519MLKEM768 first; the server selected classical {name}, so "
        "traffic recorded today can be decrypted once the key exchange is broken",
        evidence,
    )
