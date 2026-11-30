"""Reset or snapshot feedback.feedback in one local store, seeded from LP_SEED_FILE exactly like shared_db.py.

  store.py reset            truncate + seed both java-db and lambda-db
  store.py state <java|lambda>
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services/legacy-portal/parity"))
from shared_db import seed_select, seeded_sql  # noqa: E402

TABLE, KEY = "feedback.feedback", "id"
COMPOSE = ["docker", "compose", "-p", "lp_" + os.environ["RUN_TOKEN"].lower(),
           "-f", str(ROOT / "services/legacy-portal-lambda/local/docker-compose.yml"),
           "-f", str(Path(__file__).with_name("docker-compose.feedback.yml"))]


def psql(service, sql):
    out = subprocess.run(COMPOSE + ["exec", "-T", service, "psql", "-U", "legacyportal", "-d", "legacyportal",
                                    "-v", "ON_ERROR_STOP=1", "-qAt", "-c", sql],
                         check=True, capture_output=True, text=True)
    return out.stdout.strip()


def main():
    cols, select = seed_select(os.environ["LP_SEED_FILE"], TABLE)
    if sys.argv[1] == "reset":
        for service in ("java-db", "lambda-db"):
            psql(service, f"TRUNCATE {TABLE} RESTART IDENTITY; INSERT INTO {TABLE} ({cols}) {select}")
        subprocess.run(COMPOSE + ["restart", "fn-feedback"], check=True, capture_output=True)
        print("reset feedback: truncated and seeded java-db and lambda-db", file=sys.stderr)
    else:
        print(psql({"java": "java-db", "lambda": "lambda-db"}[sys.argv[2]], seeded_sql(TABLE, KEY, cols, select)))


if __name__ == "__main__":
    main()
