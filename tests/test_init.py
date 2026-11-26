"""Setup, account flow, legacy import, sensors and services – with synthetic data and fake providers."""
import json
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.einkauf.const import DOMAIN, SUBENTRY_ACCOUNT
from custom_components.einkauf.providers.base import AuthError, RawReceipt

FIXTURES = Path(__file__).parent / "fixtures"


def lidl_raw(receipt_id: str, date: str) -> bytes:
    data = json.loads((FIXTURES / "lidl_plus_html.json").read_text(encoding="utf-8"))
    data["list"]["id"] = data["detail"]["id"] = receipt_id
    data["detail"]["date"] = date
    return json.dumps(data).encode()


async def setup_entry(hass, subentries=(), version=2):
    entry = MockConfigEntry(domain=DOMAIN, title="Einkauf", data={}, version=version,
                            subentries_data=list(subentries))
    entry.add_to_hass(hass)
    with patch("custom_components.einkauf.logos.LogoCache.async_refresh", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def account(person="Anna", provider="lidl_plus", **extra) -> ConfigSubentryData:
    return ConfigSubentryData(data={"provider": provider, "person": person, "country": "DE",
                                    "refresh_token": "test-token", "logged_in": "2026-01-01T00:00:00+00:00", **extra},
                              subentry_type=SUBENTRY_ACCOUNT, title=f"Lidl Plus · {person}",
                              unique_id=f"{provider}:{person.lower()}")


async def test_household_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_add_account_flow(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, SUBENTRY_ACCOUNT),
                                                             context={"source": "user"})
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"provider": "lidl_plus", "person": "  Ben "})
    assert result["step_id"] == "country"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"country": "at"})
    assert result["step_id"] == "login_lidl_plus"
    assert "accounts.lidl.com" in result["description_placeholders"]["url"]
    with patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.finish_login",
               AsyncMock(return_value={"country": "AT", "refresh_token": "t1", "logged_in": "x"})), \
         patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.verify", AsyncMock()):
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"pasted": "com.lidlplus.app://callback?code=abc"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Lidl Plus · Ben"
    sub = next(iter(entry.subentries.values()))
    assert sub.data["country"] == "AT" and sub.data["person"] == "Ben"
    # same person + retailer again → abort
    result = await hass.config_entries.subentries.async_init((entry.entry_id, SUBENTRY_ACCOUNT),
                                                             context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"provider": "lidl_plus", "person": "ben"})
    assert result["type"] is FlowResultType.ABORT


async def test_login_error_shows_new_link(hass: HomeAssistant):
    entry = await setup_entry(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, SUBENTRY_ACCOUNT),
                                                             context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"provider": "edeka", "person": "Anna"})
    assert result["step_id"] == "login_edeka"
    first = result["description_placeholders"]["url"]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"pasted": "no code in here"})
    assert result["errors"] == {"base": "login_no_code"}
    assert result["description_placeholders"]["url"] != first


async def test_fetch_sensors_and_services(hass: HomeAssistant):
    raws = [RawReceipt("R1", lidl_raw("R1", "2026-03-14T10:15:00"), ".json"),
            RawReceipt("R2", lidl_raw("R2", "2026-02-10T09:00:00"), ".json")]
    with patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.fetch_new", AsyncMock(return_value=raws)), \
         patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.activate_coupons",
               AsyncMock(return_value=__import__("custom_components.einkauf.models", fromlist=["CouponResult"])
                         .CouponResult(active=["A", "B"]))), \
         patch("custom_components.einkauf.analysis.date") as _:
        entry = await setup_entry(hass, [account()])
        await hass.services.async_call(DOMAIN, "aktualisieren", blocking=True)
        await hass.async_block_till_done()
    c = entry.runtime_data
    assert await hass.async_add_executor_job(c.store.known_ids, next(iter(entry.subentries))) == {"R1", "R2"}
    states = {s.entity_id: s for s in hass.states.async_all("sensor")}
    assert states["sensor.einkauf_coupons"].state == "2"
    assert states["sensor.einkauf_status"].state == "ok"
    assert "sensor.einkauf_anna_lidl_plus_coupons" in states
    assert "sensor.einkauf_anna_lidl_plus_last_purchase" in states
    # month details via service (March 2026: deposits excluded → 7.07 - 1.50 + 0.75)
    resp = await hass.services.async_call(DOMAIN, "details", {"monat": "2026-03"}, blocking=True, return_response=True)
    assert resp["total"] == 6.32
    assert resp["persons"] == ["Anna"]
    assert resp["categories"]
    # the general rules know all synthetic articles (Haferdrink, Joghurt, Bananen, Mineralwasser)
    assert resp["unassigned_items"] == []
    assert {g["code"] for g in resp["groups"] if g["euro"]} == {"me", "og", "gt"}
    # the household's own assignment wins over a rule
    await hass.services.async_call(DOMAIN, "zuordnen", {"provider": "lidl_plus", "key": "9000103", "code": "nf"},
                                   blocking=True)
    resp = await hass.services.async_call(DOMAIN, "details", {"monat": "2026-03"}, blocking=True, return_response=True)
    assert next(g for g in resp["groups"] if g["code"] == "nf")["euro"] == 1.59
    # person filter
    resp = await hass.services.async_call(DOMAIN, "details", {"monat": "2026-03", "person": "Nobody"},
                                          blocking=True, return_response=True)
    assert resp["total"] == 0


