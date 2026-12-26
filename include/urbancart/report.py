"""T7: build the operations report from the daily warehouse tables."""
from __future__ import annotations

import datetime as dt
from pathlib import Path


def build_report(conn, business_date: dt.date, expected: list[str], files: dict) -> dict:
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT store_id, rows_loaded, rows_rejected, duplicates
                FROM urbancart.load_audit WHERE business_date = %s ORDER BY store_id
            """, (business_date,))
            audit = cur.fetchall()
            cur.execute("""
                SELECT reason, COUNT(*) FROM urbancart.rejects
                WHERE business_date = %s GROUP BY reason ORDER BY reason
            """, (business_date,))
            reasons = dict(cur.fetchall())
            cur.execute("""
                SELECT COALESCE(SUM(net_amount), 0) FROM urbancart.daily_store_sales
                WHERE business_date = %s
            """, (business_date,))
            net = cur.fetchone()[0]
        loaded = [row[0] for row in audit]
        result = {
            "business_date": business_date.isoformat(),
            "expected_stores": sorted(expected),
            "loaded_stores": loaded,
            "missing_stores": sorted(set(expected) - set(loaded)),
            "ignored_files": sorted(Path(path).name for store, path in files.items() if store not in expected),
            "rows_loaded": sum(row[1] for row in audit),
            "rows_rejected": sum(row[2] for row in audit),
            "duplicates": sum(row[3] for row in audit),
            "rejects_by_reason": reasons,
            "net_amount": f"{net:.2f}",
        }
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
