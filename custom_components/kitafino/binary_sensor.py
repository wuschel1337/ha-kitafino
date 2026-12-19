"""Binärsensoren der Kitafino-Integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import model
from .const import (
    CONF_DEADLINE_HOURS,
    CONF_LOW_BALANCE,
    DEFAULT_DEADLINE_HOURS,
    DEFAULT_LOW_BALANCE,
)
from .coordinator import KitafinoConfigEntry, KitafinoCoordinator
from .entity import KitafinoEntity

PARALLEL_UPDATES = 0

Fn = Callable[[KitafinoCoordinator, dict[str, Any], datetime], Any]


@dataclass(frozen=True, kw_only=True)
class KitafinoBinaryDescription(BinarySensorEntityDescription):
    is_on_fn: Fn
    attr_fn: Fn | None = None


def _ordered_today(c, data, now):
    return model.ordered_meal(model.day_for(data, now.date())) is not None


def _ordered_today_attr(c, data, now):
    day = model.day_for(data, now.date())
    return {"angebot_heute": model.has_offer(day), "hinweis": day.get("note") if day else None}


def _ordered_next(c, data, now):
    return model.ordered_meal(model.next_service_day(data, now.date())) is not None


def _ordered_next_attr(c, data, now):
    day = model.next_service_day(data, now.date())
    return {"datum": day["date"] if day else None}


def _threshold(c) -> float:
    return float(c.config_entry.options.get(CONF_LOW_BALANCE, DEFAULT_LOW_BALANCE))


def _low_balance(c, data, now):
    acc = data.get("account", {})
    balance = acc.get("balance")
    if balance is None:
        return None
    return balance < _threshold(c) or bool(acc.get("low_balance_hint"))


def _low_balance_attr(c, data, now):
    acc = data.get("account", {})
    return {
        "guthaben": acc.get("balance"),
        "schwelle": _threshold(c),
        "kitafino_hinweis": acc.get("low_balance_hint"),
    }


def _hours(c) -> float:
    return float(c.config_entry.options.get(CONF_DEADLINE_HOURS, DEFAULT_DEADLINE_HOURS))


def _deadline_soon(c, data, now):
    return bool(model.deadline_soon(data, now, _hours(c)))


def _deadline_soon_attr(c, data, now):
    return {
        "vorlauf_stunden": _hours(c),
        "tage": [
            {
                "datum": d["date"],
                "bestellfrist": d.get("order_deadline"),
                "menues": [m.get("name") for m in d.get("meals", [])],
            }
            for d in model.deadline_soon(data, now, _hours(c))
        ],
    }


BINARY_SENSORS: tuple[KitafinoBinaryDescription, ...] = (
    KitafinoBinaryDescription(
        key="ordered_today", is_on_fn=_ordered_today, attr_fn=_ordered_today_attr
    ),
    KitafinoBinaryDescription(
        key="ordered_next", is_on_fn=_ordered_next, attr_fn=_ordered_next_attr
    ),
    KitafinoBinaryDescription(
        key="low_balance",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=_low_balance,
        attr_fn=_low_balance_attr,
    ),
    KitafinoBinaryDescription(
        key="deadline_soon",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=_deadline_soon,
        attr_fn=_deadline_soon_attr,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KitafinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(KitafinoBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class KitafinoBinarySensor(KitafinoEntity, BinarySensorEntity):
    entity_description: KitafinoBinaryDescription
    _unrecorded_attributes = frozenset({"tage"})

    def __init__(self, coordinator: KitafinoCoordinator, description: KitafinoBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on_fn(self.coordinator, self.data, dt_util.now())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attr_fn is None:
            return None
        return self.entity_description.attr_fn(self.coordinator, self.data, dt_util.now())
