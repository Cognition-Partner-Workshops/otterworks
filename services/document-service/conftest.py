"""Loaded before tests/conftest.py imports the app, which needs a database URL."""

import os

# Never connected: the tests override get_db with an in-memory SQLite session.
os.environ.setdefault("DOC_SVC_DATABASE_URL", "postgresql+asyncpg://localhost/otterworks_test")
