#!/usr/bin/env python3
"""Per-event parity between the tenant Loki and ClickHouse for the Alloy log dual-write.

`loki.source.kubernetes "pods"` in baseline-log-agent fans every container line out to
`loki.write.tenant` and to `otelcol.receiver.loki.clickhouse`, so once the dual-write is
deployed each Loki entry should exist exactly once in `default.otel_logs` with
`ResourceAttributes['log.source'] = 'alloy'`. Events are keyed by
(container, pod, timestamp_ns, line) and bucketed like Loki's `count_over_time`: the bucket
ending at T holds lo < ts <= T on both sides, so the dashboard count and this check agree.

Each bucket reports:
  loki_count          sum(count_over_time(...[interval])) at the bucket end (what Grafana shows)
  loki_stored_twice   loki_count minus distinct Loki events: identical entries Loki stored in two
                      chunks; count_over_time counts both, log queries return one
  matched             same key once on each side
  ch_duplicate        extra ClickHouse copies of a key, exact or shifted (ClickHouse appends,
                      it never deduplicates)
  loki_duplicate      extra distinct-query Loki copies (should not happen)
  ts_shifted_*        same container/pod/line in the other store at another timestamp within --slack,
                      paired one-to-one
  other_path:<src>    Loki-only by the Alloy key, present in ClickHouse from another writer
                      (log.source synthetic or sdk-bridge), e.g. the replay pushing to both
  before_dual_write   Loki-only, earlier than the first agent ReplicaSet running the dual-write
                      config (helm history + ReplicaSet creation); its start-up re-read only
                      restores lines kubelet still holds in container log files
  lost                Loki-only after the dual-write was deployed
  ch_only             ClickHouse-only

lost, ch_only and either duplicate class fail the bucket (exit 1).

Stdlib only; runs on the k3s node (scripts/log-event-parity.sh ships it there over SSM).
"""
import argparse
import base64
import collections
import datetime as dt
import gzip
import json
import subprocess
import sys
import urllib.parse
import urllib.request

NS = 10**9
LOKI_PAGE = 5000
DUAL_WRITE_MARKER = 'otelcol.receiver.loki "clickhouse"'
FAILING = ("lost", "ch_only", "ch_duplicate", "loki_duplicate")
CLASSES = ("matched", "ch_duplicate", "loki_duplicate", "ts_shifted_loki", "ts_shifted_ch",
           "before_dual_write", "lost", "ch_only")
CH_SQL = """
SELECT toUnixTimestamp64Nano(Timestamp) AS ts,
       ResourceAttributes['k8s.container.name'] AS container,
       ResourceAttributes['k8s.pod.name'] AS pod,
       ResourceAttributes['log.source'] AS source,
       Body AS line
FROM default.otel_logs
WHERE Timestamp > fromUnixTimestamp64Nano(toInt64({lo}))
  AND Timestamp <= fromUnixTimestamp64Nano(toInt64({hi}))
  AND ResourceAttributes['k8s.namespace.name'] = '{ns}'
FORMAT JSONEachRow
"""


def parse_time(value):
    return int(dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * NS)


