"""Parse Lidl Plus receipts (pure functions, no network).

Two formats exist:

* **HTML** (since 2023): ``detail.htmlPrintedReceipt``. Every printed line is one or more
  ``<span id="purchase_list_line_N">`` with the same id. Article lines carry ``class="article"`` and
  ``data-art-id``, ``data-art-description``, ``data-unit-price``, ``data-art-quantity``, ``data-tax-type``.
  A following article span starting with blanks and the same article id is the weight line
  ("0,957 kg x 6,90 EUR/kg"). ``class="discount"`` is a Lidl Plus or multi-buy discount for the line above.
  Without a class: "Preisvorteil -0,10" (discount for the line above), "Pfandrückgabe -0,75 B" (returned
  bottles, its own line) followed by "-3 x 0,25" (number of bottles).
* **NATIVE** (until 2023): ``detail.itemsLine`` as JSON with the deposit attached to the article.

The raw format stored by this integration is ``{"list": <entry of the receipt list>, "detail": <receipt>}``.
"""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser

from ...models import Item, Receipt

_AMOUNT = r"(-?\d{1,5},\d{2})"
AMOUNT_AT_END = re.compile(_AMOUNT + r"\s*(?:[A-Z]{1,2}\*?)?\s*$")
WEIGHT = re.compile(r"(\d+,\d{1,3})\s*kg", re.I)
# Deposit words in the Lidl Plus countries we have seen; extend when receipts from other countries show up.
DEPOSIT = re.compile(r"(Pfand|Leergut|Statiegeld|Emballage|Pant|Z[aá]loha|Kaucja|Depósito|Deposit)", re.I)
QUANTITY_LINE = re.compile(r"^\s*(-?\d+)\s*x\s+\d+,\d{2}\s*$")
TO_PAY = re.compile(r"zu zahlen\s*" + _AMOUNT, re.I)
SAVED = re.compile(_AMOUNT + r"\s*EUR gespart")
PROVIDER = "lidl_plus"


def number(text: str | None) -> float | None:
    """'1.234,56' → 1234.56"""
    if text is None or text == "":
        return None
    return float(str(text).replace(".", "").replace(",", "."))


