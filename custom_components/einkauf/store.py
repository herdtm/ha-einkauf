"""Local storage of receipts, items, category assignments and per-account state.

Everything lives in ``<config>/.storage/einkauf/`` – the folder Home Assistant keeps out of version control
setups and encrypts in its backups:

* ``einkauf.db`` – SQLite: receipts, items, assignments, account state
* ``raw/<account>/<receipt>.(json|xml)`` – the retailer's raw answer, so receipts can be re-parsed later
* ``logos/`` – retailer logos cached for the card

All methods are blocking; the integration calls them in the executor.

Credentials are **not** stored here but in the config subentry of each account.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .models import Item, Receipt

_LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS receipts (
    account TEXT NOT NULL,
    provider TEXT NOT NULL,
    receipt_id TEXT NOT NULL,
    date TEXT,
    total REAL,
    saved REAL,
    store_id TEXT,
    store_name TEXT,
    cancelled INTEGER NOT NULL DEFAULT 0,
    logo_url TEXT,
    check_result TEXT,
    PRIMARY KEY (account, receipt_id)
);
CREATE INDEX IF NOT EXISTS receipts_date ON receipts (date);
CREATE TABLE IF NOT EXISTS items (
    account TEXT NOT NULL,
    receipt_id TEXT NOT NULL,
    pos INTEGER NOT NULL,
    key TEXT,
    name TEXT NOT NULL,
    quantity REAL,
    weighed INTEGER,
    unit_price REAL,
    amount REAL NOT NULL,
    discount REAL NOT NULL DEFAULT 0,
    vat TEXT,
    kind TEXT NOT NULL,
    PRIMARY KEY (account, receipt_id, pos)
);
CREATE TABLE IF NOT EXISTS assignments (
    provider TEXT NOT NULL,
    key TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    source TEXT NOT NULL DEFAULT 'user',
    PRIMARY KEY (provider, key)
);
CREATE TABLE IF NOT EXISTS account_state (account TEXT PRIMARY KEY, state TEXT NOT NULL);
"""

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def item_key(item: Item) -> str:
    """Key under which an article is assigned to a category: article number if printed, else the name."""
    return item.key or item.name