async def test_auth_error_raises_repair_issue(hass: HomeAssistant):
    with patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.fetch_new",
               AsyncMock(side_effect=AuthError("refused"))):
        entry = await setup_entry(hass, [account()])
        await hass.services.async_call(DOMAIN, "aktualisieren", blocking=True)
    sid = next(iter(entry.subentries))
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"login_{sid}") is not None
    assert hass.states.get("sensor.einkauf_status").state == "login_required"


async def test_token_rotation_does_not_reload(hass: HomeAssistant):
    async def rotate(self, known):
        await self._save({**self.data, "refresh_token": "rotated"})
        return []

    with patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.fetch_new", rotate), \
         patch("custom_components.einkauf.providers.lidl_plus.LidlPlus.activate_coupons",
               AsyncMock(side_effect=AuthError("x"))):
        entry = await setup_entry(hass, [account()])
        coordinator = entry.runtime_data
        await hass.services.async_call(DOMAIN, "aktualisieren", blocking=True)
        await hass.async_block_till_done()
    assert next(iter(entry.subentries.values())).data["refresh_token"] == "rotated"
    assert entry.runtime_data is coordinator  # not reloaded


async def test_legacy_migration(hass: HomeAssistant, tmp_path):
    base = Path(hass.config.config_dir) / "einkauf_daten"
    (base / "lidl" / "anna").mkdir(parents=True)
    (base / "lidl_anna.json").write_text(json.dumps({"konto": "anna", "land": "DE", "refresh_token": "old"}))
    (base / "lidl" / "anna" / "R9.json").write_bytes(lidl_raw("R9", "2026-03-01T08:00:00"))
    shutil.copy(FIXTURES / "edeka_receipt.xml", base / "x.xml")
    (base / "zuordnung.tsv").write_text("# test\nLidl\t9000101\tme.pfl\tHaferdrink\nEdeka\tX\tbad.code\tX\n")
    entry = await setup_entry(hass, version=1)
    assert entry.version == 2
    sub = next(iter(entry.subentries.values()))
    assert sub.title == "Lidl Plus · Anna" and sub.data["refresh_token"] == "old"
    store = entry.runtime_data.store
    assert await hass.async_add_executor_job(store.known_ids, sub.subentry_id) == {"R9"}
    assert await hass.async_add_executor_job(store.assignments) == {("lidl_plus", "9000101"): "me.pfl"}
    assert hass.states.get("sensor.einkauf_month") is not None



async def test_existing_entity_ids_are_kept(hass: HomeAssistant):
    """Entity ids of the first version (German names) survive the update: same unique ids."""
    from homeassistant.helpers import entity_registry as er
    entry = MockConfigEntry(domain=DOMAIN, title="Einkauf", data={}, version=2)
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    for key, object_id in (("monat", "einkauf_monat"), ("jahr", "einkauf_jahr"),
                           ("lidl_coupons", "einkauf_lidl_coupons"), ("status", "einkauf_status")):
        reg.async_get_or_create("sensor", DOMAIN, f"{entry.entry_id}_{key}", suggested_object_id=object_id,
                                config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for object_id in ("einkauf_monat", "einkauf_jahr", "einkauf_lidl_coupons", "einkauf_status"):
        assert hass.states.get(f"sensor.{object_id}") is not None, object_id
    assert hass.states.get("sensor.einkauf_month") is None