def fmt(ns):
    return dt.datetime.fromtimestamp(ns / NS, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def bucket_end(ts, interval):
    return -(-ts // interval) * interval


def sh(cmd, stdin=None):
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True, shell=True, check=True).stdout


def loki_get(url, path, params):
    with urllib.request.urlopen(f"{url}{path}?{urllib.parse.urlencode(params)}", timeout=60) as r:
        return json.load(r)["data"]


def loki_events(url, namespace, lo, hi):
    """Distinct Loki entries with lo < ts <= hi, paginated forward."""
    seen, events, start = set(), [], lo + 1
    while True:
        result = loki_get(url, "/loki/api/v1/query_range", {
            "query": '{k8s_namespace_name="%s"}' % namespace, "start": start, "end": hi + 1,
            "limit": LOKI_PAGE, "direction": "forward"})["result"]
        page = [(int(ts), s["stream"], line) for s in result for ts, line in s["values"]]
        new = 0
        for ts, labels, line in page:
            key = (labels.get("k8s_container_name", ""), labels.get("k8s_pod_name", ""), ts, line)
            if key not in seen:
                seen.add(key)
                events.append(key)
                new += 1
        if len(page) < LOKI_PAGE or not new:
            return events
        start = max(ts for ts, _, _ in page)


def loki_counts(url, namespace, ends, interval):
    query = 'sum(count_over_time({k8s_namespace_name="%s"}[%ds]))' % (namespace, interval // NS)
    out = {}
    for end in ends:
        result = loki_get(url, "/loki/api/v1/query", {"query": query, "time": end // NS})["result"]
        out[end] = int(float(result[0]["value"][1])) if result else 0
    return out


def clickhouse_events(cmd, namespace, lo, hi):
    out = sh(cmd, CH_SQL.format(lo=lo, hi=hi, ns=namespace.replace("'", "")))
    rows = (json.loads(r) for r in out.splitlines() if r)
    return [((r["container"], r["pod"], int(r["ts"]), r["line"]), r["source"] or "(none)") for r in rows]


def decode_helm_release(data):
    """Helm 3 release secret `.data.release`: base64 (Secret) of base64 of gzipped JSON."""
    return json.loads(gzip.decompress(base64.b64decode(base64.b64decode(data))))


def dual_write_since(releases):
    """Deploy time of the oldest revision in the newest unbroken run that dual-writes."""
    since = None
    for rel in sorted(releases, key=lambda r: r["version"]):
        if DUAL_WRITE_MARKER in rel["manifest"]:
            since = since or parse_time(rel["info"]["last_deployed"][:26].rstrip("Z") + "Z")
        else:
            since = None
    return since


def agent_started(replicasets, deployed):
    """Upper bound on the creation of the first agent ReplicaSet created after `deployed`.

    The agent Deployment is Recreate with an emptyDir position store: the old pod keeps the
    old config until it exits, and the new ReplicaSet's pods re-read whatever kubelet still
    holds. The ReplicaSet's creationTimestamp is immutable (container or pod restarts inside it
    do not move it) and truncated to the second, so the cutoff is the end of that second.
    """
    created = sorted(parse_time(r["metadata"]["creationTimestamp"]) for r in replicasets
                     if parse_time(r["metadata"]["creationTimestamp"]) >= deployed - NS)
    return created[0] + NS if created else deployed


def kube_items(kubectl, namespace, kind, selector):
    return json.loads(sh(f"{kubectl} -n {namespace} get {kind} -l {selector} -o json"))["items"]


def helm_releases(kubectl, namespace, release):
    names = sh(f"{kubectl} -n {namespace} get secret -l owner=helm,name={release} -o name").split()
    return [decode_helm_release(sh(f"{kubectl} -n {namespace} get {n} -o jsonpath={{.data.release}}"))
            for n in names]


def compare(loki, ch, lo, hi, interval, slack, since=None):
    """Classify events in (lo, hi]; inputs may extend `slack` either side for ts_shifted pairing."""
    lk = collections.Counter(loki)
    ck = collections.Counter(k for k, src in ch if src == "alloy")
    other_path = {k: src for k, src in ch if src != "alloy"}
    buckets = collections.OrderedDict((e, collections.Counter())
                                      for e in range(bucket_end(lo + 1, interval), hi + 1, interval))
    events = collections.defaultdict(list)

    def add(key, cls, n=1):
        if lo < key[2] <= hi:
            buckets[bucket_end(key[2], interval)][cls] += n
            events[cls].append({"container": key[0], "pod": key[1], "ts": fmt(key[2]), "n": n, "line": key[3]})

    loki_left, ch_left = collections.defaultdict(list), collections.defaultdict(list)
    for key in set(lk) | set(ck):
        if lo < key[2] <= hi:
            buckets[bucket_end(key[2], interval)]["loki"] += lk[key]
            buckets[bucket_end(key[2], interval)]["clickhouse"] += ck[key]
        if min(lk[key], ck[key]):
            add(key, "matched", min(lk[key], ck[key]))
        if lk[key] and ck[key] and lk[key] != ck[key]:
            add(key, "ch_duplicate" if ck[key] > lk[key] else "loki_duplicate", abs(ck[key] - lk[key]))
        elif lk[key] and not ck[key]:
            loki_left[(key[0], key[1], key[3])].append(key[2])
        elif ck[key] and not lk[key]:
            ch_left[(key[0], key[1], key[3])].append(key[2])
            if ck[key] > 1:
                add(key, "ch_duplicate", ck[key] - 1)

    for line_key in set(loki_left) | set(ch_left):
        ls, cs = sorted(loki_left.get(line_key, [])), sorted(ch_left.get(line_key, []))
        loki_only, ch_only, j = [], [], 0
        # Greedy over sorted timestamps: a maximum one-to-one pairing for a symmetric window.
        for t in ls:
            while j < len(cs) and cs[j] < t - slack:
                ch_only.append(cs[j])
                j += 1
            if j < len(cs) and cs[j] <= t + slack:
                add(line_key[:2] + (t, line_key[2]), "ts_shifted_loki")
                add(line_key[:2] + (cs[j], line_key[2]), "ts_shifted_ch")
                j += 1
            else:
                loki_only.append(t)
        ch_only += cs[j:]
        for t in loki_only:
            key = line_key[:2] + (t, line_key[2])
            if key in other_path:
                cls = "other_path:" + other_path[key]
            elif since is not None and t < since:
                cls = "before_dual_write"
            else:
                cls = "lost"
            add(key, cls)
        for t in ch_only:
            add(line_key[:2] + (t, line_key[2]), "ch_only")
    return buckets, events


def report(buckets, events, counts, since=None, dump=(), out=None):
    extra = sorted({c for b in buckets.values() for c in b} - set(CLASSES) - {"loki", "clickhouse"})
    cols = list(CLASSES) + extra
    w = lambda s="": print(s, file=out or sys.stdout)
    w(f"dual-write cutoff: {fmt(since) if since else 'unknown'}")
    w("| bucket (end-10m, end] UTC | loki_count | loki_stored_twice | loki_events | clickhouse_events | "
      + " | ".join(cols) + " | verdict |")
    w("|---" * (len(cols) + 6) + "|")
    failing = False
    for end, b in buckets.items():
        bad = any(b[c] for c in FAILING)
        failing |= bad
        count = counts.get(end)
        twice = "" if count is None else count - b["loki"]
        w(f"| {fmt(end)[:16]} | {'' if count is None else count} | {twice} | {b['loki']} | {b['clickhouse']} | "
          + " | ".join(str(b[c]) for c in cols) + f" | {'FAIL' if bad else 'ok'} |")
    for cls in sorted(events):
        if cls == "matched":
            continue
        rows = events[cls]
        top = collections.Counter((r["container"] or "(no container)", r["line"][:110]) for r in rows)
        w(f"\n{cls}: {sum(r['n'] for r in rows)} events, top lines:")
        for (container, line), n in top.most_common(5):
            w(f"  {n:4d}  {container}  {line}")
        if cls in dump or "all" in dump:
            for r in sorted(rows, key=lambda r: r["ts"]):
                w("  " + json.dumps(r))
    return failing


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--start", required=True, help="exclusive bound, UTC ISO-8601, aligned to --interval")
    p.add_argument("--end", required=True, help="inclusive bound, UTC ISO-8601, aligned to --interval")
    p.add_argument("--interval", type=int, default=600, help="bucket seconds (default 600)")
    p.add_argument("--slack", type=int, default=300, help="seconds searched for timestamp-shifted copies")
    p.add_argument("--namespace", default="otterworks-clickhouse")
    p.add_argument("--loki-url", default="http://loki.otterworks-clickhouse.svc.cluster.local:3100")
    p.add_argument("--kubectl", default="k3s kubectl")
    p.add_argument("--clickhouse-cmd", help="reads SQL on stdin (default: clickhouse-client --readonly=1 "
                   "in the clickstack pod)")
    p.add_argument("--helm-release", default="observability-baseline",
                   help="release whose history dates the dual-write deploy")
    p.add_argument("--agent-label", default="baseline-log-agent", help="`app` label of the Alloy agent")
    p.add_argument("--dual-write-since", help="override the derived dual-write start (UTC ISO-8601)")
    p.add_argument("--dump", action="append", default=[], help="print every event of a class ('all')")
    a = p.parse_args(argv)
    interval, slack = a.interval * NS, a.slack * NS
    lo, hi = parse_time(a.start), parse_time(a.end)
    if lo % interval or hi % interval or hi <= lo:
        p.error("--start/--end must be aligned to --interval and start < end")
    k = f"{a.kubectl} -n {a.namespace}"
    ch_cmd = a.clickhouse_cmd or (f"{k} exec -i $({k} get pod -l app=clickstack -o name | head -1)"
                                  " -- clickhouse-client --readonly=1")
    since = parse_time(a.dual_write_since) if a.dual_write_since else None
    if since is None:
        deployed = dual_write_since(helm_releases(a.kubectl, a.namespace, a.helm_release))
        if deployed is not None:
            selector = f"app={a.agent_label}"
            since = agent_started(kube_items(a.kubectl, a.namespace, "replicaset", selector), deployed)
    loki = loki_events(a.loki_url, a.namespace, lo - slack, hi + slack)
    ch = clickhouse_events(ch_cmd, a.namespace, lo - slack, hi + slack)
    buckets, events = compare(loki, ch, lo, hi, interval, slack, since)
    counts = loki_counts(a.loki_url, a.namespace, list(buckets), interval)
    return 1 if report(buckets, events, counts, since, a.dump) else 0


if __name__ == "__main__":
    sys.exit(main())
