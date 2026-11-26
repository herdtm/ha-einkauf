"""Diagnostics download – no credentials, no names, no receipts."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_PROVIDER, VERSION

REDACT = {"refresh_token", "credentials", "device", "person", "legacy_name", "username", "password", "imei",
          "title", "access_token"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict[str, Any]:
    c = entry.runtime_data
    counts = await hass.async_add_executor_job(c.store.receipt_count)
    accounts = []
    for n, (sid, sub) in enumerate(c.subentries.items(), 1):
        st = c.states.get(sid, {})
        accounts.append({
            "account": f"account {n}",
            "provider": sub.data[CONF_PROVIDER],
            "data": async_redact_data(dict(sub.data), REDACT),
            "receipts": counts.get(sid, 0),
            "status": c.account_status(sid),
            "state": async_redact_data({k: v for k, v in st.items() if k != "coupons"}, REDACT),
            "coupons_active": len((st.get("coupons") or {}).get("active", [])),
        })
    data = c.data or {}
    return {
        "version": VERSION,
        "entry": {"version": entry.version, "title": entry.title},
        "accounts": accounts,
        "analysis": {"month": data.get("month"), "groups": len(data.get("groups") or []),
                     "unassigned_items": len(data.get("unassigned_items") or []),
                     "history_months": len(data.get("history") or [])},
    }
