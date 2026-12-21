"""Parity comparison utilities for proving equivalence against legacy Informatica and Spark oracles."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Sequence

from pyspark.sql import DataFrame


def normalize_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, str):
        return val.rstrip()
    if isinstance(val, Decimal):
        return val.normalize() if val != 0 else Decimal("0")
    if isinstance(val, dt.datetime):
        return val.replace(tzinfo=None, microsecond=0)
    if isinstance(val, dt.date):
        return val
    return val


def _values_equal(a: Any, b: Any, float_tol: float = 1e-6) -> bool:
    na, nb = normalize_value(a), normalize_value(b)
    if na is None and nb is None:
        return True
    if na is None or nb is None:
        return False
    if isinstance(na, (float, Decimal)) and isinstance(nb, (float, Decimal)):
        return abs(float(na) - float(nb)) <= float_tol
    return na == nb


def _sort_key(row: dict[str, Any], cols: Sequence[str]) -> tuple:
    parts = []
    for c in cols:
        v = normalize_value(row.get(c))
        parts.append((v is None, "" if v is None else str(v)))
    return tuple(parts)


@dataclass
class ParityResult:
    passed: bool
    oracle_count: int
    target_count: int
    mismatches: list[str] = field(default_factory=list)


def df_to_dicts(df: DataFrame) -> list[dict[str, Any]]:
    return [{k.upper(): v for k, v in row.asDict(recursive=True).items()} for row in df.collect()]


def read_pg_table(conn, schema: str, table: str) -> list[dict[str, Any]]:
    cur = conn.execute(f"SELECT * FROM {schema}.{table}")
    cols = [d.name.upper() for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def compare_rows(
    oracle_rows: list[dict[str, Any]],
    target_rows: list[dict[str, Any]],
    key_cols: Sequence[str] | None = None,
    float_tol: float = 1e-6,
    ignore_cols: set[str] | None = None,
    max_mismatches: int = 10,
) -> ParityResult:
    ignore = {c.upper() for c in (ignore_cols or set())}
    norm_oracle = [{k.upper(): v for k, v in r.items() if k.upper() not in ignore} for r in oracle_rows]
    norm_target = [{k.upper(): v for k, v in r.items() if k.upper() not in ignore} for r in target_rows]

    mismatches: list[str] = []
    if len(norm_oracle) != len(norm_target):
        mismatches.append(f"Row count mismatch: oracle={len(norm_oracle)} vs target={len(norm_target)}")

    if norm_oracle and norm_target:
        o_cols = set(norm_oracle[0].keys())
        t_cols = set(norm_target[0].keys())
        if o_cols != t_cols:
            mismatches.append(
                f"Column mismatch: missing_in_target={sorted(o_cols - t_cols)}, extra_in_target={sorted(t_cols - o_cols)}"
            )
            return ParityResult(False, len(norm_oracle), len(norm_target), mismatches)

    if mismatches:
        return ParityResult(False, len(norm_oracle), len(norm_target), mismatches)

    if not norm_oracle:
        return ParityResult(True, 0, 0, [])

    all_cols = sorted(norm_oracle[0].keys())
    sort_cols = [c.upper() for c in key_cols] if key_cols else all_cols
    sorted_oracle = sorted(norm_oracle, key=lambda r: _sort_key(r, sort_cols))
    sorted_target = sorted(norm_target, key=lambda r: _sort_key(r, sort_cols))

    for idx, (o_row, t_row) in enumerate(zip(sorted_oracle, sorted_target)):
        for c in all_cols:
            if not _values_equal(o_row.get(c), t_row.get(c), float_tol=float_tol):
                mismatches.append(
                    f"Row {idx} col {c}: oracle={o_row.get(c)!r} vs target={t_row.get(c)!r}"
                )
                if len(mismatches) >= max_mismatches:
                    return ParityResult(False, len(norm_oracle), len(norm_target), mismatches)

    return ParityResult(len(mismatches) == 0, len(norm_oracle), len(norm_target), mismatches)


def assert_parity(
    oracle_rows: list[dict[str, Any]],
    target_rows: list[dict[str, Any]],
    key_cols: Sequence[str] | None = None,
    float_tol: float = 1e-6,
    ignore_cols: set[str] | None = None,
) -> ParityResult:
    res = compare_rows(oracle_rows, target_rows, key_cols=key_cols, float_tol=float_tol, ignore_cols=ignore_cols)
    if not res.passed:
        detail = "\n  ".join(res.mismatches)
        raise AssertionError(f"Parity check failed:\n  {detail}")
    return res
