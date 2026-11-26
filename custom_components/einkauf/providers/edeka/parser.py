"""Parse EDEKA receipts (answer of ``getFormattedReceipt``, SOAP/XML). Pure functions, no network.

The receipt has no article numbers: each line has ``lineType`` (NORMAL, DISCOUNT, SEPARATOR, …), ``leftSide``
and ``rightSide`` as printed. A quantity line ("2 x 1,09", "0.101 x 25,90€" in kg, "-1.000 x 0,25€" for
returned bottles) stands *before* the article it belongs to.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime

from ...models import Item, Receipt

PROVIDER = "edeka"
AMOUNT = re.compile(r"(-?\d{1,5},\d{2})")
TAX = re.compile(r"\b([A-D])\s*\*?\s*$")
QUANTITY = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(kg|Stk|St)?\s*[xX*]\s*(\d+,\d{2})")
DEPOSIT_PREFIXES = ("PFAND", "LEERG", "EINWEG", "MEHRWEG")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def find(node: ET.Element, name: str) -> ET.Element | None:
    return next((k for k in node.iter() if _local(k.tag) == name), None)


def text(node: ET.Element, name: str, default: str = "") -> str:
    k = find(node, name)
    return k.text if k is not None and k.text is not None else default


def number(value: str | None) -> float | None:
    """'1.234,56' → 1234.56; quantities like '0.101' (dot, no comma) stay decimals."""
    if not value:
        return None
    if "," not in value:
        return float(value)
    return float(value.replace(".", "").replace(",", "."))


def local_iso(value: str | None) -> str | None:
    """'Fri Aug 28 17:53:29 CEST 2026' (local time) → '2026-08-28T17:53:29'."""
    if not value:
        return None
    try:
        t = value.split()
        return datetime.strptime(f"{t[1]} {t[2]} {t[3]} {t[5]}", "%b %d %H:%M:%S %Y").isoformat()
    except (IndexError, ValueError):
        return value


def parse(raw: bytes, receipt_id: str) -> Receipt:
    root = ET.fromstring(raw)
    receipt = find(root, "formattedReceipt")
    if receipt is None:
        raise ValueError("no formattedReceipt in answer")
    total = number(text(receipt, "sum").replace(".", ",")) if text(receipt, "sum") else None
    date = None
    header = text(receipt, "header")
    if header.strip().startswith("<"):
        try:
            h = ET.fromstring(header)
            date = text(h, "date") or None
            total = float(text(h, "total")) if text(h, "total") else total
        except (ET.ParseError, ValueError):
            pass
    items: list[Item] = []
    unknown: list[str] = []
    pending = None
    for line in (k for k in receipt.iter() if _local(k.tag) == "item"):
        kind = (text(line, "lineType") or "NORMAL").upper()
        left, right = text(line, "leftSide").strip(), text(line, "rightSide").strip()
        if kind == "SEPARATOR" or not (left or right):
            continue
        amounts = AMOUNT.findall(right)
        q = QUANTITY.match(left)
        if q and not amounts:
            count = number(q.group(1))
            weighed = bool(q.group(2) and q.group(2).lower() == "kg") or abs(count - round(count)) > 1e-9
            pending = (count, weighed, number(q.group(3)))
            continue
        if not amounts:
            unknown.append(f"{kind}: {left} | {right}")
            continue
        value = number(amounts[-1])
        if kind == "DISCOUNT" and items:
            items[-1].discount = round(items[-1].discount + value, 2)
            continue
        tax = TAX.search(right)
        items.append(Item(
            key=None,
            name=left,
            quantity=pending[0] if pending else 1.0,
            weighed=pending[1] if pending else False,
            unit_price=pending[2] if pending else value,
            amount=value,
            vat=tax.group(1) if tax else None,
            kind="deposit" if left.upper().startswith(DEPOSIT_PREFIXES) else ("discount" if kind == "DISCOUNT" else "item"),
        ))
        pending = None
    shop = " ".join(x for x in (text(receipt, "shopName"), text(receipt, "shopCity")) if x).strip()
    logo = text(receipt, "shopLogoImageId")
    return Receipt(
        provider=PROVIDER,
        receipt_id=text(receipt, "id") or receipt_id,
        date=local_iso(date),
        total=total,
        items=items,
        saved=float(text(receipt, "savedAmount") or 0),
        store_id=text(receipt, "shopNativeId") or None,
        store_name=shop or None,
        cancelled=text(receipt, "canceled") == "true",
        logo_url=f"edeka-image:{logo}" if logo else None,
        unknown_lines=unknown,
    )
