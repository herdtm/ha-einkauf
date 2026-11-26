"""EDEKA – digital receipts through the (unofficial) API of the EDEKA app. Germany only.

Login: Keycloak realm ``b2c`` at login.edeka, client ``edeka-app``, PKCE, password-less: EDEKA sends an e-mail
with a link (or shows a code). The browser ends at ``edeka://main/auth/redirect?code=…`` – that address is
pasted into Home Assistant.

Afterwards the app talks SOAP to the till-system vendor (www.myvaluephone.com):
(1) register an anonymous device → temporary credentials, (2) log in with the browser token → durable
credentials, (3) check them, (4) "notifyPostLogin" (check-in). The device (IMEI, model) is stored and reused on
a re-login so that no additional devices pile up on the account. Error 10920 means the app version sent here
is too old → raise APP_VERSION/SDK_VERSION. HTTP 429 comes with Retry-After (about 7 min after ~20 receipts).

Own code written from the protocol description in github.com/ByteSizedMarius/edekompile (no code copied –
that project has no license).

The durable credentials are the app's credentials. Users should not have payment set up in the EDEKA app.
"""
from __future__ import annotations

import asyncio
import logging
import random
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import ClassVar
from xml.sax.saxutils import escape

import aiohttp

from ...models import Receipt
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

AUTHORIZE = "https://login.edeka/auth/realms/b2c/protocol/openid-connect/auth"
TOKEN = "https://login.edeka/auth/realms/b2c/protocol/openid-connect/token"
CLIENT_ID = "edeka-app"
REDIRECT = "edeka://main/auth/redirect"
SCOPE = "profile email offline_access"
SOAP = "https://www.myvaluephone.com/vpserver/ws/mobile/"
APP_VERSION = "5.10.1"
SDK_VERSION = "6.93.0"
PLATFORM_VERSION = "37"
TIMEOUT = aiohttp.ClientTimeout(total=30)
DEVICES = [("Samsung", "SM-S911B"), ("Samsung", "SM-S918B"), ("Google", "Pixel 8"), ("Google", "Pixel 8 Pro"),
           ("Google", "Pixel 7a"), ("OnePlus", "HD1925"), ("Xiaomi", "2201123G")]
ENVELOPE = ('<v:Envelope xmlns:i="http://www.w3.org/2001/XMLSchema-instance" '
            'xmlns:d="http://www.w3.org/2001/XMLSchema" xmlns:c="http://schemas.xmlsoap.org/soap/encoding/" '
            'xmlns:v="http://schemas.xmlsoap.org/soap/envelope/"><v:Header/><v:Body>{}</v:Body></v:Envelope>')
PAGE = 50


class SoapError(ProviderError):
    pass


def _x(value) -> str:
    return escape(str(value))


def new_imei() -> str:
    digits = [random.randint(0, 9) for _ in range(14)]
    total = 0
    for i in range(13, -1, -1):
        d = digits[i] * 2 if i % 2 == 1 else digits[i]
        total += d - 9 if d > 9 else d
    return "".join(map(str, digits)) + str((10 - total % 10) % 10)


def new_device() -> dict:
    maker, model = random.choice(DEVICES)
    return {"imei": new_imei(), "maker": maker, "model": model}


def _registration(d: dict) -> str:
    return (f"<mobileApplication>OVERALLKBP</mobileApplication><brand>EDEKA</brand>"
            f"<applicationVersion>{APP_VERSION}</applicationVersion><platform>ANDROID</platform>"
            f"<platformVersion>{PLATFORM_VERSION}</platformVersion><imei>{_x(d['imei'])}</imei>"
            f"<serialNumber>{_x(d['imei'])}</serialNumber><manufacturer>{_x(d['maker'])}</manufacturer>"
            f"<model>{_x(d['model'])}</model><countryAlpha2>DE</countryAlpha2><languageAlpha2>de</languageAlpha2>")


def _context() -> str:
    return "<mobileContext><countryAlpha2>DE</countryAlpha2><languageAlpha2>de</languageAlpha2></mobileContext>"


