import base64
import gzip
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("lep", ROOT / "observability/migration/log_event_parity.py")
lep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lep)

NS = lep.NS
T0 = lep.parse_time("2026-12-10T21:50:00Z")
INTERVAL, SLACK = 600 * NS, 300 * NS


def key(sec, line="GET /health", container="api-gateway", pod="api-gateway-1"):
    return (container, pod, T0 + int(sec * NS), line)


def run(loki, ch, since=None, hi=T0 + 2 * INTERVAL):
    buckets, events = lep.compare(loki, ch, T0, hi, INTERVAL, SLACK, since)
    return list(buckets.values()), events


def test_buckets_follow_count_over_time_alignment():
    loki = [key(0), key(600), key(600.000001)]
    b, _ = run(loki, [(k, "alloy") for k in loki])
    assert [x["loki"] for x in b] == [1, 1]
    assert [x["matched"] for x in b] == [1, 1]


def test_classifies_each_difference():
    loki = [key(1), key(2), key(4, "error"), key(3, "pre"), key(5, "synthetic", "", "")]
    ch = [(key(1), "alloy"), (key(1), "alloy"), (key(2.5), "alloy"), (key(7, "only"), "alloy"),
          (key(5, "synthetic", "", ""), "synthetic")]
    b, _ = run(loki, ch, since=T0 + int(3.5 * NS))
    first = b[0]
    assert first["matched"] == 1
    assert first["ch_duplicate"] == 1
    assert first["ts_shifted_loki"] == first["ts_shifted_ch"] == 1
    assert first["lost"] == 1
    assert first["before_dual_write"] == 1
    assert first["ch_only"] == 1
    assert first["other_path:synthetic"] == 1


def test_repeated_lines_pair_one_to_one():
    loki = [key(10, "fsnotify"), key(70, "fsnotify")]
    _, events = run(loki, [(key(70, "fsnotify"), "alloy")])
    assert [e["ts"] for e in events["lost"]] == [lep.fmt(T0 + 10 * NS)]
    assert "ts_shifted_loki" not in events


def test_report_fails_only_on_unexplained_classes(capsys):
    loki = [key(1), key(2, "pre")]
    buckets, events = lep.compare(loki, [(key(1), "alloy")], T0, T0 + INTERVAL, INTERVAL, SLACK, T0 + 3 * NS)
    assert not lep.report(buckets, events, {T0 + INTERVAL: 3}, T0 + 3 * NS)
    assert "| 2026-12-10T22:00 | 3 | 1 | 2 | 1 |" in capsys.readouterr().out
    buckets, events = lep.compare(loki, [(key(1), "alloy")], T0, T0 + INTERVAL, INTERVAL, SLACK, None)
    assert lep.report(buckets, events, {})


def release(version, deployed, dual_write):
    manifest = 'otelcol.receiver.loki "clickhouse" {' if dual_write else "loki.write"
    payload = gzip.compress(json.dumps({"version": version, "manifest": manifest,
                                        "info": {"last_deployed": deployed}}).encode())
    return base64.b64encode(base64.b64encode(payload)).decode()


def test_dual_write_start_from_helm_history_and_agent_rollout():
    rels = [lep.decode_helm_release(release(v, f"2026-12-10T2{v}:00:00.123456789Z", v >= 2)) for v in (1, 2, 3)]
    assert lep.dual_write_since(rels) == lep.parse_time("2026-12-10T22:00:00.123456Z")
    assert lep.dual_write_since(rels[:1]) is None
    rels.append(lep.decode_helm_release(release(4, "2026-12-10T23:00:00Z", False)))
    assert lep.dual_write_since(rels) is None

    deployed = lep.parse_time("2026-12-10T21:54:10Z")
    rs = [{"metadata": {"creationTimestamp": "2026-12-10T20:33:45Z"}},
          {"metadata": {"creationTimestamp": "2026-12-10T21:54:58Z"}},
          {"metadata": {"creationTimestamp": "2026-12-10T22:30:00Z"}}]
    assert lep.agent_started(rs, deployed) == lep.parse_time("2026-12-10T21:54:59Z")
    assert lep.agent_started(rs[:1], deployed) == deployed


def test_shifted_clickhouse_copies_count_as_duplicates():
    b, _ = run([key(80)], [(key(81), "alloy"), (key(81), "alloy")])
    assert b[0]["ts_shifted_loki"] == b[0]["ts_shifted_ch"] == 1
    assert b[0]["ch_duplicate"] == 1


def test_repeated_shifted_lines_use_a_maximum_pairing():
    loki = [key(300, "tick"), key(500, "tick")]
    b, _ = run(loki, [(key(1, "tick"), "alloy"), (key(301, "tick"), "alloy")])
    assert b[0]["ts_shifted_loki"] == 2
    assert b[0]["lost"] == b[0]["ch_only"] == 0
