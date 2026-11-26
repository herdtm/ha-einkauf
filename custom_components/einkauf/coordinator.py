"""The hub: fetches receipts per account when due, activates coupons, and recomputes the analysis.

Every 30 minutes it checks each account:
* receipts are fetched every 2 hours, coupons activated every 6 hours (per account),
* after an error the account waits (30 min, doubling up to 6 h); a rate limit is honoured exactly,
* a refused login marks the account "login required" and raises a repair issue; other accounts go on.

The first update after start-up does not touch the network – it only computes from stored receipts.
"""
from __future__ import annotations

import logging
import time
from dataclasses import asdict

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .analysis import Account, analyse
from .const import CHECK_INTERVAL, CONF_PERSON, CONF_PROVIDER, COUPON_INTERVAL, DOMAIN, FETCH_INTERVAL, MAX_BACKOFF
from .logos import LogoCache
from .providers import PROVIDERS
from .providers.base import AuthError, ProviderError, RateLimited
from .store import Store

_LOGGER = logging.getLogger(__name__)
FIRST_BACKOFF = 1800.0


def issue_id(subentry_id: str) -> str:
    return f"login_{subentry_id}"


class EinkaufCoordinator(DataUpdateCoordinator[dict]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, store: Store, logos: LogoCache) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=CHECK_INTERVAL, config_entry=entry)
        self.store = store
        self.logos = logos
        self._local_only = True
        self.states: dict[str, dict] = {}
        self.last_dates: dict[str, str] = {}

    # ---- accounts ---------------------------------------------------------------------------------------

    @property
    def subentries(self) -> dict[str, ConfigSubentry]:
        return {sid: s for sid, s in self.config_entry.subentries.items()
                if s.data.get(CONF_PROVIDER) in PROVIDERS}

    def accounts(self) -> dict[str, Account]:
        return {sid: Account(sid, s.data[CONF_PROVIDER], PROVIDERS[s.data[CONF_PROVIDER]].chain, s.data[CONF_PERSON])
                for sid, s in self.subentries.items()}

    def _saver(self, subentry_id: str):
        async def save(data: dict) -> None:
            sub = self.config_entry.subentries.get(subentry_id)
            if sub is not None:
                self.hass.config_entries.async_update_subentry(self.config_entry, sub, data={**sub.data, **data})
        return save

    # ---- update -----------------------------------------------------------------------------------------

    async def _async_update_data(self) -> dict:
        local_only, self._local_only = self._local_only, False
        if not local_only:
            for sid in self.subentries:
                await self._account_update(sid, force=False)
        return await self._analyse()

    async def async_fetch_now(self) -> None:
        """Service einkauf.aktualisieren: fetch every account now (errors still respect rate limits)."""
        for sid in self.subentries:
            await self._account_update(sid, force=True)
        self.async_set_updated_data(await self._analyse())

    async def async_recompute(self) -> None:
        self.async_set_updated_data(await self._analyse())

    async def _account_update(self, sid: str, force: bool) -> None:
        sub = self.config_entry.subentries[sid]
        provider_cls = PROVIDERS[sub.data[CONF_PROVIDER]]
        state = await self.hass.async_add_executor_job(self.store.state, sid)
        now = time.time()
        if now < state.get("wait_until", 0) and (not force or state.get("rate_limited")):
            self.states[sid] = state
            return
        if state.get("login_required"):
            if sub.data.get("logged_in") == state.get("failed_login"):
                self.states[sid] = state
                return  # waits for a new login (reconfigure or repair) – no point in asking the retailer again
            state.update(login_required=False, wait_until=0)  # logged in again since the failure
        fetch_due = force or now - state.get("fetched", 0) >= FETCH_INTERVAL.total_seconds()
        coupons_due = provider_cls.supports_coupons and (
            force or now - state.get("coupons_at", 0) >= COUPON_INTERVAL.total_seconds())
        if not fetch_due and not coupons_due:
            self.states[sid] = state
            return
        provider = provider_cls(async_get_clientsession(self.hass), dict(sub.data), self._saver(sid))
        try:
            if fetch_due:
                known = await self.hass.async_add_executor_job(self.store.known_ids, sid)
                raws = await provider.fetch_new(known)
                new = await self.hass.async_add_executor_job(self._store_raws, sid, provider_cls, raws)
                state.update(fetched=now, new=new)
            if coupons_due:
                result = await provider.activate_coupons()
                state.update(coupons_at=now, coupons=asdict(result) | {"errors": result.errors[:5]})
            state.update(ok=now, error=None, errors_in_row=0, wait_until=0, rate_limited=False,
                         login_required=False)
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(sid))
        except AuthError as err:
            _LOGGER.warning("%s: login no longer accepted – please log in again", sub.title)
            _LOGGER.debug("%s: %s", sub.title, err)
            state.update(error="login_required", login_required=True, failed=now,
                         failed_login=sub.data.get("logged_in"))
            ir.async_create_issue(self.hass, DOMAIN, issue_id(sid), is_fixable=True, is_persistent=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key="login_required",
                                  translation_placeholders={"account": sub.title}, data={"subentry_id": sid})
        except RateLimited as err:
            state.update(error="rate_limited", rate_limited=True, wait_until=now + err.retry_after, failed=now)
        except ProviderError as err:
            n = state.get("errors_in_row", 0) + 1
            wait = min(FIRST_BACKOFF * 2 ** (n - 1), MAX_BACKOFF.total_seconds())
            _LOGGER.info("%s: fetch failed (%s), next try in %d min", sub.title, err, wait // 60)
            state.update(error=str(err)[:200], errors_in_row=n, wait_until=now + wait, failed=now,
                         rate_limited=False)
        await self.hass.async_add_executor_job(self.store.set_state, sid, state)
        self.states[sid] = state

    def _store_raws(self, sid: str, provider_cls, raws) -> int:
        n = 0
        for raw in raws:
            try:
                receipt = provider_cls.parse(raw.content, raw.receipt_id)
            except Exception:  # noqa: BLE001 - keep the raw answer, parse again after an update
                _LOGGER.warning("%s: a receipt could not be read – kept for a later version", provider_cls.name)
                self.store.save_raw(sid, raw.receipt_id, raw.content, raw.suffix + ".unparsed")
                continue
            self.store.save_raw(sid, receipt.receipt_id, raw.content, raw.suffix)
            self.store.save_receipt(sid, receipt)
            self.logos.remember(provider_cls.chain, receipt.logo_url)
            n += 1
            if receipt.check != "ok":
                _LOGGER.info("%s: receipt does not add up (%s)", provider_cls.name, receipt.check)
        return n

    # ---- analysis ---------------------------------------------------------------------------------------

    async def _analyse(self, month: str | None = None, person: str | None = None) -> dict:
        accounts = self.accounts()
        for sid in accounts:
            if sid not in self.states:
                self.states[sid] = await self.hass.async_add_executor_job(self.store.state, sid)
        await self.logos.async_refresh()
        lang = self.hass.config.language or "en"
        today = dt_util.now().date()
        logos = await self.hass.async_add_executor_job(self.logos.urls)

        def run() -> dict:
            return analyse(self.store.receipts(accounts), accounts, self.store.assignments(), today, lang,
                           month=month, person=person, logos=logos)

        data = await self.hass.async_add_executor_job(run)
        if month is None and person is None:
            self.last_dates = await self.hass.async_add_executor_job(self.store.last_dates)
            data["accounts"] = {sid: self.account_summary(sid) for sid in accounts}
        return data

    async def async_details(self, month: str | None, person: str | None) -> dict:
        return await self._analyse(month, person)

    def account_summary(self, sid: str) -> dict:
        st = self.states.get(sid, {})
        sub = self.config_entry.subentries[sid]
        return {"title": sub.title, "provider": sub.data[CONF_PROVIDER], "person": sub.data[CONF_PERSON],
                "status": self.account_status(sid), "fetched": st.get("fetched"), "error": st.get("error"),
                "last_purchase": self.last_dates.get(sid),
                "coupons": len((st.get("coupons") or {}).get("active", [])) if st.get("coupons") else None}

    def account_status(self, sid: str) -> str:
        st = self.states.get(sid, {})
        if st.get("login_required"):
            return "login_required"
        if st.get("rate_limited") and time.time() < st.get("wait_until", 0):
            return "waiting"
        if st.get("error"):
            return "error"
        return "ok" if st.get("ok") else "waiting"

    def next_fetch(self, sid: str) -> float | None:
        st = self.states.get(sid, {})
        due = st.get("fetched", 0) + FETCH_INTERVAL.total_seconds()
        return max(due, st.get("wait_until", 0)) if st else None

