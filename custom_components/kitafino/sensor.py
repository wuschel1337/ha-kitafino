"""Sensoren der Kitafino-Integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import model
from .const import STATUS_OPTIONS
from .coordinator import KitafinoConfigEntry, KitafinoCoordinator
from .entity import KitafinoEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class KitafinoSensorDescription(SensorEntityDescription):
    value_fn: Callable[[KitafinoCoordinator, dict[str, Any], datetime], Any]
    attr_fn: Callable[[KitafinoCoordinator, dict[str, Any], datetime], dict[str, Any]] | None = None


# ---------------------------------------------------------------- Werte


def _balance(c, data, now):
    return data.get("account", {}).get("balance")


def _balance_attr(c, data, now):
    acc = data.get("account", {})
    return {"kitafino_hinweis": acc.get("low_balance_hint"), "einrichtung": acc.get("facility")}


def _day_attrs(day: dict[str, Any] | None) -> dict[str, Any]:
    meal = model.ordered_meal(day)
    return {
        "datum": day["date"] if day else None,
        "bestellt": meal is not None,
        "angebot": model.has_offer(day),
        "menue": meal["number"] if meal else None,
        "linie": meal["line"] if meal else None,
        "vegetarisch": meal["vegetarian"] if meal else None,
        "preis": meal["price"] if meal else None,
        "hinweis": day.get("note") if day else None,
        "bestellfrist": day.get("order_deadline") if day else None,
        "stornofrist": day.get("cancel_deadline") if day else None,
        "menues": model.meals_attr(day),
    }


def _meal_today(c, data, now):
    return model.meal_label(model.day_for(data, now.date()), now.date())


def _meal_today_attr(c, data, now):
    return _day_attrs(model.day_for(data, now.date()))


def _meal_next(c, data, now):
    day = model.next_service_day(data, now.date())
    return model.meal_label(day) if day else "Keine Daten"


def _meal_next_attr(c, data, now):
    day = model.next_service_day(data, now.date())
    attrs = _day_attrs(day)
    if day:
        d = datetime.fromisoformat(day["date"]).date()
        attrs["wochentag"] = model.WEEKDAYS_DE[d.weekday()]
    return attrs


def _open_days(c, data, now):
    return len(model.open_days(data, now))


def _open_days_attr(c, data, now):
    return {
        "tage": [
            {"datum": d["date"], "bestellfrist": d.get("order_deadline")}
            for d in model.open_days(data, now)
        ]
    }


def _order_deadline(c, data, now):
    res = model.next_order_deadline(data, now)
    return res[0] if res else None


def _order_deadline_attr(c, data, now):
    res = model.next_order_deadline(data, now)
    return {"fuer_datum": res[1]["date"] if res else None}


def _cancel_deadline(c, data, now):
    res = model.next_cancel_deadline(data, now)
    return res[0] if res else None


def _cancel_deadline_attr(c, data, now):
    res = model.next_cancel_deadline(data, now)
    meal = model.ordered_meal(res[1]) if res else None
    return {"fuer_datum": res[1]["date"] if res else None, "essen": meal["name"] if meal else None}


def _week(c, data, now):
    return sum(1 for d in model.week_days(data, now.date()) if d["bestellt"])


def _week_attr(c, data, now):
    days = model.week_days(data, now.date())
    monday = model.plan_week_start(now.date())
    return {
        "kalenderwoche": monday.isocalendar()[1],
        "ab": monday.isoformat(),
        "kosten": round(sum(d["preis"] or 0 for d in days), 2),
        "tage": days,
    }


def _last_update(c, data, now):
    return c.last_success


def _status(c, data, now):
    return c.status


def _status_attr(c, data, now):
    return {
        "letzter_fehler": c.last_error,
        "datenstand": data.get("fetched_at"),
        "folgewoche_gelesen": data.get("next_week_fetched_at"),
        "folgewoche_fehler": c.next_week_error,
        "verfuegbare_wochen": [w["label"] for w in data.get("weeks", [])],
        "portal_host": c.client.portal_host,
        "cookies": c.client.cookie_info,
        "logins_seit_start": c.client.login_count,
        "anfragen_seit_start": c.client.request_count,
    }


SENSORS: tuple[KitafinoSensorDescription, ...] = (
    KitafinoSensorDescription(
        key="balance",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="EUR",
        suggested_display_precision=2,
        value_fn=_balance,
        attr_fn=_balance_attr,
    ),
    KitafinoSensorDescription(key="meal_today", value_fn=_meal_today, attr_fn=_meal_today_attr),
    KitafinoSensorDescription(key="meal_next", value_fn=_meal_next, attr_fn=_meal_next_attr),
    KitafinoSensorDescription(
        key="open_days",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="Tage",
        value_fn=_open_days,
        attr_fn=_open_days_attr,
    ),
    KitafinoSensorDescription(
        key="next_order_deadline",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_order_deadline,
        attr_fn=_order_deadline_attr,
    ),
    KitafinoSensorDescription(
        key="next_cancel_deadline",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_cancel_deadline,
        attr_fn=_cancel_deadline_attr,
    ),
    KitafinoSensorDescription(
        key="week_ordered",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="Tage",
        value_fn=_week,
        attr_fn=_week_attr,
    ),
    KitafinoSensorDescription(
        key="last_update",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_last_update,
    ),
    KitafinoSensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUS_OPTIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_status,
        attr_fn=_status_attr,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KitafinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(KitafinoSensor(coordinator, desc) for desc in SENSORS)


class KitafinoSensor(KitafinoEntity, SensorEntity):
    entity_description: KitafinoSensorDescription
    # Listen nicht in die Recorder-Datenbank schreiben
    _unrecorded_attributes = frozenset({"menues", "tage", "verfuegbare_wochen", "cookies"})

    def __init__(self, coordinator: KitafinoCoordinator, description: KitafinoSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        # Status/Letzte Aktualisierung immer anzeigen, auch ohne Daten
        if self.entity_description.key in ("status", "last_update"):
            return True
        return super().available

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator, self.data, dt_util.now())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attr_fn is None:
            return None
        return self.entity_description.attr_fn(self.coordinator, self.data, dt_util.now())
