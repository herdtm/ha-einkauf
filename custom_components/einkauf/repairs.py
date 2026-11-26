"""Repair issue "login required" → log in again right from the repair dialog."""
from __future__ import annotations

from typing import Any

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .config_flow import LoginSteps
from .const import CONF_COUNTRY, CONF_PROVIDER, DOMAIN
from .providers import PROVIDERS


class LoginRepairFlow(RepairsFlow, LoginSteps):
    def __init__(self, subentry_id: str) -> None:
        self._sid = subentry_id

    def _entry_and_sub(self):
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if self._sid in entry.subentries:
                return entry, entry.subentries[self._sid]
        return None, None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entry, sub = self._entry_and_sub()
        if sub is None:
            return self.async_abort(reason="account_removed")
        self._provider = sub.data[CONF_PROVIDER]
        self._country = sub.data.get(CONF_COUNTRY, PROVIDERS[self._provider].countries[0])
        self._previous = dict(sub.data)
        self._login = None
        return await self.async_step_login()

    async def async_step_login(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entry, sub = self._entry_and_sub()
        if sub is None:
            return self.async_abort(reason="account_removed")
        data, errors = await self._login_submit(user_input)
        if data is not None:
            self.hass.config_entries.async_update_subentry(entry, sub, data={**sub.data, **data})
            ir.async_delete_issue(self.hass, DOMAIN, f"login_{self._sid}")
            if getattr(entry, "runtime_data", None) is not None:
                self.hass.async_create_task(entry.runtime_data.async_fetch_now())
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="login", data_schema=self._login_schema(), errors=errors,
                                    description_placeholders={**self._login_placeholders(), "account": sub.title})


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None) -> RepairsFlow:
    return LoginRepairFlow((data or {})["subentry_id"])
