"""Rank DBQL query shapes by measured warehouse time per day.

Frequency comes from the DBQL fixture (last 30 days); cost per execution comes
from statements actually executed against the local warehouse (live DBQL rows
written by the BTEQ runner). Read-only report shapes are replayed on demand.
"""
import argparse
import collections
import csv
import datetime as dt
import io
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bteq import Runner  # noqa: E402

LIVE = 900000000000000000


def shape(text):
    text = re.sub(r'\s+', ' ', text).strip().rstrip(';').strip()
    text = re.sub(r"DATE '\d{4}-\d\d-\d\d'", 'DATE ?', text)
    text = re.sub(r"'\d{8}'", "'?'", text)
    text = re.sub(r'\b\d{7,8}\b', '?', text)
    return text


def frequencies(path, days):
    rows = list(csv.DictReader(open(path, newline='')))
    end = max(dt.datetime.fromisoformat(r['StartTime']) for r in rows)
    start = end - dt.timedelta(days=days)
    freq, users, samples = collections.Counter(), {}, {}
    for r in rows:
        if dt.datetime.fromisoformat(r['StartTime']) > start and r['ErrorCode'] == '0':
            key = shape(r['QueryText'])
            freq[key] += 1
            users[key] = r['UserName']
            samples[key] = r['QueryText']
    return {k: v / days for k, v in freq.items()}, users, samples


def replay(runner, samples, users, repeat):
    for key, text in samples.items():
        if re.match(r'(SELECT|SEL|EXEC)\b', text.strip(), re.I) and not users[key].startswith('svc_etl'):
            for _ in range(repeat):
                runner.output = io.StringIO()
                runner.run(text)


def measured(runner, since):
    timings = collections.defaultdict(list)
    for text, seconds, error in runner.conn.execute(
            'SELECT querytext, EXTRACT(EPOCH FROM collecttimestamp-starttime), errorcode FROM dbc.dbc_qrylog '
            'WHERE queryid >= %s', (since,)):
        if not error:
            timings[shape(text)].append(float(seconds))
    return timings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixture', type=Path, default=Path(__file__).with_name('qrylog.csv'))
    parser.add_argument('--days', type=int, default=30)
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--since', type=int, default=LIVE)
    parser.add_argument('--top', type=int, default=15)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    freq, users, samples = frequencies(args.fixture, args.days)
    with Runner() as runner:
        replay(runner, samples, users, args.repeat)
        timings = measured(runner, args.since)
    ranked = []
    for key, per_day in freq.items():
        if key in timings:
            median = statistics.median(timings[key])
            ranked.append({'user': users[key], 'runs_per_day': round(per_day, 2), 'median_s': round(median, 4),
                           'seconds_per_day': round(median * per_day, 3), 'query': key})
    ranked.sort(key=lambda r: -r['seconds_per_day'])
    total = sum(r['seconds_per_day'] for r in ranked)
    unmatched = sorted(k for k in freq if k not in timings)
    print(f'measured shapes {len(ranked)}/{len(freq)}; warehouse seconds/day {total:.2f}')
    for r in ranked[:args.top]:
        print(f"{r['seconds_per_day']:9.3f}s/day {100*r['seconds_per_day']/total:5.1f}% "
              f"{r['runs_per_day']:6.2f}/day x {r['median_s']:.4f}s {r['user']:<22} {r['query'][:110]}")
    if args.json:
        args.json.write_text(json.dumps({'total_seconds_per_day': total, 'ranked': ranked, 'unmatched': unmatched}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
