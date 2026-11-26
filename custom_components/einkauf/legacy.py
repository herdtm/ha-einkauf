"""Import from the file layout of the pre-release version (``<config>/einkauf_daten/``) and assignment files.

Layout that is read (all optional):

    einkauf_daten/lidl_<person>.json        {"country": "DE", "refresh_token": …}   ("land" in old files)
    einkauf_daten/edeka_<person>.json       {"geraet": {imei, hersteller, modell}, "zugang": {username, password}}
    einkauf_daten/lidl/<person>/<id>.json   raw receipts ({"liste"|"list": …, "detail": …})
    einkauf_daten/edeka/<person>/<id>.xml   raw receipts
    einkauf_daten/zuordnung.tsv             assignments: chain/provider <TAB> key <TAB> code <TAB> name

Nothing is deleted or changed in that folder. The same TSV format is used to import a household's assignments
on another installation: copy the file to ``einkauf_daten/zuordnung.tsv`` and reload the integration.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .categories.taxonomy import is_valid
from .providers import PROVIDERS
from .store import Store

_LOGGER = logging.getLogger(__name__)

FOLDER = "einkauf_daten"
ASSIGNMENT_FILE = "zuordnung.tsv"
# chain names used in old files → provider keys
CHAINS = {"lidl": "lidl_plus", "lidl_plus": "lidl_plus", "edeka": "edeka"}
_FILES = {"lidl_plus": ("lidl", ".json"), "edeka": ("edeka", ".xml")}


def legacy_accounts(config_dir: Path) -> list[dict]:
    """Accounts found in the old folder: [{provider, person, legacy_name, data}]."""
    base = config_dir / FOLDER
    found = []
    for path in sorted(base.glob("lidl_*.json")):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("refresh_token"):
            name = path.stem[len("lidl_"):]
            found.append({"provider": "lidl_plus", "person": name.capitalize(), "legacy_name": name,
                          "data": {"country": d.get("country") or d.get("land") or "DE",
                                   "refresh_token": d["refresh_token"], "logged_in": d.get("angemeldet")}})
    for path in sorted(base.glob("edeka_*.json")):
        if path.stem.endswith("_login"):
            continue
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        g, z = d.get("geraet") or {}, d.get("zugang") or {}
        if z.get("username"):
            name = path.stem[len("edeka_"):]
            found.append({"provider": "edeka", "person": name.capitalize(), "legacy_name": name,
                          "data": {"country": "DE",
                                   "device": {"imei": g.get("imei"), "maker": g.get("hersteller"),
                                              "model": g.get("modell")},
                                   "credentials": {"username": z["username"], "password": z.get("password", "")},
                                   "logged_in": d.get("angemeldet")}})
    return found


def import_receipts(store: Store, config_dir: Path, provider: str, legacy_name: str, account: str) -> dict:
    """Copy and parse the raw receipts of one old account. Already known receipts are skipped."""
    folder, suffix = _FILES[provider]
    source = config_dir / FOLDER / folder / legacy_name
    known = store.known_ids(account)
    parse = PROVIDERS[provider].parse
    result = {"imported": 0, "mismatch": 0, "failed": 0}
    for path in sorted(source.glob(f"*{suffix}")) if source.exists() else []:
        if path.stem in known:
            continue
        raw = path.read_bytes()
        try:
            receipt = parse(raw, path.stem)
        except Exception:  # noqa: BLE001 - one broken file must not stop the import
            result["failed"] += 1
            _LOGGER.warning("Could not parse an old %s receipt (%s)", provider, path.name)
            continue
        store.save_raw(account, receipt.receipt_id, raw, suffix)
        store.save_receipt(account, receipt)
        result["imported"] += 1
        result["mismatch"] += receipt.check != "ok"
    return result


def read_assignment_file(path: Path) -> list[tuple[str, str, str, str | None]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = (line.split("\t") + ["", "", "", ""])[:4]
        provider = CHAINS.get(parts[0].strip().lower())
        key, code, name = parts[1], parts[2].strip(), parts[3] or None
        if provider and key and is_valid(code):
            rows.append((provider, key, code, name))
    return rows


def import_assignment_file(store: Store, config_dir: Path) -> int | None:
    """Import einkauf_daten/zuordnung.tsv when it changed since the last import. Returns the count or None."""
    path = config_dir / FOLDER / ASSIGNMENT_FILE
    if not path.exists():
        return None
    stamp = str(path.stat().st_mtime_ns)
    if store.get_meta("assignment_file") == stamp:
        return None
    n = store.assign_many(read_assignment_file(path), source="import")
    store.set_meta("assignment_file", stamp)
    _LOGGER.info("Imported %d category assignments from %s/%s", n, FOLDER, ASSIGNMENT_FILE)
    return n
