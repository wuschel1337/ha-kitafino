"""Abgeleitete Sichten auf den Kitafino-Datenstand (reines Python, testbar)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def days_sorted(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not data:
        return []
    return [data["days"][k] for k in sorted(data.get("days", {}))]


def day_for(data: dict[str, Any] | None, day: date) -> dict[str, Any] | None:
    if not data:
        return None
    return data.get("days", {}).get(day.isoformat())


def has_offer(day: dict[str, Any] | None) -> bool:
    return bool(day and day.get("meals"))


def ordered_meal(day: dict[str, Any] | None) -> dict[str, Any] | None:
    if not day:
        return None
    return next((m for m in day.get("meals", []) if m.get("ordered")), None)


def next_service_day(data: dict[str, Any] | None, today: date) -> dict[str, Any] | None:
    """Nächster Tag nach heute mit Essensangebot."""
    for day in days_sorted(data):
        if day["date"] > today.isoformat() and has_offer(day):
            return day
    return None


def open_days(data: dict[str, Any] | None, now: datetime) -> list[dict[str, Any]]:
    """Tage mit Angebot, nichts bestellt, Bestellfrist noch nicht abgelaufen."""
    result = []
    for day in days_sorted(data):
        if day["date"] < now.date().isoformat() or not has_offer(day):
            continue
        if ordered_meal(day) is not None:
            continue
        deadline = ts(day.get("order_deadline"))
        if deadline is not None and deadline <= now:
            continue
        if deadline is None and day.get("locked"):
            continue
        result.append(day)
    return result


def next_order_deadline(data, now: datetime) -> tuple[datetime, dict] | None:
    for day in open_days(data, now):
        if (deadline := ts(day.get("order_deadline"))) is not None:
            return deadline, day
    return None


def next_cancel_deadline(data, now: datetime) -> tuple[datetime, dict] | None:
    best: tuple[datetime, dict] | None = None
    for day in days_sorted(data):
        if ordered_meal(day) is None:
            continue
        deadline = ts(day.get("cancel_deadline"))
        if deadline is None or deadline <= now:
            continue
        if best is None or deadline < best[0]:
            best = (deadline, day)
    return best


def deadline_soon(data, now: datetime, hours: float) -> list[dict[str, Any]]:
    limit = now + timedelta(hours=hours)
    return [
        day
        for day in open_days(data, now)
        if (d := ts(day.get("order_deadline"))) is not None and d <= limit
    ]


def plan_week_start(today: date) -> date:
    """Montag der relevanten Woche – am Wochenende schon die kommende Woche."""
    monday = today - timedelta(days=today.weekday())
    if today.weekday() >= 5:
        monday += timedelta(days=7)
    return monday


def week_days(data, today: date) -> list[dict[str, Any]]:
    monday = plan_week_start(today)
    result = []
    for offset in range(5):
        current = monday + timedelta(days=offset)
        day = day_for(data, current)
        meal = ordered_meal(day)
        result.append(
            {
                "datum": current.isoformat(),
                "wochentag": WEEKDAYS_DE[current.weekday()],
                "angebot": has_offer(day),
                "bestellt": meal is not None,
                "essen": meal["name"] if meal else None,
                "menue": meal["number"] if meal else None,
                "preis": meal["price"] if meal else None,
                "hinweis": day.get("note") if day else None,
                "bekannt": day is not None,
            }
        )
    return result


def meal_label(day: dict[str, Any] | None, on: date | None = None) -> str:
    """Zustandstext für Essens-Sensoren."""
    if day is None:
        if on is not None and on.weekday() >= 5:
            return "Wochenende"
        return "Keine Daten"
    if (meal := ordered_meal(day)) is not None:
        return meal["name"][:255]
    if not has_offer(day):
        return (day.get("note") or "Kein Angebot")[:255]
    return "Nicht bestellt"


def meals_attr(day: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not day:
        return []
    return [
        {
            "menue": m.get("number"),
            "linie": m.get("line"),
            "essen": m.get("name"),
            "vegetarisch": m.get("vegetarian"),
            "preis": m.get("price"),
            "bestellt": m.get("ordered"),
        }
        for m in day.get("meals", [])
    ]


def merge_days(
    old: dict[str, dict[str, Any]], new_days: list[dict[str, Any]], keep_from: date
) -> dict[str, dict[str, Any]]:
    merged = {k: v for k, v in old.items() if k >= keep_from.isoformat()}
    for day in new_days:
        merged[day["date"]] = day
    return dict(sorted(merged.items()))
