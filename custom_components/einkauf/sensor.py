"""Sensors.

Household (device "Einkauf"):
* month – spending in the running month (attributes: everything the card needs)
* year – spending this year, with the previous year up to the same month
* coupons – active coupons of all accounts
* status – ok / waiting / error / login_required (worst of all accounts, diagnostic)

Per account (one device per config subentry, e.g. "Einkauf Anna Lidl Plus"):
* status (diagnostic), last purchase, coupons (Lidl Plus only)

Unique ids of the household sensors are "<entry_id>_monat|_jahr|_lidl_coupons|_status" – unchanged since the
first version, so existing entity ids keep working.
"""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_PERSON, CONF_PROVIDER, DOMAIN, VERSION
from .coordinator import EinkaufCoordinator
from .providers import PROVIDERS

# Large attributes are for the card only – keep them out of the recorder.
CARD_ATTRIBUTES = frozenset({"groups", "history", "items", "receipts", "stores", "unassigned_items", "accounts",
                             "chains", "persons"})
STATUS = ["ok", "waiting", "error", "login_required"]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    c: EinkaufCoordinator = entry.runtime_data
    async_add_entities([MonthSensor(c), YearSensor(c), CouponsSensor(c), StatusSensor(c)])
    for sid, sub in c.subentries.items():
        entities = [AccountStatusSensor(c, sid), LastPurchaseSensor(c, sid)]
        if PROVIDERS[sub.data[CONF_PROVIDER]].supports_coupons:
            entities.append(AccountCouponsSensor(c, sid))
        async_add_entities(entities, config_subentry_id=sid)


class _Base(CoordinatorEntity[EinkaufCoordinator], SensorEntity):
    _attr_has_entity_name = True

    @property
    def d(self) -> dict:
        return self.coordinator.data or {}


class _Household(_Base):
    def __init__(self, c: EinkaufCoordinator, key: str, translation_key: str) -> None:
        super().__init__(c)
        entry = c.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = translation_key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name="Einkauf",
                                            entry_type=DeviceEntryType.SERVICE, manufacturer="ha-einkauf",
                                            model="Receipts", sw_version=VERSION)


class MonthSensor(_Household):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cart-outline"
    _unrecorded_attributes = CARD_ATTRIBUTES | {"month", "average", "previous_month", "unassigned", "last_purchase"}

    def __init__(self, c):
        super().__init__(c, "monat", "month")
        self._attr_native_unit_of_measurement = c.hass.config.currency

    @property
    def native_value(self):
        return self.d.get("total")

    @property
    def extra_state_attributes(self):
        keys = ("month", "previous_month", "average", "persons", "chains", "groups", "history", "items", "receipts",
                "stores", "last_purchase", "unassigned", "unassigned_items", "accounts")
        return {k: self.d.get(k) for k in keys} | {"integration": "einkauf"}


class YearSensor(_Household):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cart-variant"

    def __init__(self, c):
        super().__init__(c, "jahr", "year")
        self._attr_native_unit_of_measurement = c.hass.config.currency

    @property
    def native_value(self):
        return self.d.get("year")

    @property
    def extra_state_attributes(self):
        return {"previous_year_to_month": self.d.get("previous_year_to_month"),
                "previous_year": self.d.get("previous_year")}


class CouponsSensor(_Household):
    _attr_icon = "mdi:ticket-percent-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"accounts"})

    def __init__(self, c):
        super().__init__(c, "lidl_coupons", "coupons")

    def _coupons(self) -> dict[str, dict]:
        return {self.coordinator.config_entry.subentries[sid].title: st["coupons"]
                for sid, st in self.coordinator.states.items()
                if st.get("coupons") and sid in self.coordinator.config_entry.subentries}

    @property
    def native_value(self):
        coupons = self._coupons()
        return sum(len(c.get("active", [])) for c in coupons.values()) if coupons else None

    @property
    def extra_state_attributes(self):
        return {"accounts": {title: len(c.get("active", [])) for title, c in self._coupons().items()}}


class StatusSensor(_Household):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:cloud-download-outline"
    _unrecorded_attributes = frozenset({"accounts"})

    def __init__(self, c):
        super().__init__(c, "status", "status")

    @property
    def native_value(self):
        states = [self.coordinator.account_status(sid) for sid in self.coordinator.subentries]
        if not states:
            return "waiting"
        return max(states, key=STATUS.index)

    @property
    def extra_state_attributes(self):
        return {"accounts": {self.coordinator.config_entry.subentries[sid].title: self.coordinator.account_status(sid)
                             for sid in self.coordinator.subentries}}


class _Account(_Base):
    def __init__(self, c: EinkaufCoordinator, sid: str, key: str) -> None:
        super().__init__(c)
        self._sid = sid
        sub = c.config_entry.subentries[sid]
        provider = PROVIDERS[sub.data[CONF_PROVIDER]]
        self._attr_unique_id = f"{sid}_{key}"
        self._attr_translation_key = f"account_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sid)}, name=f"Einkauf {sub.data[CONF_PERSON]} {provider.name}",
            entry_type=DeviceEntryType.SERVICE, manufacturer=provider.name, model=provider.chain,
            via_device=(DOMAIN, c.config_entry.entry_id))

    @property
    def state_data(self) -> dict:
        return self.coordinator.states.get(self._sid, {})

    @property
    def available(self) -> bool:
        return super().available and self._sid in self.coordinator.config_entry.subentries


class AccountStatusSensor(_Account):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, c, sid):
        super().__init__(c, sid, "status")

    @property
    def native_value(self):
        return self.coordinator.account_status(self._sid)

    @property
    def extra_state_attributes(self):
        st = self.state_data
        ts = lambda v: dt_util.utc_from_timestamp(v).isoformat() if v else None  # noqa: E731
        return {"last_fetch": ts(st.get("fetched")), "last_success": ts(st.get("ok")), "new_receipts": st.get("new"),
                "error": st.get("error"), "next_try": ts(st.get("wait_until")) if st.get("wait_until") else None}


class LastPurchaseSensor(_Account):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, c, sid):
        super().__init__(c, sid, "last_purchase")

    @property
    def native_value(self):
        value = self.coordinator.last_dates.get(self._sid)
        if not value:
            return None
        try:
            return datetime.fromisoformat(value).replace(tzinfo=dt_util.get_default_time_zone())
        except ValueError:
            return None


class AccountCouponsSensor(_Account):
    _attr_icon = "mdi:ticket-percent-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"active", "newly_activated", "errors"})

    def __init__(self, c, sid):
        super().__init__(c, sid, "coupons")

    @property
    def native_value(self):
        coupons = self.state_data.get("coupons")
        return len(coupons.get("active", [])) if coupons else None

    @property
    def extra_state_attributes(self):
        coupons = self.state_data.get("coupons") or {}
        at = self.state_data.get("coupons_at")
        return {"active": coupons.get("active", []), "newly_activated": coupons.get("newly_activated", []),
                "errors": coupons.get("errors", []),
                "activated_at": dt_util.utc_from_timestamp(at).isoformat() if at else None}