async def soap(session: aiohttp.ClientSession, service: str, action: str, body: str,
               credentials: dict | None = None) -> tuple[ET.Element, bytes]:
    headers = {
        "User-Agent": f"kSOAP/2.0; {PLATFORM_VERSION}; EDEKA; {APP_VERSION}",
        "SOAPAction": action,
        "Content-Type": "text/xml; charset=UTF-8",
        "X-VPVersion": f"App version : {APP_VERSION} SDK version : {SDK_VERSION}",
        "X-Application-Type": "OVERALLKBP",
    }
    auth = aiohttp.BasicAuth(credentials["username"], credentials["password"]) if credentials else None
    try:
        async with session.post(SOAP + service, data=ENVELOPE.format(body).encode(), headers=headers, auth=auth,
                                timeout=TIMEOUT) as r:
            content = await r.read()
            if r.status == 429:
                after = r.headers.get("Retry-After", "")
                raise RateLimited(f"EDEKA: HTTP 429 ({action})", float(after) + 5 if after.isdigit() else 120)
            status = r.status
    except (TimeoutError, aiohttp.ClientError) as err:
        raise ProviderError(f"{type(err).__name__} ({action})") from err
    try:
        root = ET.fromstring(content)
    except ET.ParseError as err:
        raise SoapError(f"{action}: HTTP {status}") from err
    fault = parser.find(root, "Fault")
    if fault is not None:
        raise SoapError(f"{action}: {parser.text(fault, 'faultcode')} {parser.text(fault, 'faultstring')[:120]}")
    if status != 200:
        raise SoapError(f"{action}: HTTP {status}")
    return root, content


async def check_in(session: aiohttp.ClientSession, credentials: dict) -> None:
    """Validate the durable credentials and check in like the app does on start."""
    await soap(session, "OpenMobileDeviceRegistrationManager", "checkMobileApplicationRegistrationLogin",
               '<n0:checkMobileApplicationRegistrationLogin '
               'xmlns:n0="http://registration.open.mobile.server.valuephone.com/">'
               f"<registrationUsername>{_x(credentials['username'])}</registrationUsername>"
               f"<registrationPassword>{_x(credentials['password'])}</registrationPassword>"
               "</n0:checkMobileApplicationRegistrationLogin>", credentials)
    await soap(session, "MobileUserManager", "notifyPostLogin",
               '<n0:notifyPostLogin xmlns:n0="http://user.server.valuephone.com/"><countryAlpha2>DE</countryAlpha2>'
               f"<languageAlpha2>de</languageAlpha2><currentApplicationVersion>{APP_VERSION}"
               "</currentApplicationVersion><currentPlatform>ANDROID</currentPlatform>"
               f"<currentPlatformVersion>{PLATFORM_VERSION}</currentPlatformVersion></n0:notifyPostLogin>",
               credentials)


