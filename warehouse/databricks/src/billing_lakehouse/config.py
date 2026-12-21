"""Runtime configuration for local Delta Lake or Databricks Unity Catalog execution."""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LakehouseConfig:
    business_date: str
    landing_dir: Path
    lakehouse_dir: Path
    export_dir: Path
    catalog: str = ""
    bronze_schema: str = "bronze_billing"
    silver_schema: str = "silver_billing"
    gold_schema: str = "gold_billing"
    use_unity_catalog: bool = False

    @property
    def run_date(self) -> dt.date:
        return dt.datetime.strptime(self.business_date, "%Y%m%d").date()

    @property
    def month_start(self) -> dt.date:
        return self.run_date.replace(day=1)

    @property
    def month_end(self) -> dt.date:
        first = self.month_start
        days = calendar.monthrange(first.year, first.month)[1]
        return first + dt.timedelta(days=days)

    @property
    def prev_month_end(self) -> dt.date:
        return self.month_start - dt.timedelta(days=1)

    @property
    def prev_month_start(self) -> dt.date:
        return self.prev_month_end.replace(day=1)

    def table_path(self, layer: str, name: str) -> str:
        return str((self.lakehouse_dir / layer / name.lower()).resolve())

    def fq_table(self, layer: str, name: str) -> str:
        schema = {
            "bronze": self.bronze_schema,
            "silver": self.silver_schema,
            "gold": self.gold_schema,
        }[layer]
        if self.use_unity_catalog and self.catalog:
            return f"{self.catalog}.{schema}.{name.lower()}"
        return f"{schema}.{name.lower()}"

    def landing_file(self, table_name: str, area: str = "billing") -> str:
        return str((self.landing_dir / area / table_name.upper() / f"{self.business_date}.psv").resolve())