class Store:
    def __init__(self, base: Path) -> None:
        self.base = base
        self.raw_dir = base / "raw"
        self.logo_dir = base / "logos"
        self._lock = threading.RLock()
        self._db: sqlite3.Connection | None = None

    # ---- connection -------------------------------------------------------------------------------------

    def open(self) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        try:
            self.base.chmod(0o700)
        except OSError:
            pass
        db = sqlite3.connect(self.base / "einkauf.db", check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        db.commit()
        self._db = db

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            assert self._db is not None, "store not open"
            try:
                yield self._db
                self._db.commit()
            except Exception:
                self._db.rollback()
                raise

    # ---- meta -------------------------------------------------------------------------------------------

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._tx() as db:
            row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    # ---- receipts ---------------------------------------------------------------------------------------

    def known_ids(self, account: str) -> set[str]:
        with self._tx() as db:
            return {r["receipt_id"] for r in db.execute("SELECT receipt_id FROM receipts WHERE account = ?", (account,))}

    def save_raw(self, account: str, receipt_id: str, content: bytes, suffix: str) -> Path:
        folder = self.raw_dir / _SAFE.sub("_", account)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{_SAFE.sub('_', receipt_id)}{suffix}"
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(path)
        return path

    def raw_files(self, account: str) -> list[Path]:
        folder = self.raw_dir / _SAFE.sub("_", account)
        return sorted(p for p in folder.glob("*") if p.is_file() and not p.name.endswith(".tmp")) if folder.exists() else []

    def save_receipt(self, account: str, receipt: Receipt) -> None:
        with self._tx() as db:
            db.execute("DELETE FROM items WHERE account = ? AND receipt_id = ?", (account, receipt.receipt_id))
            db.execute(
                "INSERT OR REPLACE INTO receipts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (account, receipt.provider, receipt.receipt_id, receipt.date, receipt.total, receipt.saved,
                 receipt.store_id, receipt.store_name, int(receipt.cancelled), receipt.logo_url, receipt.check),
            )
            db.executemany(
                "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [(account, receipt.receipt_id, pos, i.key, i.name, i.quantity, int(i.weighed), i.unit_price, i.amount,
                  i.discount, i.vat, i.kind) for pos, i in enumerate(receipt.items)],
            )

    def receipts(self, accounts: Iterable[str] | None = None) -> list[Receipt]:
        """All receipts (optionally of some accounts), oldest first, with their items."""
        accounts = list(accounts) if accounts is not None else None
        where, args = "", []
        if accounts is not None:
            where = f"WHERE account IN ({','.join('?' * len(accounts))})"
            args = accounts
        with self._tx() as db:
            rows = db.execute(f"SELECT * FROM receipts {where} ORDER BY date", args).fetchall()
            item_rows = db.execute(f"SELECT * FROM items {where} ORDER BY account, receipt_id, pos", args).fetchall()
        items: dict[tuple[str, str], list[Item]] = {}
        for r in item_rows:
            items.setdefault((r["account"], r["receipt_id"]), []).append(Item(
                key=r["key"], name=r["name"], quantity=r["quantity"], weighed=bool(r["weighed"]),
                unit_price=r["unit_price"], amount=r["amount"], discount=r["discount"], vat=r["vat"], kind=r["kind"]))
        out = []
        for r in rows:
            rec = Receipt(provider=r["provider"], receipt_id=r["receipt_id"], date=r["date"], total=r["total"],
                          saved=r["saved"], store_id=r["store_id"], store_name=r["store_name"],
                          cancelled=bool(r["cancelled"]), logo_url=r["logo_url"], account=r["account"],
                          items=items.get((r["account"], r["receipt_id"]), []))
            out.append(rec)
        return out

    def last_dates(self) -> dict[str, str]:
        with self._tx() as db:
            return {r["account"]: r["d"] for r in db.execute(
                "SELECT account, MAX(date) d FROM receipts WHERE cancelled = 0 GROUP BY account")}

    def receipt_count(self) -> dict[str, int]:
        with self._tx() as db:
            return {r["account"]: r["n"] for r in db.execute("SELECT account, COUNT(*) n FROM receipts GROUP BY account")}

    def delete_account(self, account: str) -> None:
        """Remove every receipt and raw file of an account (the user removed the account)."""
        with self._tx() as db:
            db.execute("DELETE FROM items WHERE account = ?", (account,))
            db.execute("DELETE FROM receipts WHERE account = ?", (account,))
            db.execute("DELETE FROM account_state WHERE account = ?", (account,))
        for path in self.raw_files(account):
            path.unlink(missing_ok=True)
        folder = self.raw_dir / _SAFE.sub("_", account)
        if folder.exists():
            folder.rmdir()

    def accounts_with_data(self) -> set[str]:
        with self._tx() as db:
            return {r["account"] for r in db.execute("SELECT DISTINCT account FROM receipts")} | {
                r["account"] for r in db.execute("SELECT account FROM account_state")}

    # ---- assignments ------------------------------------------------------------------------------------

    def assignments(self) -> dict[tuple[str, str], str]:
        with self._tx() as db:
            return {(r["provider"], r["key"]): r["code"] for r in db.execute("SELECT provider, key, code FROM assignments")}

    def assign(self, provider: str, key: str, code: str, name: str | None = None, source: str = "user") -> None:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO assignments VALUES (?,?,?,?,?)", (provider, key, code, name, source))

    def assign_many(self, rows: Iterable[tuple[str, str, str, str | None]], source: str, keep_user: bool = True) -> int:
        """Bulk import. With keep_user, assignments the user made in the card are not overwritten."""
        n = 0
        with self._tx() as db:
            user = {(r["provider"], r["key"]) for r in db.execute("SELECT provider, key FROM assignments WHERE source='user'")}
            for provider, key, code, name in rows:
                if keep_user and (provider, key) in user:
                    continue
                db.execute("INSERT OR REPLACE INTO assignments VALUES (?,?,?,?,?)", (provider, key, code, name, source))
                n += 1
        return n

    # ---- account state ----------------------------------------------------------------------------------

    def state(self, account: str) -> dict:
        with self._tx() as db:
            row = db.execute("SELECT state FROM account_state WHERE account = ?", (account,)).fetchone()
        return json.loads(row["state"]) if row else {}

    def set_state(self, account: str, state: dict) -> None:
        with self._tx() as db:
            db.execute("INSERT OR REPLACE INTO account_state VALUES (?, ?)", (account, json.dumps(state)))
