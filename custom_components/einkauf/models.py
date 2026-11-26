"""Plain data classes shared by providers, storage and analysis (no Home Assistant imports)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

ItemKind = Literal["item", "deposit", "discount"]

# A receipt is accepted when items + discounts equal the printed total within this tolerance.
SUM_TOLERANCE = 0.015


@dataclass
class Item:
    """One line of a receipt. `amount` is the printed line amount, `discount` (<= 0) belongs to this line."""

    name: str
    amount: float
    key: str | None = None          # provider article number / EAN; None when the receipt has none
    quantity: float = 1.0
    weighed: bool = False
    unit_price: float | None = None
    discount: float = 0.0
    vat: str | None = None
    kind: ItemKind = "item"

    @property
    def net(self) -> float:
        return round(self.amount + self.discount, 2)


@dataclass
class Receipt:
    """A parsed receipt. `date` is local time ISO 8601 without offset (as printed on the receipt)."""

    provider: str
    receipt_id: str
    date: str | None
    total: float | None
    items: list[Item] = field(default_factory=list)
    saved: float | None = None
    store_id: str | None = None
    store_name: str | None = None
    cancelled: bool = False
    logo_url: str | None = None
    unknown_lines: list[str] = field(default_factory=list)
    account: str | None = None      # set when loaded from the store (config subentry id)

    @property
    def items_sum(self) -> float:
        return round(sum(i.net for i in self.items), 2)

    @property
    def check(self) -> str:
        """'ok' when the items add up to the total, otherwise a short explanation."""
        if self.total is None:
            return "no total"
        if abs(self.items_sum - self.total) < SUM_TOLERANCE:
            return "ok"
        return f"mismatch {self.items_sum:.2f} != {self.total:.2f}"

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class CouponResult:
    active: list[str] = field(default_factory=list)
    newly_activated: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
