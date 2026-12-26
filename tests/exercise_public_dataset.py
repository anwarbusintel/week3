"""Exercise the pipeline over the complete public dataset without Airflow."""
import datetime as dt
from pathlib import Path
import os
from collections import Counter
from decimal import Decimal
from contextlib import closing
import json
import psycopg2

from urbancart import files, transform, warehouse, report

landing = Path("data/landing")
catalog = transform.load_catalog(landing)
dsn = os.getenv("URBANCART_TEST_DSN")
all_reports = {}


def read_day(day, extra=None):
    expected = files.expected_stores(landing, day)
    found = files.list_sales_files(landing, day)
    if extra:
        found.update(extra)
    batches = {s: transform.read_sales_file(p, day, catalog) for s,p in found.items() if s in expected}
    assert all(b.rows_read == len(b.rows) + len(b.rejects) + b.duplicates for b in batches.values())
    return expected, found, batches


def run_day(day, conn=None, extra=None):
    expected, found, batches = read_day(day, extra)
    loaded = sum(len(b.rows) for b in batches.values())
    rejected = sum(len(b.rejects) for b in batches.values())
    dup = sum(b.duplicates for b in batches.values())
    net = sum((r["amount"] for b in batches.values() for r in b.rows), Decimal(0))
    problems = ["HIGH_REJECTS:"+s for s,b in sorted(batches.items()) if b.rows_read and len(b.rejects)/b.rows_read > 0.05]
    if not batches:
        problems = ["NO_DATA"]
    if conn:
        warehouse.load_sales(conn, day, batches)
        assert warehouse.check_quality(conn, day, 0.05) == problems
        if not problems:
            warehouse.build_daily_summary(conn, day)
            result = report.build_report(conn, day, expected, found)
            assert result["rows_loaded"] == loaded
            assert result["rows_rejected"] == rejected
            assert result["duplicates"] == dup
            assert result["net_amount"] == f"{net:.2f}"
            assert result["missing_stores"] == sorted(set(expected)-set(batches))
            assert result["rejects_by_reason"] == dict(Counter(reason for b in batches.values() for _, reason in b.rejects))
            all_reports[str(day)] = result
        else:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM urbancart.daily_store_sales WHERE business_date=%s", (day,))
                assert cur.fetchone()[0] == 0
            conn.commit()
    return dict(day=str(day), stores=len(batches), missing=sorted(set(expected)-set(batches)),
                loaded=loaded, rejected=rejected, duplicates=dup, net=str(net), problems=problems)


def exercise(conn=None):
    for folder in sorted((landing/"sales").iterdir()):
        if folder.is_dir():
            print(json.dumps(run_day(dt.date.fromisoformat(folder.name), conn)))
    late = next(Path("data/landing_late").rglob("*.csv"))
    late_day = dt.date.fromisoformat(late.parent.name)
    store = late.stem.upper()
    before = run_day(late_day, conn)
    after = run_day(late_day, conn, {store: late})
    repeated = run_day(late_day, conn, {store: late})
    assert before["stores"]+1 == after["stores"]
    assert after == repeated
    print("LATE FILE",json.dumps({"before":before,"after":after,"rerun_matches":after==repeated}))
    if conn:
        old = dt.date(2026,12,5)
        previous = all_reports[str(old)]
        run_day(old, conn)
        assert all_reports[str(old)] == previous
        print("WAREHOUSE REPORT AND HISTORICAL RERUN VERIFIED")


if dsn:
    with closing(psycopg2.connect(dsn)) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
        conn.commit()
        warehouse.create_tables(conn)
        exercise(conn)
else:
    exercise()
