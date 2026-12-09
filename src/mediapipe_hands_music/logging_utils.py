"""CSV experiment logging for integration and accuracy tests."""

from __future__ import annotations

import csv
from dataclasses import fields
from pathlib import Path

from .models import TestRecord


class CsvTestLogger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists() or self.path.stat().st_size == 0:
            with self.path.open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=[f.name for f in fields(TestRecord)])
                writer.writeheader()

    def append(self, record: TestRecord) -> None:
        with self.path.open("a", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=[f.name for f in fields(TestRecord)])
            writer.writerow(record.to_dict())
