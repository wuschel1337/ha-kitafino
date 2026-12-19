"""HTML-Parser für das Kitafino-Elternportal.

Reines Python ohne Home-Assistant-Abhängigkeit, damit es separat testbar ist.
Alle Ergebnisse sind JSON-fähige dicts (werden im HA-Store zwischengespeichert).
"""

from __future__ import annotations

import copy
from datetime import date, datetime
import logging
import re
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, NavigableString, Tag

_LOGGER = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")

_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_DEADLINE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})\s*-\s*(\d{1,2}):(\d{2})")
_AMOUNT_RE = re.compile(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?")

# Elemente im Menü-Button, die nicht zum Gerichtnamen gehören
_NOT_NAME = (
    ".menu_nr",
    ".preis_info_zu_men",
    ".preis_button",
    ".info_order_button",
    ".bestellt_check",
    ".bestellt_check_str",
    ".bestellt_button_check",
    ".bestellt_button_str",
    ".vegi",
    ".hochgestellte_fussnote",
)

_LOGIN_ERROR_HINTS = (
    "benutzername oder passwort",
    "passwort falsch",
    "falsche zugangsdaten",
    "ungültige zugangsdaten",
    "login fehlgeschlagen",
    "anmeldung fehlgeschlagen",
)


class KitafinoParseError(Exception):
    """Die Seite hat nicht die erwartete Struktur (Layout geändert?)."""


def clean(text: str | None) -> str:
    """Whitespace zusammenfassen."""
    return " ".join((text or "").split())


def parse_amount(text: str | None) -> float | None:
    """Deutschen Betrag wie '€ 1.234,50' in float wandeln."""
    raw = clean(text).replace("€", "").replace("\xa0", "").replace(" ", "")
    match = _AMOUNT_RE.search(raw)
    if not match:
        return None
    try:
        return float(match.group().replace(".", "").replace(",", "."))
    except ValueError:
        return None


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


# --------------------------------------------------------------------------- Login


def is_login_page(html: str) -> bool:
    """Kitafino beantwortet abgelaufene Sessions mit dem Login-Formular."""
    if 'name="passwort"' in html:
        return True
    return soup_of(html).select_one('input[type="password"]') is not None


def has_captcha(html: str) -> bool:
    low = html.lower()
    return "captcha" in low or "g-recaptcha" in low or "hcaptcha" in low


def login_error_hint(html: str) -> str | None:
    text = clean(soup_of(html).get_text(" ")).lower()
    for hint in _LOGIN_ERROR_HINTS:
        if hint in text:
            return hint
    return None


def parse_login_form(html: str) -> dict[str, Any] | None:
    """Login-Formular inkl. versteckter Felder auslesen."""
    soup = soup_of(html)
    for form in soup.find_all("form"):
        if form.select_one('input[type="password"]') is None:
            continue
        fields: dict[str, str] = {}
        user_field = None
        pass_field = None
        for inp in form.find_all("input"):
            name = inp.get("name")
            if not name:
                continue
            typ = (inp.get("type") or "text").lower()
            if typ in ("submit", "button", "file", "image"):
                continue
            if typ == "password":
                pass_field = name
                continue
            if typ in ("checkbox", "radio"):
                if inp.has_attr("checked"):
                    fields[name] = inp.get("value", "1")
                continue
            if typ in ("text", "email") and user_field is None:
                user_field = name
                continue
            fields[name] = inp.get("value", "") or ""
        return {
            "action": form.get("action") or "",
            "fields": fields,
            "user_field": user_field or "benutzername",
            "pass_field": pass_field or "passwort",
        }
    return None


# ------------------------------------------------------------------------- Konto


def parse_account(soup: BeautifulSoup) -> dict[str, Any]:
    """Kopfzeile: Einrichtung, Kind, Kundennummer, Guthaben."""
    account: dict[str, Any] = {
        "name": None,
        "customer_id": None,
        "facility": None,
        "balance": None,
        "low_balance_hint": None,
    }

    if (facility := soup.select_one("#joy1 > a")) is not None:
        account["facility"] = clean(facility.get_text(" ")) or None

    if (user := soup.select_one("#joy2 > a")) is not None:
        user = copy.copy(user)
        if (cid := user.select_one("#joy2_1")) is not None:
            account["customer_id"] = clean(cid.get_text()).strip("[]").strip() or None
            cid.decompose()
        for icon in user.find_all("i"):
            icon.decompose()
        raw = clean(user.get_text(" "))
        if "," in raw:
            last, first = (clean(p) for p in raw.split(",", 1))
            raw = f"{first} {last}".strip()
        account["name"] = raw or None

    bal = soup.select_one('a[title="Ihr aktuelles Guthaben"]') or soup.select_one(
        "#joy3 > a, #joy3_1 > a"
    )
    if bal is not None:
        account["balance"] = parse_amount(bal.get_text(" "))

    if (alert := soup.select_one("#joy3 .fi-alert, #joy3_1 .fi-alert")) is not None:
        account["low_balance_hint"] = (
            clean(alert.get("title")) or "Guthaben ist bald aufgebraucht"
        )

    return account


# ------------------------------------------------------------------------ Wochen


def _kw_ts(href: str) -> int | None:
    try:
        values = parse_qs(urlparse(href.replace("&amp;", "&")).query).get("kw_ts")
        return int(values[0]) if values else None
    except (ValueError, IndexError):
        return None


def parse_weeks(soup: BeautifulSoup) -> tuple[list[dict[str, Any]], int | None]:
    """Verfügbare Wochen aus der Wochennavigation + aktuell angezeigte Woche."""
    weeks: dict[int, dict[str, Any]] = {}
    current: int | None = None
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if "action=bestellen" not in href or "kw_ts=" not in href:
            continue
        ts = _kw_ts(href)
        if ts is None:
            continue
        label_el = link.find("span")
        label = clean(label_el.get_text()) if label_el else clean(link.get_text())
        weeks.setdefault(ts, {"kw_ts": ts, "label": label})
        if "success" in (link.get("class") or []):
            current = ts

    if current is None:
        if (inp := soup.select_one('input[name="kw_ts"]')) is not None:
            try:
                current = int(inp.get("value"))
            except (TypeError, ValueError):
                current = None
    return sorted(weeks.values(), key=lambda w: w["kw_ts"]), current


# -------------------------------------------------------------------------- Tage


def _deadline(text: str) -> str | None:
    match = _DEADLINE_RE.search(text)
    if not match:
        return None
    d, m, y, hh, mm = (int(x) for x in match.groups())
    try:
        return datetime(y, m, d, hh, mm, tzinfo=BERLIN).isoformat()
    except ValueError:
        _LOGGER.warning("Kitafino: ungültige Frist ignoriert: %s", match.group())
        return None


def _own_text(tag: Tag) -> str:
    return clean(" ".join(str(c) for c in tag.children if isinstance(c, NavigableString)))


def _parse_meal(wrapper: Tag) -> dict[str, Any] | None:
    control = wrapper.find(["button", "a"])
    if control is None:
        note = clean(wrapper.get_text(" "))
        return {"note": note} if note else None

    nr_el = control.select_one(".menu_nr")
    classes = control.get("class") or []
    if nr_el is None:
        note = clean(control.get_text(" "))
        return {"note": note} if note else None

    try:
        number = int(clean(nr_el.get_text()))
    except ValueError:
        number = None

    line_el = control.select_one(".preis_info_zu_men")
    price_el = control.select_one(".preis_button")

    name_tag = copy.copy(control)
    for br in name_tag.find_all("br"):
        br.replace_with(" ")
    for sel in _NOT_NAME:
        for el in name_tag.select(sel):
            el.decompose()
    name = clean(name_tag.get_text(" "))
    name = re.sub(r"\bBESTELLT\b", "", name, flags=re.IGNORECASE)
    name = re.sub(r"€\s*[\d.,]+", "", name)
    name = clean(name).rstrip("-").strip()
    if not name:
        name = _own_text(control)

    ordered = "order_button_bestellt" in classes or bool(
        wrapper.select_one(".bestellt_check, .bestellt_check_str, .bestellt_button_check")
    )
    locked = "order_button_locked" in classes or "disabled" in classes
    changeable = control.name == "button" and control.find_parent("form") is not None

    line = clean(line_el.get_text(" ")) if line_el else None
    return {
        "number": number,
        "line": line,
        "name": name,
        "vegetarian": wrapper.select_one(".vegi") is not None
        or "vegetarisch" in (line or "").lower(),
        "price": parse_amount(price_el.get_text(" ")) if price_el else None,
        "ordered": ordered,
        "changeable": changeable and not locked,
    }


def parse_days(soup: BeautifulSoup) -> list[dict[str, Any]]:
    days: list[dict[str, Any]] = []
    for table in soup.select(".order_table"):
        info = table.select_one(".order_info_wrapper")
        head_el = (info or table).find("strong")
        head = clean(head_el.get_text(" ")) if head_el else ""
        match = _DATE_RE.search(head)
        if not match:
            continue
        d, m, y = match.groups()
        try:
            day_date = date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            _LOGGER.warning("Kitafino: Tag mit ungültigem Datum übersprungen: %s", head)
            continue

        order_deadline = cancel_deadline = None
        for el in table.select(".fristen_info"):
            txt = clean(el.get_text(" "))
            if txt.lower().startswith("bestell"):
                order_deadline = _deadline(txt)
            elif txt.lower().startswith("storno"):
                cancel_deadline = _deadline(txt)

        meals: list[dict[str, Any]] = []
        notes: list[str] = []
        for wrapper in table.select(".order_button_wrapper"):
            item = _parse_meal(wrapper)
            if item is None:
                continue
            if "note" in item:
                notes.append(item["note"])
            else:
                meals.append(item)

        info_classes = (info.get("class") or []) if info else []
        days.append(
            {
                "date": day_date,
                "label": head,
                "order_deadline": order_deadline,
                "cancel_deadline": cancel_deadline,
                "locked": "locked_th" in info_classes,
                "note": " · ".join(notes) or None,
                "meals": meals,
            }
        )
    return days


# ---------------------------------------------------------------------- Gesamt


def parse_account_page(html: str) -> dict[str, Any]:
    """Kontodaten einer Seite nach dem Login – für die Einrichtung.

    Verlangt Name oder Kundennummer; Essenstage sind nicht nötig (Ferien).
    """
    if is_login_page(html):
        raise KitafinoParseError("Login-Seite statt Kontoseite erhalten")
    account = parse_account(soup_of(html))
    if not account["name"] and not account["customer_id"]:
        raise KitafinoParseError("Kontodaten (Name/Kundennummer) nicht erkannt")
    return account


def parse_order_page(html: str) -> dict[str, Any]:
    """Komplette Bestellseite auswerten."""
    if is_login_page(html):
        raise KitafinoParseError("Login-Seite statt Bestellseite erhalten")
    soup = soup_of(html)
    account = parse_account(soup)
    weeks, current = parse_weeks(soup)
    days = parse_days(soup)
    tables = len(soup.select(".order_table"))
    if tables and not days:
        # Tabellen sind da, aber kein Tag lesbar: Layout hat sich geändert
        raise KitafinoParseError(
            f"{tables} Speiseplan-Tabellen gefunden, aber kein Tag lesbar – Kitafino-Layout geändert?"
        )
    if not days and not weeks and current is None:
        # Eine echte Woche ohne Angebot hat trotzdem die Wochennavigation
        raise KitafinoParseError(
            "Weder Essenstage noch Wochennavigation gefunden – Kitafino-Layout geändert?"
        )
    if len(days) < tables:
        _LOGGER.warning(
            "Kitafino: nur %s von %s Speiseplan-Tabellen lesbar", len(days), tables
        )
    return {"account": account, "weeks": weeks, "current_kw_ts": current, "days": days}
