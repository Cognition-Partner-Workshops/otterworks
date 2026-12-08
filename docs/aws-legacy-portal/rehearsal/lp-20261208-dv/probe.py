#!/usr/bin/env python3
"""Send N GETs per path to an API base and print status counts, error rate and p50/p95 latency (ms)."""
import sys, time, json, urllib.request, urllib.error, statistics
base, n = sys.argv[1].rstrip("/"), int(sys.argv[2])
paths = sys.argv[3:] or ["/health", "/api/announcements", "/api/preferences/synthetic-probe", "/api/feedback/average-rating"]
out = {}
for p in paths:
    lat, codes = [], {}
    for _ in range(n):
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(base + p, timeout=15) as r: c = r.status; r.read()
        except urllib.error.HTTPError as e: c = e.code
        except Exception: c = "ERR"
        lat.append((time.perf_counter() - t) * 1000); codes[str(c)] = codes.get(str(c), 0) + 1
    lat.sort(); errs = sum(v for k, v in codes.items() if not k.startswith("2"))
    out[p] = {"n": n, "codes": codes, "error_rate_pct": round(100 * errs / n, 1),
              "p50_ms": round(statistics.median(lat), 1), "p95_ms": round(lat[max(0, int(0.95 * n) - 1)], 1)}
print(json.dumps(out, indent=1))