class Edeka(Provider):
    key: ClassVar[str] = "edeka"
    name: ClassVar[str] = "EDEKA"
    chain: ClassVar[str] = "Edeka"
    color: ClassVar[str] = "#e0a800"
    countries: ClassVar[tuple[str, ...]] = ("DE",)
    raw_suffix: ClassVar[str] = ".xml"
    pause: ClassVar[float] = 3.0  # at 1.5 s EDEKA answered HTTP 429 after ~20 receipts

    @classmethod
    def start_login(cls, country: str) -> LoginStart:
        return oauth_login_url(AUTHORIZE, CLIENT_ID, REDIRECT, SCOPE)

    @classmethod
    async def finish_login(cls, session, start, pasted, country, previous=None) -> dict:
        code = code_from_paste(pasted, start.redirect_prefix)
        async with session.post(TOKEN, timeout=TIMEOUT, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "code_verifier": start.state["verifier"], "client_id": CLIENT_ID,
        }) as r:
            answer = await r.json(content_type=None)
        access = answer.get("access_token")
        if not access:
            raise LoginError("refused")
        # The browser token is valid for minutes only → turn it into durable app credentials right away.
        device = (previous or {}).get("device") or new_device()
        root, _ = await soap(session, "OpenMobileDeviceRegistrationManager", "registerMobileApplicationForAnonymousUser",
                             '<n0:registerMobileApplicationForAnonymousUser '
                             'xmlns:n0="http://registration.open.mobile.server.valuephone.com/"><registrationRequest>'
                             f"{_registration(device)}</registrationRequest>"
                             "</n0:registerMobileApplicationForAnonymousUser>")
        temporary = {"username": parser.text(root, "username"), "password": parser.text(root, "password")}
        if not temporary["username"]:
            raise LoginError("device_refused")
        root, _ = await soap(session, "MobileSSOServiceManager", "login",
                             '<n0:login xmlns:n0="http://sso.mobile.vpserverapp.valuephone.com/"><mobileSSOContext>'
                             f"<brandId>EDEKA</brandId><accessToken>{_x(access)}</accessToken>"
                             "</mobileSSOContext><mobileDeviceRegistrationRequest><brand>EDEKA</brand>"
                             f"<countryAlpha2>DE</countryAlpha2><phoneName>{_x(device['model'])}</phoneName>"
                             f"<serialNumber>{_x(device['imei'])}</serialNumber></mobileDeviceRegistrationRequest>"
                             f"<mobileApplicationRegistrationRequest>{_registration(device)}"
                             "</mobileApplicationRegistrationRequest></n0:login>", temporary)
        credentials = {"username": parser.text(root, "username"), "password": parser.text(root, "password")}
        if not credentials["username"]:
            raise LoginError("refused")
        await check_in(session, credentials)
        return {"country": "DE", "device": device, "credentials": credentials,
                "logged_in": datetime.now(UTC).isoformat(timespec="seconds")}

    async def verify(self) -> None:
        credentials = self.data.get("credentials")
        if not credentials:
            raise AuthError("no credentials")
        await soap(self._session, "MobileReceiptServiceManager", "getAllReceiptsByApp",
                   '<n0:getAllReceiptsByApp xmlns:n0="http://receipt.mobile.server.valuephone.com/">'
                   f"{_context()}<limit>1</limit><offset>0</offset></n0:getAllReceiptsByApp>", credentials)

    async def fetch_new(self, known_ids: set[str]) -> list[RawReceipt]:
        credentials = self.data.get("credentials")
        if not credentials:
            raise AuthError("no credentials")
        try:
            await check_in(self._session, credentials)
        except SoapError as err:
            raise AuthError(str(err)) from err
        new, offset = [], 0
        while True:
            root, _ = await soap(self._session, "MobileReceiptServiceManager", "getAllReceiptsByApp",
                                 '<n0:getAllReceiptsByApp xmlns:n0="http://receipt.mobile.server.valuephone.com/">'
                                 f"{_context()}<limit>{PAGE}</limit><offset>{offset}</offset></n0:getAllReceiptsByApp>",
                                 credentials)
            receipts = [k for k in root.iter() if parser._local(k.tag) == "receipt"]
            fresh = [i for i in (parser.text(b, "id") for b in receipts) if i and i not in known_ids]
            new += fresh
            if len(receipts) < PAGE or not fresh:
                break
            offset += PAGE
            await asyncio.sleep(self.pause)
        raws: list[RawReceipt] = []
        for receipt_id in new:
            await asyncio.sleep(self.pause)
            try:
                _, content = await soap(self._session, "MobileReceiptServiceManager", "getFormattedReceipt",
                                        '<n0:getFormattedReceipt xmlns:n0="http://receipt.mobile.server.valuephone.com/">'
                                        f"{_context()}<receiptId>{int(receipt_id)}</receiptId></n0:getFormattedReceipt>",
                                        credentials)
            except RateLimited:
                if raws:
                    _LOGGER.debug("EDEKA rate limit after %d receipts – the rest comes next time", len(raws))
                    break
                raise
            except ProviderError as err:
                _LOGGER.warning("EDEKA receipt skipped: %s", err)
                continue
            raws.append(RawReceipt(receipt_id, content, self.raw_suffix))
        return raws

    @staticmethod
    def parse(raw: bytes, receipt_id: str) -> Receipt:
        return parser.parse(raw, receipt_id)
