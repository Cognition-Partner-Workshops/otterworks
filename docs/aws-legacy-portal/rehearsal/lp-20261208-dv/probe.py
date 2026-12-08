#!/usr/bin/env python3
"""Send N GETs per path to an https API base and print status counts, error rate and p50/p95 latency (ms)."""
import http.client, json, ssl, statistics, sys, time
from urllib.parse import urlsplit

base, n = urlsplit(sys.argv[1]), int(sys.argv[2])
if base.scheme != "https" or not base.hostname:
    sys.exit("base must be an https:// URL")
prefix = base.path.rstrip("/")
tls = ssl.create_default_context()  # verifies certificates and hostname
paths = sys.argv[3:] or ["/health", "/api/announcements", "/api/preferences/synthetic-probe", "/api/feedback/average-rating"]
out = {}
for p in paths:
    lat, codes = [], {}
    for _ in range(n):
        t = time.perf_counter()
        try:
            # nosemgrep: python.lang.security.audit.httpsconnection-detected.httpsconnection-detected
            conn = http.client.HTTPSConnection(base.hostname, base.port or 443, timeout=15, context=tls)
            conn.request("GET", prefix + p)
            r = conn.getresponse(); r.read(); c = r.status; conn.close()
        except Exception:
            c = "ERR"
        lat.append((time.perf_counter() - t) * 1000); codes[str(c)] = codes.get(str(c), 0) + 1
    lat.sort(); errs = sum(v for k, v in codes.items() if not k.startswith("2"))
    out[p] = {"n": n, "codes": codes, "error_rate_pct": round(100 * errs / n, 1),
              "p50_ms": round(statistics.median(lat), 1), "p95_ms": round(lat[max(0, int(0.95 * n) - 1)], 1)}
print(json.dumps(out, indent=1))
