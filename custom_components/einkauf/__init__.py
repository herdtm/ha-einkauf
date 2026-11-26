"""Einkauf – what does the household spend on which kind of groceries, and where?

Fetches digital receipts (Lidl Plus, EDEKA) per account, sorts every article into one of 12 groups, activates
Lidl Plus coupons, and ships its own Lovelace card (``custom:einkauf-card``).

Data stays local: receipts in ``<config>/.storage/einkauf/``, credentials in the config subentries.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import legacy
from .categories.taxonomy import as_list, is_valid
from .config_flow import account_title, account_unique_id
from .const import (
    CARD_URL,
    CONF_PERSON,
    CONF_PROVIDER,
    DOMAIN,
    LOGO_URL,
    SERVICE_ASSIGN,
    SERVICE_DETAILS,
    SERVICE_REFRESH,
    STORAGE_FOLDER,
    SUBENTRY_ACCOUNT,
    URL_BASE,
)
from .coordinator import EinkaufCoordinator
from .logos import LogoCache
from .providers import PROVIDERS
from .store import Store

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type EinkaufConfigEntry = ConfigEntry[EinkaufCoordinator]

DETAILS_SCHEMA = vol.Schema({
    vol.Optional("monat"): cv.matches_regex(r"^\d{4}-\d{2}$"),
    vol.Optional("person"): cv.string,
})
ASSIGN_SCHEMA = vol.Schema({
    vol.Required("provider"): vol.In(list(PROVIDERS)),
    vol.Required("key"): cv.string,
    vol.Required("code"): cv.string,
    vol.Optional("name"): cv.string,
})


def _storage(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(".storage", STORAGE_FOLDER))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card and the logo cache, register the services (once, independent of the entry)."""
    logo_dir = _storage(hass) / "logos"
    await hass.async_add_executor_job(lambda: logo_dir.mkdir(parents=True, exist_ok=True))
    await hass.http.async_register_static_paths([
        StaticPathConfig(URL_BASE, str(Path(__file__).parent / "frontend"), True),
        StaticPathConfig(LOGO_URL, str(logo_dir), False),
    ])
    add_extra_js_url(hass, CARD_URL)

    def coordinator() -> EinkaufCoordinator:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                return entry.runtime_data
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")

    async def refresh(call: ServiceCall) -> None:
        await coordinator().async_fetch_now()

    async def details(call: ServiceCall) -> ServiceResponse:
        """All values of a month and/or one person (the card asks when a month or person is tapped)."""
        c = coordinator()
        data = await c.async_details(call.data.get("monat"), call.data.get("person") or None)
        data["categories"] = as_list(hass.config.language or "en")
        return data

    async def assign(call: ServiceCall) -> None:
        code = call.data["code"]
        if not is_valid(code):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="invalid_code",
                                         translation_placeholders={"code": code})
        c = coordinator()
        await hass.async_add_executor_job(c.store.assign, call.data["provider"], call.data["key"], code,
                                          call.data.get("name"), "user")
        await c.async_recompute()

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh)
    hass.services.async_register(DOMAIN, SERVICE_DETAILS, details, schema=DETAILS_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, SERVICE_ASSIGN, assign, schema=ASSIGN_SCHEMA)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Version 1 (pre-release, accounts as files in <config>/einkauf_daten/) → 2 (accounts as subentries)."""
    if entry.version > 2:
        return False
    if entry.version == 1:
        found = await hass.async_add_executor_job(legacy.legacy_accounts, Path(hass.config.config_dir))
        existing = {s.unique_id for s in entry.subentries.values()}
        for acc in found:
            unique = account_unique_id(acc["provider"], acc["person"])
            if unique in existing:
                continue
            hass.config_entries.async_add_subentry(entry, ConfigSubentry(
                data={CONF_PROVIDER: acc["provider"], CONF_PERSON: acc["person"], "legacy_name": acc["legacy_name"],
                      **acc["data"]},
                subentry_type=SUBENTRY_ACCOUNT, title=account_title(acc["provider"], acc["person"]), unique_id=unique))
        hass.config_entries.async_update_entry(entry, version=2)
        _LOGGER.info("Einkauf: %d account(s) taken over from the old file layout", len(found))
    return True


def _prepare_store(hass: HomeAssistant, store: Store, entry: ConfigEntry) -> None:
    """Runs in the executor: open the database, take over old data once, drop data of removed accounts."""
    store.open()
    config_dir = Path(hass.config.config_dir)
    for sid, sub in entry.subentries.items():
        name = sub.data.get("legacy_name")
        if name and not store.get_meta(f"legacy_{sid}"):
            result = legacy.import_receipts(store, config_dir, sub.data[CONF_PROVIDER], name, sid)
            store.set_meta(f"legacy_{sid}", json.dumps(result))
            _LOGGER.info("Einkauf: %s – %d old receipts taken over (%d do not add up, %d unreadable)",
                         sub.title, result["imported"], result["mismatch"], result["failed"])
    legacy.import_assignment_file(store, config_dir)
    known = set(json.loads(store.get_meta("accounts", "[]") or "[]"))
    current = set(entry.subentries)
    for removed in (known - current) & store.accounts_with_data():
        store.delete_account(removed)
        _LOGGER.info("Einkauf: receipts of a removed account deleted")
    store.set_meta("accounts", json.dumps(sorted(current)))


async def async_setup_entry(hass: HomeAssistant, entry: EinkaufConfigEntry) -> bool:
    store = Store(_storage(hass))
    await hass.async_add_executor_job(_prepare_store, hass, store, entry)
    coordinator = EinkaufCoordinator(hass, entry, store, LogoCache(hass, store))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    accounts = set(entry.subentries)

    async def changed(hass: HomeAssistant, entry: ConfigEntry) -> None:
        # Tokens are rewritten on every Lidl fetch – reload only when accounts were added or removed.
        if set(entry.subentries) != accounts:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(changed))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EinkaufConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await hass.async_add_executor_job(entry.runtime_data.store.close)
    return ok
