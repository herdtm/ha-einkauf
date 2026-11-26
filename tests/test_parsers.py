"""Parser tests with synthetic receipts (tests/fixtures – invented articles, stores and numbers)."""
from datetime import UTC
from pathlib import Path

import pytest

from custom_components.einkauf.providers import PROVIDERS
from custom_components.einkauf.providers.base import LoginError, code_from_paste
from custom_components.einkauf.providers.edeka import parser as edeka
from custom_components.einkauf.providers.lidl_plus import coupon_skipped, coupon_valid
from custom_components.einkauf.providers.lidl_plus import parser as lidl

FIXTURES = Path(__file__).parent / "fixtures"


def test_lidl_html_receipt_adds_up():
    r = lidl.parse((FIXTURES / "lidl_plus_html.json").read_bytes(), "x")
    assert r.provider == "lidl_plus"
    assert r.receipt_id == "T-0001"
    assert r.date == "2026-03-14T10:15:00"
    assert r.total == 7.07
    assert r.check == "ok"
    assert r.saved == 0.56
    assert r.store_name == "Lidl Musterstadt"
    assert r.unknown_lines == []
    by_name = {i.name: i for i in r.items}
    # "Preisvorteil" without a class reduces the item above
    assert by_name["Haferdrink Barista"].discount == -0.20
    assert by_name["Haferdrink Barista"].net == 0.99
    # class="discount" (Lidl Plus) reduces the item above
    assert by_name["Joghurt Natur 3,5%"].discount == -0.36
    assert by_name["Joghurt Natur 3,5%"].quantity == 4
    # weight line with the same article id is folded into the article
    bananas = by_name["Bananen"]
    assert bananas.weighed and bananas.quantity == pytest.approx(1.234)
    assert len([i for i in r.items if i.key == "9000103"]) == 1
    # deposit and returned bottles
    deposits = [i for i in r.items if i.kind == "deposit"]
    assert [d.amount for d in deposits] == [1.50, -0.75]
    assert deposits[1].name == "Pfandrückgabe" and deposits[1].quantity == 3


def test_lidl_native_receipt_adds_up():
    r = lidl.parse((FIXTURES / "lidl_plus_native.json").read_bytes(), "x")
    assert r.check == "ok"
    assert r.items[0].key == "4000000000017"
    assert r.items[0].discount == -0.20
    assert r.items[1].kind == "deposit" and r.items[1].amount == 0.50
    assert r.date == "2022-05-02T18:00:00"


def test_lidl_legacy_raw_format():
    """Raw files of the pre-release version use the key 'liste' instead of 'list'."""
    raw = (FIXTURES / "lidl_plus_native.json").read_text(encoding="utf-8").replace('"list"', '"liste"', 1)
    assert lidl.parse(raw.encode(), "x").total == 3.53


def test_edeka_receipt_adds_up():
    r = edeka.parse((FIXTURES / "edeka_receipt.xml").read_bytes(), "x")
    assert r.provider == "edeka"
    assert r.receipt_id == "100000001"
    assert r.date == "2026-03-14T17:53:29"
    assert r.total == 6.47
    assert r.check == "ok"
    assert r.store_name == "EDEKA Beispielmarkt Musterhausen"
    assert r.unknown_lines == []
    noodles = next(i for i in r.items if i.name == "NUDELN SPIRELLI")
    assert noodles.quantity == 2 and noodles.unit_price == 1.09 and noodles.discount == -0.30
    tomatoes = next(i for i in r.items if i.name == "TOMATEN RISPEN")
    assert tomatoes.weighed and tomatoes.quantity == pytest.approx(0.452)
    assert [i.kind for i in r.items if i.name.startswith(("PFAND", "LEERGUT"))] == ["deposit", "deposit"]
    assert r.logo_url == "edeka-image:12345"


def test_mismatch_is_reported():
    raw = (FIXTURES / "edeka_receipt.xml").read_text(encoding="utf-8").replace("<rightSide>1,49 A", "<rightSide>1,59 A")
    assert edeka.parse(raw.encode(), "x").check.startswith("mismatch")


@pytest.mark.parametrize(("pasted", "code"), [
    ("com.lidlplus.app://callback?code=ABC123&scope=openid&state=xyz", "ABC123"),
    ("  com.lidlplus.app://callback?state=1&code=ABC123  ", "ABC123"),
    ("ABC123", "ABC123"),
    ('"edeka://main/auth/redirect?session_state=s&code=c0de.1"', "c0de.1"),
])
def test_code_from_paste(pasted, code):
    prefix = "edeka://main/auth/redirect" if "edeka" in pasted else "com.lidlplus.app://callback"
    assert code_from_paste(pasted, prefix) == code


@pytest.mark.parametrize("pasted", ["", "https://example.com/no-code-here", "some words"])
def test_code_from_paste_rejects(pasted):
    with pytest.raises(LoginError):
        code_from_paste(pasted, "com.lidlplus.app://callback")


def test_login_urls_use_pkce():
    for provider in PROVIDERS.values():
        start = provider.start_login("DE")
        assert "code_challenge_method=S256" in start.url
        assert len(start.state["verifier"]) >= 43


def test_coupon_rules():
    from datetime import datetime
    now = datetime(2026, 3, 14, tzinfo=UTC)
    assert coupon_skipped({"title": "x"}, "OnlineShop")
    assert coupon_skipped({"title": "Neueröffnung"}, "AllStores")
    assert coupon_skipped({"title": "x", "specialPromotion": {"tag": "Meal Deal"}}, "AllStores")
    assert not coupon_skipped({"title": "20 % auf Kaffee"}, "AllStores")
    assert coupon_valid({"startValidityDate": "2026-03-01T00:00:00Z", "endValidityDate": "2026-03-20T00:00:00Z"}, now)
    assert not coupon_valid({"endValidityDate": "2026-03-01T00:00:00Z"}, now)
    assert not coupon_valid({"validity": {"start": "2026-04-01T00:00:00Z"}}, now)
