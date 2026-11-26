"""Retailer logos for the card – fetched at runtime from the retailer, cached in .storage/einkauf/logos/.

No logo files ship with this repository (trademarks). A logo URL is taken from the retailer's own answer
(Lidl Plus: ``logoUrl`` of a receipt). Only http(s) URLs pointing to an image are downloaded, at most once a
month, max. 512 kB. Without a logo the card shows a neutral icon in the retailer's colour.
"""
from __future__ import annotations

import logging
import re
import time
from pathlib import Path

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import LOGO_URL
from .providers import PROVIDERS
from .store import Store

_LOGGER = logging.getLogger(__name__)
MAX_BYTES = 512 * 1024
MAX_AGE = 30 * 86400
TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}  # no SVG: served on the HA origin


def _slug(chain: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", chain.lower()).strip("-") or "logo"


class LogoCache:
    def __init__(self, hass: HomeAssistant, store: Store) -> None:
        self.hass = hass
        self.store = store
        self.folder: Path = store.logo_dir
        self._sources: dict[str, str] = {}
        self._tried: dict[str, float] = {}

    def remember(self, chain: str, url: str | None) -> None:
        if url and url.startswith(("https://", "http://")):
            self._sources[chain] = url

    def _cached(self) -> dict[str, Path]:
        if not self.folder.exists():
            return {}
        return {p.stem: p for p in self.folder.iterdir() if p.suffix in TYPES.values()}

    def urls(self) -> dict[str, str]:
        """chain → URL served by Home Assistant (with mtime as cache breaker)."""
        cached = self._cached()
        out = {}
        for provider in PROVIDERS.values():
            p = cached.get(_slug(provider.chain))
            if p:
                out[provider.chain] = f"{LOGO_URL}/{p.name}?v={int(p.stat().st_mtime)}"
        return out

    async def async_refresh(self) -> None:
        if not self._sources:
            latest = await self.hass.async_add_executor_job(self._latest_from_store)
            for chain, url in latest.items():
                self.remember(chain, url)
        cached = await self.hass.async_add_executor_job(self._cached)
        session = async_get_clientsession(self.hass)
        for chain, url in self._sources.items():
            path = cached.get(_slug(chain))
            if path and time.time() - path.stat().st_mtime < MAX_AGE:
                continue
            if time.time() - self._tried.get(chain, 0) < 6 * 3600:
                continue
            self._tried[chain] = time.time()
            await self._download(session, chain, url)

    def _latest_from_store(self) -> dict[str, str]:
        out = {}
        for r in self.store.receipts():
            provider = PROVIDERS.get(r.provider)
            if provider and r.logo_url and r.logo_url.startswith("http"):
                out[provider.chain] = r.logo_url  # receipts are sorted oldest first → newest wins
        return out

    async def _download(self, session: aiohttp.ClientSession, chain: str, url: str) -> None:
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as r:
                kind = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if r.status != 200 or kind not in TYPES:
                    _LOGGER.debug("Logo for %s not usable (HTTP %s, %s)", chain, r.status, kind)
                    return
                content = await r.content.read(MAX_BYTES + 1)
        except (TimeoutError, aiohttp.ClientError) as err:
            _LOGGER.debug("Logo for %s not loaded: %s", chain, err)
            return
        if len(content) > MAX_BYTES:
            return
        await self.hass.async_add_executor_job(self._write, chain, TYPES[kind], content)

    def _write(self, chain: str, suffix: str, content: bytes) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for old in self.folder.glob(f"{_slug(chain)}.*"):
            old.unlink(missing_ok=True)
        (self.folder / f"{_slug(chain)}{suffix}").write_bytes(content)
