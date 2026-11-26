"""Interface every retailer ("provider") implements.

A provider knows three things:

1. **Login** – how to turn what the user pastes after logging in on the retailer's website into durable
   account data (`start_login` → user logs in → `finish_login`). Account data is stored by Home Assistant in
   the config subentry, never in a file.
2. **Fetching** – how to list receipts and download the raw response of new ones (`fetch_new`). Raw responses
   are kept so receipts can be re-parsed when the parser improves.
3. **Parsing** – how to turn one raw response into a `Receipt` (`parse`, pure function, unit-tested with
   synthetic receipts).

Optional: coupons (`activate_coupons`).

Account data may change while fetching (Lidl rotates its refresh token on every use). Providers then call
`self._save(new_data)` immediately; the integration persists it before anything else happens.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import ClassVar
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp

from ..models import CouponResult, Receipt


class ProviderError(Exception):
    """Temporary problem talking to the retailer (network, unexpected answer)."""


class AuthError(ProviderError):
    """The stored login is no longer accepted – the user has to log in again."""


class RateLimited(ProviderError):
    """The retailer asks us to slow down. `retry_after` in seconds."""

    def __init__(self, message: str, retry_after: float) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LoginError(ProviderError):
    """The pasted address/code could not be used."""


@dataclass
class LoginStart:
    """What the config flow shows the user, plus the secret state needed to finish (kept in the flow only)."""

    url: str
    redirect_prefix: str
    state: dict = field(default_factory=dict)


@dataclass
class RawReceipt:
    receipt_id: str
    content: bytes
    suffix: str  # ".json" / ".xml"


SaveCallback = Callable[[dict], Awaitable[None]]


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def oauth_login_url(authorize: str, client_id: str, redirect: str, scope: str, extra: dict | None = None) -> LoginStart:
    verifier, challenge = pkce_pair()
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect,
        "scope": scope,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "state": secrets.token_urlsafe(18),
        "nonce": secrets.token_urlsafe(18),
        **(extra or {}),
    }
    return LoginStart(url=f"{authorize}?{urlencode(params)}", redirect_prefix=redirect, state={"verifier": verifier})


def code_from_paste(pasted: str, redirect_prefix: str) -> str:
    """Accept the full redirect address (`scheme://…?code=…&state=…`) or only the code."""
    text = (pasted or "").strip().strip('"').strip("'")
    if not text:
        raise LoginError("empty")
    if "code=" in text:
        start = text.find(redirect_prefix) if redirect_prefix in text else 0
        query = urlparse(text[start:]).query or text.split("?", 1)[-1]
        code = (parse_qs(query).get("code") or [""])[0]
        if code:
            return code
        raise LoginError("no_code")
    if " " in text or "://" in text:
        raise LoginError("no_code")
    return text


class Provider(ABC):
    """Base class. One instance per account, created by the coordinator for each fetch."""

    key: ClassVar[str]                 # stable id, stored with every receipt ("lidl_plus")
    name: ClassVar[str]                # display name ("Lidl Plus")
    chain: ClassVar[str]               # store chain shown in the card ("Lidl")
    color: ClassVar[str]               # fallback color when no logo is available
    countries: ClassVar[tuple[str, ...]] = ("DE",)
    supports_coupons: ClassVar[bool] = False
    raw_suffix: ClassVar[str] = ".json"
    # Seconds between two receipt downloads – be gentle with unofficial APIs.
    pause: ClassVar[float] = 0.6

    def __init__(self, session: aiohttp.ClientSession, data: dict, save: SaveCallback) -> None:
        self._session = session
        self.data = dict(data)
        self._save_cb = save

    async def _save(self, data: dict) -> None:
        self.data = dict(data)
        await self._save_cb(self.data)

    # ---- login ------------------------------------------------------------------------------------------

    @classmethod
    @abstractmethod
    def start_login(cls, country: str) -> LoginStart:
        """Build the retailer login URL (PKCE)."""

    @classmethod
    @abstractmethod
    async def finish_login(cls, session: aiohttp.ClientSession, start: LoginStart, pasted: str,
                           country: str, previous: dict | None = None) -> dict:
        """Exchange what the user pasted for durable account data. `previous` = data of a re-login."""

    # ---- data -------------------------------------------------------------------------------------------

    @abstractmethod
    async def verify(self) -> None:
        """Cheap call right after the login to prove the credentials work. Raises AuthError/ProviderError."""

    @abstractmethod
    async def fetch_new(self, known_ids: set[str]) -> list[RawReceipt]:
        """Download receipts not in `known_ids`. May stop early (rate limit) – the rest comes next time."""

    @staticmethod
    @abstractmethod
    def parse(raw: bytes, receipt_id: str) -> Receipt:
        """Turn a raw response into a Receipt. Pure function."""

    async def activate_coupons(self) -> CouponResult:  # pragma: no cover - optional
        raise NotImplementedError
