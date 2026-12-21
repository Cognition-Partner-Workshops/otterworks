# Data stack operations

The batch host records exit codes in the job history. At 07:00 UTC the warehouse must contain that day's analytics partition. Check the warehouse partition separately from the report in the lake. Track quarantine bytes alongside the cleanup report when reconciling storage costs.

## Run history

```bash
python etl/ops_replay.py history > run-history.ndjson
```

## Local job runs

Run the jobs from the repo root with Python 3 and pandas installed. The replay runs the checked-in jobs against in-process AWS and PostgreSQL substitutes, so no cloud or database credentials are needed.

```bash
python etl/ops_replay.py run analytics_daily
python etl/ops_replay.py run storage_cleanup_daily
python -m unittest discover -s etl -p 'test_ops_replay.py'
```

Add `--healthy` to run either job with successful backend responses.
