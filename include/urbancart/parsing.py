"""T3: parse POS timestamps and exact decimal values."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    TZ = ZoneInfo("Asia/Tashkent")
except ZoneInfoNotFoundError:
    # Windows without installed tzdata: the pilot uses fixed UTC+5.
    TZ = dt.timezone(dt.timedelta(hours=5), "Asia/Tashkent")

_NUMBER = re.compile(r"-?[0-9]+(?:[.,][0-9]+)?")
_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})?")
_EU = re.compile(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}")


def parse_sold_at(text: str) -> dt.datetime:
    if isinstance(text, str) and _ISO.fullmatch(text):
        ts = dt.datetime.fromisoformat(text)
    elif isinstance(text, str) and _EU.fullmatch(text):
        ts = dt.datetime.strptime(text, "%d.%m.%Y %H:%M:%S")
    else:
        raise ValueError("Invalid POS timestamp")
    return ts.replace(tzinfo=TZ) if ts.tzinfo is None else ts.astimezone(TZ)


def business_date_of(ts: dt.datetime) -> dt.date:
    if ts.tzinfo is None or ts.utcoffset() is None:
        ts = ts.replace(tzinfo=TZ)
    return (ts.astimezone(TZ) - dt.timedelta(hours=4)).date()


def parse_decimal(text: str) -> Decimal:
    if not isinstance(text, str) or not _NUMBER.fullmatch(text):
        raise ValueError("Invalid POS number")
    return Decimal(text.replace(",", "."))


def parse_qty(text: str, unit: str) -> Decimal:
    qty = parse_decimal(text)
    if qty == 0 or (unit == "pcs" and qty != qty.to_integral_value()):
        raise ValueError("Invalid quantity")
    return qty


def parse_price(text: str) -> Decimal:
    price = parse_decimal(text)
    if price <= 0:
        raise ValueError("Price must be positive")
    return price


def parse_discount(text: str) -> Decimal:
    if text == "":
        return Decimal(0)
    if isinstance(text, str) and text.endswith("%"):
        discount = parse_decimal(text[:-1]) / Decimal(100)
    else:
        discount = parse_decimal(text)
    if not Decimal(0) <= discount < Decimal(1):
        raise ValueError("Discount outside [0, 1)")
    return discount
