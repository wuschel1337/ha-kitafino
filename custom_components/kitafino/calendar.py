"""Kalender mit Speiseplan und Bestellungen."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import model
from .coordinator import KitafinoConfigEntry
from .entity import KitafinoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KitafinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([KitafinoCalendar(entry.runtime_data, "calendar")])


def _event(day: dict[str, Any]) -> CalendarEvent | None:
    if not model.has_offer(day) and not day.get("note"):
        return None
    start = date.fromisoformat(day["date"])
    meal = model.ordered_meal(day)
    if meal is not None:
        summary = f"Essen: {meal['name']}"
    elif model.has_offer(day):
        summary = "Kein Essen bestellt"
    else:
        summary = day.get("note") or "Kein Angebot"

    lines = []
    for m in day.get("meals", []):
        mark = "✓ " if m.get("ordered") else "– "
        price = f" ({m['price']:.2f} €)".replace(".", ",") if m.get("price") is not None else ""
        lines.append(f"{mark}Menü {m.get('number')}: {m.get('name')}{price}")
    if day.get("note"):
        lines.append(f"Hinweis: {day['note']}")
    for label, key in (("Bestellfrist", "order_deadline"), ("Stornofrist", "cancel_deadline")):
        if day.get(key):
            dl = datetime.fromisoformat(day[key])
            lines.append(f"{label}: {dl.strftime('%d.%m.%Y %H:%M')} Uhr")

    return CalendarEvent(
        start=start,
        end=start + timedelta(days=1),
        summary=summary,
        description="\n".join(lines) or None,
        uid=f"kitafino-{day['date']}",
    )


class KitafinoCalendar(KitafinoEntity, CalendarEntity):
    """Ein Ganztagestermin pro Essenstag."""

    def _events(self) -> list[CalendarEvent]:
        return [e for d in model.days_sorted(self.data) if (e := _event(d)) is not None]

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        return next((e for e in self._events() if e.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        start, end = start_date.date(), end_date.date()
        return [e for e in self._events() if e.start < end and e.end > start]
