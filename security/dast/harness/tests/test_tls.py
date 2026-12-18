"""The key-exchange probe grades the group a server selects, and nothing else.

The false pass to guard against is reading "the handshake did not get that far"
as either verdict: only a HelloRetryRequest naming a group is evidence.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from probes import tls  # noqa: E402
from probes.base import Verdict  # noqa: E402
from probes.tls import (  # noqa: E402
    HELLO_RETRY_REQUEST,
    X25519MLKEM768,
    ServerAnswer,
    client_hello,
    parse_answer,
    tls_no_pq_key_exchange,
)


class StubContext:
    def __init__(self, base_url: str = "https://api-t-demo.example.test"):
        self.base_url = base_url


def server_hello(group: int | None, random: bytes = HELLO_RETRY_REQUEST) -> bytes:
    extensions = struct.pack(">HHH", 43, 2, 0x0304)
    if group is not None:
        extensions += struct.pack(">HHH", 51, 2, group)
    body = (
        b"\x03\x03"
        + random
        + b"\x20"
        + bytes(32)
        + b"\x13\x01\x00"
        + struct.pack(">H", len(extensions))
        + extensions
    )
    handshake = b"\x02" + len(body).to_bytes(3, "big") + body
    return b"\x16\x03\x03" + struct.pack(">H", len(handshake)) + handshake


def answer_with(monkeypatch, answer: ServerAnswer | Exception) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []

    def negotiate(host: str, port: int, timeout: float = 10.0) -> ServerAnswer:
        calls.append((host, port))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(tls, "negotiate", negotiate)
    return calls


def test_client_hello_offers_the_hybrid_first_and_no_key_share() -> None:
    hello = client_hello("api-t-demo.example.test")
    assert hello[0] == 22 and int.from_bytes(hello[3:5], "big") == len(hello) - 5
    groups = b"".join(struct.pack(">H", g) for g in tls.OFFERED_GROUPS)
    assert struct.pack(">HHH", 10, len(groups) + 2, len(groups)) + groups in hello
    assert groups[:2] == struct.pack(">H", X25519MLKEM768)
    assert hello.endswith(struct.pack(">HHH", 51, 2, 0))
    assert b"api-t-demo.example.test" in hello


@pytest.mark.parametrize("group", [X25519MLKEM768, 0x001D])
def test_a_hello_retry_request_yields_the_selected_group(group: int) -> None:
    assert parse_answer(server_hello(group)) == ServerAnswer("retry", group)


def test_a_plain_server_hello_is_not_a_retry() -> None:
    assert parse_answer(server_hello(0x001D, random=bytes(32))).kind == "server_hello"


def test_an_alert_and_garbage_are_told_apart_from_a_selection() -> None:
    assert parse_answer(b"\x15\x03\x03\x00\x02\x02\x28") == ServerAnswer("alert", alert=40)
    assert parse_answer(b"").kind == "other"
    assert parse_answer(b"HTTP/1.1 400 Bad Request\r\n").kind == "other"


def test_selecting_the_hybrid_is_secure(monkeypatch) -> None:
    calls = answer_with(monkeypatch, ServerAnswer("retry", X25519MLKEM768))
    result = tls_no_pq_key_exchange(StubContext("https://api-t-demo.example.test:8443/"))
    assert result.verdict is Verdict.SECURE
    assert calls == [("api-t-demo.example.test", 8443)]
    assert "X25519MLKEM768" in result.evidence[0].response_excerpt


def test_selecting_a_classical_group_is_vulnerable(monkeypatch) -> None:
    calls = answer_with(monkeypatch, ServerAnswer("retry", 0x001D))
    result = tls_no_pq_key_exchange(StubContext())
    assert result.verdict is Verdict.VULNERABLE
    assert calls == [("api-t-demo.example.test", 443)]
    assert "x25519" in result.detail


@pytest.mark.parametrize(
    "answer",
    [
        ServerAnswer("alert", alert=40),
        ServerAnswer("server_hello", 0x001D),
        ServerAnswer("retry"),
        ServerAnswer("other"),
        ConnectionRefusedError("refused"),
        TimeoutError("timed out"),
    ],
)
def test_no_group_selection_is_inconclusive(monkeypatch, answer) -> None:
    answer_with(monkeypatch, answer)
    assert tls_no_pq_key_exchange(StubContext()).verdict is Verdict.INCONCLUSIVE


def test_a_plaintext_target_is_inconclusive_without_connecting(monkeypatch) -> None:
    calls = answer_with(monkeypatch, ServerAnswer("retry", 0x001D))
    result = tls_no_pq_key_exchange(StubContext("http://localhost:8080"))
    assert result.verdict is Verdict.INCONCLUSIVE
    assert calls == []
