"""Set-up in the UI.

* Main entry "Einkauf" = one household (no input).
* One **config subentry per account**: retailer + person name (+ country). Several Lidl Plus or EDEKA accounts
  of different people are possible ("Lidl Plus · Anna", "Lidl Plus · Ben").
* Login: the flow builds the retailer's login link (PKCE). The user logs in there; at the end the browser is
  sent to the app address (``com.lidlplus.app://callback?code=…``). The user pastes that address (or only the
  code); the flow exchanges it for durable credentials and checks them right away.
* Re-login: "Reconfigure" on the account, or the repair issue raised when a login stops working.
"""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .const import CONF_COUNTRY, CONF_PASTED, CONF_PERSON, CONF_PROVIDER, DOMAIN, SUBENTRY_ACCOUNT
from .providers import PROVIDERS
from .providers.base import LoginError, LoginStart, ProviderError

_LOGGER = logging.getLogger(__name__)


def account_title(provider: str, person: str) -> str:
    return f"{PROVIDERS[provider].name} · {person}"


def account_unique_id(provider: str, person: str) -> str:
    return f"{provider}:{person.strip().casefold()}"


class LoginSteps:
    """Login form shared by the account flow, its reconfigure step and the repair flow."""

    hass: Any
    _provider: str
    _country: str
    _login: LoginStart | None = None
    _previous: dict | None = None

    def _login_placeholders(self) -> dict[str, str]:
        assert self._login is not None
        return {"provider": PROVIDERS[self._provider].name, "url": self._login.url,
                "redirect": self._login.redirect_prefix}

    async def _login_submit(self, user_input: dict | None) -> tuple[dict | None, dict[str, str]]:
        """Returns (account data, errors). Account data is None while the form has to be shown (again)."""
        if self._login is None or user_input is None:
            self._login = PROVIDERS[self._provider].start_login(self._country)
            return None, {}
        provider = PROVIDERS[self._provider]
        session = async_get_clientsession(self.hass)
        try:
            data = await provider.finish_login(session, self._login, user_input[CONF_PASTED], self._country,
                                               self._previous)
            checked: dict = {}

            async def keep(new: dict) -> None:
                checked.update(new)

            account = provider(session, data, keep)
            await account.verify()
            data = {**data, **checked}
        except LoginError as err:
            # a code works only once – the next try needs a fresh login link
            self._login = provider.start_login(self._country)
            return None, {"base": f"login_{err}" if str(err) in ("empty", "no_code", "refused", "device_refused")
                          else "login_refused"}
        except ProviderError as err:
            _LOGGER.debug("%s login check failed: %s", provider.name, err)
            self._login = provider.start_login(self._country)
            return None, {"base": "cannot_connect"}
        return data, {}

    @staticmethod
    def _login_schema() -> vol.Schema:
        return vol.Schema({vol.Required(CONF_PASTED): TextSelector(TextSelectorConfig(multiline=False))})


class EinkaufConfigFlow(ConfigFlow, domain=DOMAIN):
    """The household entry."""

    VERSION = 2

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_ACCOUNT: AccountFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Einkauf", data={})
        return self.async_show_form(step_id="user")


class AccountFlow(ConfigSubentryFlow, LoginSteps):
    """Add an account: retailer → person → (country) → login."""

    _person: str = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._provider = user_input[CONF_PROVIDER]
            self._person = " ".join(user_input[CONF_PERSON].split())
            unique = account_unique_id(self._provider, self._person)
            if not self._person:
                errors[CONF_PERSON] = "person_missing"
            elif any(s.unique_id == unique for s in self._get_entry().subentries.values()):
                return self.async_abort(reason="already_configured")
            else:
                countries = PROVIDERS[self._provider].countries
                if len(countries) == 1:
                    self._country = countries[0]
                    return await self.async_step_login()
                return await self.async_step_country()
        options = [SelectOptionDict(value=k, label=p.name) for k, p in PROVIDERS.items()]
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_PROVIDER): SelectSelector(SelectSelectorConfig(
                    options=options, mode=SelectSelectorMode.LIST)),
                vol.Required(CONF_PERSON): TextSelector(),
            }),
            errors=errors,
        )

    async def async_step_country(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        countries = PROVIDERS[self._provider].countries
        if user_input is not None:
            self._country = user_input[CONF_COUNTRY].upper()
            return await self.async_step_login()
        default = self.hass.config.country if self.hass.config.country in countries else countries[0]
        # translation keys must be lower case → "de" in the form, "DE" everywhere else
        return self.async_show_form(
            step_id="country",
            data_schema=vol.Schema({vol.Required(CONF_COUNTRY, default=default.lower()): SelectSelector(
                SelectSelectorConfig(options=[c.lower() for c in countries], mode=SelectSelectorMode.DROPDOWN,
                                     translation_key="country"))}),
            description_placeholders={"provider": PROVIDERS[self._provider].name},
        )

    async def async_step_login(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        data, errors = await self._login_submit(user_input)
        if data is not None:
            entry_data = {CONF_PROVIDER: self._provider, CONF_PERSON: self._person, **data}
            if self.source == "reconfigure":
                return self.async_update_and_abort(self._get_entry(), self._get_reconfigure_subentry(),
                                                   data=entry_data)
            return self.async_create_entry(title=account_title(self._provider, self._person), data=entry_data,
                                           unique_id=account_unique_id(self._provider, self._person))
        return self.async_show_form(step_id=f"login_{self._provider}", data_schema=self._login_schema(),
                                    errors=errors, description_placeholders=self._login_placeholders(),
                                    last_step=True)

    # one step id per provider, so that each gets its own instructions in the translations
    async def async_step_login_lidl_plus(self, user_input=None) -> SubentryFlowResult:
        return await self.async_step_login(user_input)

    async def async_step_login_edeka(self, user_input=None) -> SubentryFlowResult:
        return await self.async_step_login(user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Log in again (new password, expired login) – keeps all receipts of the account."""
        sub = self._get_reconfigure_subentry()
        self._provider = sub.data[CONF_PROVIDER]
        self._person = sub.data[CONF_PERSON]
        self._country = sub.data.get(CONF_COUNTRY, PROVIDERS[self._provider].countries[0])
        self._previous = dict(sub.data)
        self._login = None
        return await self.async_step_login()
