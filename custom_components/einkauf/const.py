"""Constants of the Einkauf integration."""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

DOMAIN = "einkauf"
SUBENTRY_ACCOUNT = "account"

CONF_PROVIDER = "provider"
CONF_PERSON = "person"
CONF_COUNTRY = "country"
CONF_PASTED = "pasted"

CHECK_INTERVAL = timedelta(minutes=30)   # how often the hub looks whether something is due
FETCH_INTERVAL = timedelta(hours=2)      # receipts per account
COUPON_INTERVAL = timedelta(hours=6)     # coupon activation per account
MAX_BACKOFF = timedelta(hours=6)         # longest wait after repeated errors

STORAGE_FOLDER = "einkauf"               # <config>/.storage/einkauf
URL_BASE = "/einkauf_static"
CARD_FILE = "einkauf-card.js"

VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8"))["version"]
CARD_URL = f"{URL_BASE}/{CARD_FILE}?v={VERSION}"
LOGO_URL = f"{URL_BASE}/logos"

SERVICE_REFRESH = "aktualisieren"
SERVICE_DETAILS = "details"
SERVICE_ASSIGN = "zuordnen"
