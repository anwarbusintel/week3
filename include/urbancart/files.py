"""T1-T2: locate complete sales files and check expected-store coverage."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

_FILE = re.compile(r"(S[0-9]+)(?:_v([0-9]+))?\.csv", re.IGNORECASE)


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    folder = Path(landing_dir) / "sales" / business_date.isoformat()
    if not folder.is_dir():
        return {}
    selected = {}
    for path in sorted(folder.iterdir()):
        match = _FILE.fullmatch(path.name)
        if not match or not path.is_file() or path.stat().st_size == 0:
            continue
        store, version = match.groups()
        store = store.upper()
        version = int(version or 1)
        if store not in selected or version > selected[store][0]:
            selected[store] = (version, path)
    return {store: selected[store][1] for store in sorted(selected)}


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    with (Path(landing_dir) / "stores.csv").open(encoding="utf-8-sig", newline="") as f:
        return sorted({
            row["store_id"].strip().upper()
            for row in csv.DictReader(f)
            if dt.date.fromisoformat(row["opened_on"]) <= business_date
            and (not row["closed_on"] or business_date < dt.date.fromisoformat(row["closed_on"]))
        })


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    expected = set(expected_stores(landing_dir, business_date))
    return not expected or len(expected.intersection(list_sales_files(landing_dir, business_date))) / len(expected) >= min_share