class _Lines(HTMLParser):
    """Collect, per purchase_list_line_N, the attributes of the first span and the text of all spans."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: dict[str, dict] = {}
        self.order: list[str] = []
        self.text: list[str] = []
        self._current: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "span" and (a.get("id") or "").startswith("purchase_list_line_"):
            self._current = a["id"]
            if self._current not in self.lines:
                self.lines[self._current] = {"attr": a, "text": ""}
                self.order.append(self._current)
        elif tag == "br":
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag == "span":
            self._current = None

    def handle_data(self, data):
        if self._current:
            self.lines[self._current]["text"] += data
        self.text.append(data)


def parse_html(source: str) -> tuple[list[Item], dict]:
    """Receipt HTML → (items, info). Discounts are added to the item above them."""
    p = _Lines()
    p.feed(source)
    items: list[Item] = []
    unknown: list[str] = []
    for line_id in p.order:
        line = p.lines[line_id]
        a, text = line["attr"], line["text"]
        classes = set((a.get("class") or "").split())
        end = AMOUNT_AT_END.search(text.rstrip())
        if "article" in classes:
            if text[:1].isspace() and items and a.get("data-art-id") in (None, items[-1].key):
                weight = WEIGHT.search(text)  # weight line of the article above
                if weight:
                    items[-1].quantity = number(weight.group(1)) or items[-1].quantity
                    items[-1].weighed = True
                continue
            qty_text = a.get("data-art-quantity")
            name = html.unescape(a.get("data-art-description") or text.strip())
            items.append(Item(
                key=a.get("data-art-id"),
                name=name,
                quantity=number(qty_text) if qty_text else 1.0,
                weighed=bool(qty_text and "," in qty_text),
                unit_price=number(a.get("data-unit-price")),
                amount=number(end.group(1)) if end else None,  # type: ignore[arg-type]
                vat=a.get("data-tax-type"),
                kind="deposit" if DEPOSIT.match(name) else "item",
            ))
        elif "discount" in classes:
            if end and items:
                items[-1].discount = round(items[-1].discount + number(end.group(1)), 2)
            elif end:
                unknown.append(text.strip())
        elif "currency" in classes or not text.strip():
            continue
        elif QUANTITY_LINE.match(text):
            # "-3 x 0,25" below a returned-bottles line: number of bottles, the amount is in the line above
            if items and items[-1].kind == "deposit":
                items[-1].quantity = abs(number(QUANTITY_LINE.match(text).group(1)))
        elif end and DEPOSIT.match(text.strip()):
            tax = re.search(r"\s([A-Z])\s*$", text.rstrip())
            items.append(Item(key=None, name=AMOUNT_AT_END.sub("", text.rstrip()).strip(),
                              amount=number(end.group(1)), vat=tax.group(1) if tax else None, kind="deposit"))
        elif end and number(end.group(1)) < 0 and items:
            # "Preisvorteil -0,10" without a class – reduces the item above
            items[-1].discount = round(items[-1].discount + number(end.group(1)), 2)
        else:
            unknown.append(f"[{' '.join(sorted(classes)) or '-'}] {text.strip()}")
    for item in items:  # weighed items sometimes print the amount only in the weight line
        if item.amount is None and item.unit_price is not None:
            item.amount = round(item.quantity * item.unit_price, 2)
        if item.amount is None:
            item.amount = 0.0
    rest = html.unescape("".join(p.text))
    to_pay, saved = TO_PAY.search(rest), SAVED.search(rest)
    return items, {
        "to_pay": number(to_pay.group(1)) if to_pay else None,
        "saved": number(saved.group(1)) if saved else None,
        "unknown_lines": unknown,
    }


def _num(value) -> float:
    if value is None:
        return 0.0
    return float(value) if isinstance(value, (int, float)) else number(str(value)) or 0.0


def parse_native(lines: list[dict]) -> list[Item]:
    """Older receipts (until 2023): JSON lines with the deposit attached to the article."""
    items: list[Item] = []
    for z in lines:
        name = z.get("name") or ""
        items.append(Item(
            key=z.get("codeInput"),
            name=name,
            quantity=_num(z.get("quantity") or 1),
            weighed=bool(z.get("isWeight")),
            unit_price=_num(z.get("currentUnitPrice")),
            amount=_num(z.get("originalAmount")),
            discount=round(-sum(abs(_num(d.get("amount"))) for d in z.get("discounts") or []), 2),
            vat=z.get("taxGroupName"),
            kind="deposit" if DEPOSIT.match(name) else "item",
        ))
        deposit = z.get("deposit")
        if deposit:
            items.append(Item(key=None, name=deposit.get("description") or "Pfand",
                              quantity=_num(deposit.get("quantity") or 1),
                              unit_price=_num(deposit.get("unitPrice")), amount=_num(deposit.get("amount")),
                              vat=deposit.get("taxGroupName"), kind="deposit"))
    return items


def _list_total(entry: dict) -> float | None:
    for k in ("totalAmount", "totalAmountNumeric", "total"):
        if entry.get(k) is not None:
            return _num(entry[k])
    return None


def parse(raw: bytes, receipt_id: str) -> Receipt:
    data = json.loads(raw)
    entry = data.get("list") or data.get("liste") or {}  # "liste": files of the pre-release version
    detail = data.get("detail") or {}
    source = detail.get("htmlPrintedReceipt") or ""
    if source:
        items, info = parse_html(source)
    else:
        items, info = parse_native(detail.get("itemsLine") or []), {"unknown_lines": []}
    store = detail.get("store") or entry.get("store") or {}
    if not isinstance(store, dict):
        store = {"name": str(store)}
    total = _list_total(entry)
    if total is None:
        total = _list_total(detail) if _list_total(detail) is not None else info.get("to_pay")
    date = detail.get("date") or entry.get("date")
    return Receipt(
        provider=PROVIDER,
        receipt_id=str(detail.get("id") or entry.get("id") or receipt_id),
        date=_local_iso(date),
        total=total,
        items=items,
        saved=info.get("saved"),
        store_id=store.get("id") or entry.get("storeCode"),
        store_name=store.get("name") or store.get("address"),
        logo_url=detail.get("logoUrl") or entry.get("iconUrl"),
        unknown_lines=info.get("unknown_lines", []),
    )


def _local_iso(value: str | None) -> str | None:
    """Lidl prints local time; keep 'YYYY-MM-DDTHH:MM:SS' and drop any offset/fraction."""
    if not value:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)", value)
    return f"{m.group(1)}T{m.group(2)}" if m else value
