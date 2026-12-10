import json
import runpy
from pathlib import Path


def test_fixture_preserves_correlation_across_signals_and_backends():
    script = Path(__file__).resolve().parents[2] / "scripts/seed-observability-baseline.py"
    fixture = runpy.run_path(str(script))["fixture"]
    otlp, loki = fixture(1_000_000_000, 2_000_000_000, 2, "document-service-fixture")

    records = otlp["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    spans = otlp["traces"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
    gauges = otlp["metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["gauge"][
        "dataPoints"
    ]
    assert len(records) == len(spans) == len(gauges) == 2
    streams = {stream["stream"]["signal"]: stream["values"] for stream in loki["streams"]}
    assert set(streams) == {"log", "trace", "metric"}
    assert all(len(values) == 2 for values in streams.values())

    for index, (record, span, gauge) in enumerate(zip(records, spans, gauges)):
        ids = {entry["key"]: entry["value"]["stringValue"] for entry in record["attributes"]}
        assert ids["dataset"] == "synthetic"
        assert ids["trace_id"] == record["traceId"] == span["traceId"]
        assert record["spanId"] == span["spanId"]
        assert record["attributes"] == span["attributes"] == gauge["attributes"]
        for entries in streams.values():
            timestamp, line = entries[index]
            event = json.loads(line)
            assert timestamp == record["timeUnixNano"] == gauge["timeUnixNano"]
            assert {key: event[key] for key in ids} == ids
