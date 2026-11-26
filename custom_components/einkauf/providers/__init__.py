"""Registry of all retailers. Adding one = a new sub-package with a `Provider` subclass + one line here."""
from __future__ import annotations

from .base import Provider
from .edeka import Edeka
from .lidl_plus import LidlPlus

PROVIDERS: dict[str, type[Provider]] = {p.key: p for p in (LidlPlus, Edeka)}


def get(key: str) -> type[Provider]:
    return PROVIDERS[key]
