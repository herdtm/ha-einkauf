"""Lidl Plus – digital receipts and coupons through the (unofficial) app API.

Login: OAuth 2 with PKCE as the Lidl Plus app does it (client ``LidlPlusNativeClient``). The user logs in on
accounts.lidl.com with phone number/e-mail, password and an SMS code. At the end the browser is sent to
``com.lidlplus.app://callback?code=…`` – that address (or the code) is pasted into Home Assistant.

Client id, token handling and the coupon calls follow github.com/klassm/homeassistant-lidl-plus (MIT).

Important: Lidl issues a **new refresh token on every use** and the old one stops working. Exactly one program
may use an account; the new token is saved before anything else happens.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from datetime import UTC, datetime
from typing import ClassVar

import aiohttp

from ...models import CouponResult, Receipt
from ..base import (
    AuthError,
    LoginError,
    LoginStart,
    Provider,
    ProviderError,
    RateLimited,
    RawReceipt,
    code_from_paste,
    oauth_login_url,
)
from . import parser

_LOGGER = logging.getLogger(__name__)

AUTHORIZE = "https://accounts.lidl.com/connect/authorize"
TOKEN = "https://accounts.lidl.com/connect/token"
TICKETS = "https://tickets.lidlplus.com/api"
COUPONS = "https://coupons.lidlplus.com/app/api"
CLIENT_ID = "LidlPlusNativeClient"
CLIENT_SECRET = "secret"  # fixed value of the app, not a real secret
REDIRECT = "com.lidlplus.app://callback"
SCOPE = "openid profile offline_access lpprofile lpapis"
APP_VERSION = "14.21.2"
USER_AGENT = ("Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/133.0.6943.89 Mobile Safari/537.36")
TIMEOUT = aiohttp.ClientTimeout(total=30)

# Lidl Plus countries → language used for the login page and receipts.
LANGUAGES = {
    "DE": "de-DE", "AT": "de-AT", "CH": "de-CH", "BE": "nl-BE", "NL": "nl-NL", "LU": "fr-LU", "FR": "fr-FR",
    "ES": "es-ES", "PT": "pt-PT", "IT": "it-IT", "PL": "pl-PL", "CZ": "cs-CZ", "SK": "sk-SK", "HU": "hu-HU",
    "SI": "sl-SI", "HR": "hr-HR", "RO": "ro-RO", "BG": "bg-BG", "RS": "sr-RS", "GR": "el-GR", "CY": "el-CY",
    "DK": "da-DK", "SE": "sv-SE", "FI": "fi-FI", "EE": "et-EE", "LV": "lv-LV", "LT": "lt-LT", "IE": "en-IE",
    "GB": "en-GB", "MT": "en-MT",
}

# Coupons the integration never activates (filial specials of other stores, meal deals).
SKIP_TITLES = {"Aktionsrabatt", "Wiedereröffnung", "Neueröffnung"}
SKIP_SECTIONS = {"OnlineShop"}


def _basic() -> str:
    return "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()


def _headers(country: str) -> dict:
    return {"App-Version": APP_VERSION, "Operating-System": "iOS", "App": "com.lidl.eci.lidl.plus",
            "Accept-Language": country, "Country": country, "User-Agent": USER_AGENT}


def _when(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None
    except ValueError:
        return None


def coupon_valid(c: dict, now: datetime) -> bool:
    for start, end in ((c.get("startValidityDate"), c.get("endValidityDate")),
                       ((c.get("validity") or {}).get("start"), (c.get("validity") or {}).get("end"))):
        s, e = _when(start), _when(end)
        if (e and e < now) or (s and s > now):
            return False
    return True


def coupon_title(c: dict) -> str:
    return f"{(c.get('discount') or {}).get('title', '')} {c.get('title', '')}".strip()


def coupon_skipped(c: dict, section: str | None) -> bool:
    special = c.get("specialPromotion")
    tag = special.get("tag", "") if isinstance(special, dict) else ""
    return (section in SKIP_SECTIONS or bool(c.get("isOnlineShop")) or c.get("title") in SKIP_TITLES
            or tag == "Meal Deal")


class LidlPlus(Provider):
    key: ClassVar[str] = "lidl_plus"
    name: ClassVar[str] = "Lidl Plus"
    chain: ClassVar[str] = "Lidl"
    color: ClassVar[str] = "#0050aa"
    countries: ClassVar[tuple[str, ...]] = tuple(LANGUAGES)
    supports_coupons: ClassVar[bool] = True
    raw_suffix: ClassVar[str] = ".json"
    pause: ClassVar[float] = 0.6

    _access: str | None = None
    _expires: float = 0.0

    @property
    def country(self) -> str:
        return self.data.get("country", "DE")

    # ---- login ------------------------------------------------------------------------------------------

    @classmethod
    def start_login(cls, country: str) -> LoginStart:
        return oauth_login_url(AUTHORIZE, CLIENT_ID, REDIRECT, SCOPE,
                               {"Country": country, "language": LANGUAGES.get(country, "de-DE")})

    @classmethod
    async def finish_login(cls, session, start, pasted, country, previous=None) -> dict:
        code = code_from_paste(pasted, start.redirect_prefix)
        async with session.post(TOKEN, timeout=TIMEOUT, headers={"Authorization": _basic()}, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "code_verifier": start.state["verifier"], "client_id": CLIENT_ID,
        }) as r:
            answer = await r.json(content_type=None)
        if not answer.get("refresh_token"):
            _LOGGER.debug("Lidl Plus login refused: %s", answer.get("error"))
            raise LoginError("refused")
        return {"country": country, "refresh_token": answer["refresh_token"],
                "logged_in": datetime.now(UTC).isoformat(timespec="seconds")}

    # ---- token ------------------------------------------------------------------------------------------

    async def _token(self) -> str:
        if self._access and time.monotonic() < self._expires:
            return self._access
        if not self.data.get("refresh_token"):
            raise AuthError("no refresh token")
        try:
            async with self._session.post(TOKEN, timeout=TIMEOUT, headers={"Authorization": _basic()}, data={
                "grant_type": "refresh_token", "refresh_token": self.data["refresh_token"],
            }) as r:
                answer = await r.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError, ValueError) as err:
            raise ProviderError(f"token refresh failed: {type(err).__name__}") from err
        if "error" in answer or not answer.get("access_token"):
            raise AuthError(f"refresh token refused ({answer.get('error', 'no token')})")
        # The old refresh token is invalid from now on – persist the new one first.
        await self._save({**self.data, "refresh_token": answer["refresh_token"],
                          "refreshed": datetime.now(UTC).isoformat(timespec="seconds")})
        self._access = answer["access_token"]
        self._expires = time.monotonic() + max(60, int(answer.get("expires_in", 3600)) - 60)
        return self._access

    async def _request(self, method: str, url: str, **kwargs) -> aiohttp.ClientResponse | dict:
        headers = {**_headers(self.country), "Authorization": f"Bearer {await self._token()}"}
        try:
            async with self._session.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs) as r:
                if r.status == 401:
                    raise AuthError("access token refused")
                if r.status == 429:
                    raise RateLimited("Lidl Plus: HTTP 429", float(r.headers.get("Retry-After", "600") or 600))
                if method == "GET":
                    if r.status >= 400:
                        raise ProviderError(f"HTTP {r.status} for {url.split('/api/')[-1]}")
                    return await r.json(content_type=None)
                return {"status": r.status}
        except (TimeoutError, aiohttp.ClientError) as err:
            raise ProviderError(f"{type(err).__name__} for {url.split('/api/')[-1]}") from err

    # ---- receipts ---------------------------------------------------------------------------------------

    async def verify(self) -> None:
        await self._request("GET", f"{TICKETS}/v2/{self.country}/tickets",
                            params={"pageNumber": 1, "onlyFavorite": "false", "itemId": ""})

    async def fetch_new(self, known_ids: set[str]) -> list[RawReceipt]:
        new, page = [], 1
        while True:
            listing = await self._request("GET", f"{TICKETS}/v2/{self.country}/tickets",
                                          params={"pageNumber": page, "onlyFavorite": "false", "itemId": ""})
            tickets = listing.get("tickets") or []
            fresh = [t for t in tickets if str(t.get("id")) not in known_ids]
            new += fresh
            total, size = listing.get("totalCount", 0), listing.get("size") or len(tickets) or 1
            # newest first: a page without anything new means the rest is known
            if not tickets or not fresh or page * size >= total:
                break
            page += 1
            await asyncio.sleep(self.pause)
        raws = []
        for t in new:
            await asyncio.sleep(self.pause)
            try:
                detail = await self._request("GET", f"{TICKETS}/v3/{self.country}/tickets/{t['id']}")
            except (AuthError, RateLimited):
                raise
            except ProviderError as err:
                _LOGGER.warning("Lidl Plus receipt skipped: %s", err)
                continue
            raws.append(RawReceipt(str(t["id"]), json.dumps({"list": t, "detail": detail}, ensure_ascii=False)
                                   .encode(), self.raw_suffix))
        return raws

    @staticmethod
    def parse(raw: bytes, receipt_id: str) -> Receipt:
        return parser.parse(raw, receipt_id)

    # ---- coupons ----------------------------------------------------------------------------------------

    async def activate_coupons(self) -> CouponResult:
        """Activate every coupon that is valid now, except online-shop and special-store coupons."""
        now = datetime.now(UTC)
        result, seen = CouponResult(), set()
        for path in ("v2/promotionsList", "v1/promotionslist"):
            try:
                data = await self._request("GET", f"{COUPONS}/{path}")
            except (AuthError, RateLimited):
                raise
            except ProviderError as err:
                result.errors.append(f"{path}: {err}")
                continue
            for section in data.get("sections", []):
                for c in section.get("promotions", []) + section.get("coupons", []):
                    if c.get("id") in seen:
                        continue
                    seen.add(c.get("id"))
                    if coupon_skipped(c, section.get("name")) or not coupon_valid(c, now):
                        continue
                    if c.get("isActivated"):
                        result.active.append(coupon_title(c))
                        continue
                    answer = await self._request("POST", f"{COUPONS}/v1/promotions/{c['id']}/activation")
                    if answer["status"] < 400 or answer["status"] == 409:  # 409 = already active
                        result.active.append(coupon_title(c))
                        result.newly_activated.append(coupon_title(c))
                    else:
                        result.errors.append(f"{coupon_title(c)}: HTTP {answer['status']}")
                    await asyncio.sleep(self.pause)
        return result
