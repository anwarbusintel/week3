"""Extra coverage for hidden-data-style cases, warehouse replacement and rollback."""
import datetime as dt
from decimal import Decimal
from pathlib import Path
import os

import pytest

from urbancart import files, parsing, report, transform, warehouse

DAY = dt.date(2026, 12, 5)
DSN = os.environ.get("URBANCART_TEST_DSN")


@pytest.mark.parametrize("value", [" 1", "1 ", "1,000.2", "+1", "1e2", ".5", "1.", "-", "NaN", "1_000"])
def test_invalid_decimal(value):
    with pytest.raises(ValueError):
        parsing.parse_decimal(value)


@pytest.mark.parametrize("value", ["100%", "1", "-0.01", "120%", " 15%", "garbage"])
def test_invalid_discount(value):
    with pytest.raises(ValueError):
        parsing.parse_discount(value)


def test_timezone_boundary():
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-05T22:59:59Z")) == DAY
    assert parsing.business_date_of(parsing.parse_sold_at("2026-12-05T23:00:00Z")) == DAY + dt.timedelta(days=1)
    assert parsing.parse_sold_at("2026-12-05T10:00:00-02:00").hour == 17


def test_file_discovery(tmp_path):
    folder = tmp_path / "sales" / DAY.isoformat()
    folder.mkdir(parents=True)
    for name, data in [("s01.csv", "header"), ("S01_v2.CSV", "header"),
                       ("S01_v10.csv", ""), ("S01_v3.csv.part", "header"),
                       ("S02.csv", "header"), ("README.txt", "text"), ("S03.csv", "")]:
        (folder / name).write_text(data)
    (tmp_path / "stores.csv").write_text(
        "store_id,opened_on,closed_on\nS01,2026-12-05,\nS02,2026-01-01,2026-12-05\nS03,2026-12-06,\n"
    )
    assert {key: path.name for key, path in files.list_sales_files(tmp_path, DAY).items()} == {
        "S01": "S01_v2.CSV", "S02": "S02.csv"
    }
    assert files.expected_stores(tmp_path, DAY) == ["S01"]
    assert files.sales_ready(tmp_path, DAY, 1.0)
    assert files.list_sales_files(tmp_path, DAY + dt.timedelta(days=10)) == {}


def test_validation_order_and_refunds(tmp_path):
    path = tmp_path / "S01.csv"
    path.write_text(
        "payment;receipt_id;line_no;sku;sold_at;qty;unit_price;discount\n"
        "cash;A;1;bad;bad;0;0;2\n"
        "cash;A;1;bad;2026-12-04 12:00:00;0;0;2\n"
        "cash;A;1;bad;2026-12-05 12:00:00;0;0;2\n"
        "cash;A;1;SKU-1;2026-12-05 12:00:00;0;0;2\n"
        "cash;A;1;SKU-1;2026-12-05 12:00:00;1;0;2\n"
        "cash;A;1;SKU-1;2026-12-05 12:00:00;1;2;2\n"
        "cash;A;1; sku - 1 ;2026-12-05 12:00:00;1;2,01;50%\n"
        "cash;A;1;SKU-1;2026-12-05 12:00:00;1;2,01;50%\n"
        "card;AR;1;SKU-1;2026-12-06 01:00:00;-1;2,01;50%\n",
        encoding="utf-8",
    )
    b = transform.read_sales_file(path, DAY, {"SKU-1": "pcs"})
    assert b.rejects == list(enumerate(
        ["BAD_TIMESTAMP", "WRONG_DATE", "UNKNOWN_SKU", "BAD_QTY", "BAD_PRICE", "BAD_DISCOUNT"], 2
    ))
    assert b.duplicates == 1 and b.rows_read == 9
    assert [row["amount"] for row in b.rows] == [Decimal("1.01"), Decimal("-1.01")]
    assert [row["payment"] for row in b.rows] == ["CASH", "CARD"]


@pytest.mark.skipif(not DSN, reason="requires dedicated test database")
def test_warehouse_replace_quality_and_report():
    import psycopg2
    from contextlib import closing
    from psycopg2 import IntegrityError

    def line(receipt, qty, amount):
        return {"receipt_id": receipt, "line_no": 1,
                "sold_at": parsing.parse_sold_at("2026-12-05 12:00:00"),
                "sku": "SKU-1", "qty": Decimal(qty), "unit_price": Decimal("5"),
                "discount": Decimal("0"), "amount": Decimal(amount), "payment": "CASH"}

    with closing(psycopg2.connect(DSN)) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS urbancart CASCADE")
        conn.commit()
        warehouse.create_tables(conn)
        b = transform.Batch("S01.csv", [line("A", "2", "10"), line("AR", "-1", "-5")], [], 2, 0)
        empty = transform.Batch("S02.csv")
        warehouse.load_sales(conn, DAY, {"S01": b})
        warehouse.build_daily_summary(conn, DAY)
        first = report.build_report(conn, DAY, ["S01", "S02"], {"S01": Path("S01.csv"), "S99": Path("S99.csv")})
        assert first["missing_stores"] == ["S02"]
        assert first["ignored_files"] == ["S99.csv"]
        assert first["net_amount"] == "5.00"
        warehouse.load_sales(conn, DAY, {"S01": b, "S02": empty})
        warehouse.build_daily_summary(conn, DAY)
        assert warehouse.check_quality(conn, DAY, 0.05) == []
        with conn.cursor() as cur:
            cur.execute("SELECT store_id, receipts, items, gross_amount, refunds_amount, net_amount FROM urbancart.daily_store_sales ORDER BY store_id")
            assert cur.fetchall() == [("S01", 1, 2, 10, 5, 5), ("S02", 0, 0, 0, 0, 0)]
        conn.commit()
        # An insert error after deleting this day must undo the entire transaction.
        broken = transform.Batch("S01.csv", [b.rows[0], b.rows[0]], [], 2, 0)
        with pytest.raises(IntegrityError):
            warehouse.load_sales(conn, DAY, {"S01": broken})
        assert report.build_report(conn, DAY, ["S01", "S02"], {})["rows_loaded"] == 2
        bad = transform.Batch("S01.csv", [], [(2, "BAD_PRICE")], 1, 0)
        warehouse.load_sales(conn, DAY, {"S01": bad})
        assert warehouse.check_quality(conn, DAY, 0.05) == ["HIGH_REJECTS:S01"]
        assert warehouse.check_quality(conn, DAY, 1.0) == []
        warehouse.load_sales(conn, DAY + dt.timedelta(days=1), {})
        assert warehouse.check_quality(conn, DAY + dt.timedelta(days=1), 0.05) == ["NO_DATA"]
        warehouse.build_daily_summary(conn, DAY)
        assert report.build_report(conn, DAY, ["S01", "S02"], {})["net_amount"] == "0.00"
