"""Connection settings for the dbt finance warehouse, shared by the loader, exporter and parity runner."""
import os

import psycopg
from psycopg import sql

DATABASE = os.environ.get('DBT_PG_DB', 'finance_dbt')
TARGET_SCHEMA = 'sfx'  # profiles.yml schema; models land in sfx_<area>


def conninfo(dbname=None):
    return psycopg.conninfo.make_conninfo(
        host=os.environ.get('DBT_PG_HOST', 'localhost'),
        port=os.environ.get('DBT_PG_PORT', '5432'),
        user=os.environ.get('DBT_PG_USER', 'postgres'),
        password=os.environ.get('DBT_PG_PASSWORD', ''),
        dbname=dbname or DATABASE,
    )


def connect(dbname=None):
    return psycopg.connect(conninfo(dbname), autocommit=True)


def ensure_database(dbname=DATABASE, recreate=False):
    with connect('postgres') as conn:
        if recreate:
            conn.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(dbname)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
        if not conn.execute('SELECT 1 FROM pg_database WHERE datname=%s', (dbname,)).fetchone():
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg sql.Composed with sql.Identifier, not SQLAlchemy
