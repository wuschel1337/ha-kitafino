"""Absicherung (2026.12.9): Login-Ziele, Parser-Erfolgskontrolle, Datumsprüfung."""

from __future__ import annotations

import aiohttp
from aioresponses import aioresponses
import pytest

from custom_components.kitafino.api import (
    KitafinoClient,
    KitafinoUnsafeTargetError,
    is_kitafino_host,
    is_safe_url,
    new_cookie_jar,
)
from custom_components.kitafino.const import DO_LOGIN_URL, LOGIN_PAGE_URL
from custom_components.kitafino.parser import (
    KitafinoParseError,
    _deadline,
    parse_account_page,
    parse_order_page,
)

from .conftest import load

ACCOUNT = (
    '<ul><li id="joy2"><a>Muster, Kind <div id="joy2_1">[00000-000]</div></a></li>'
    '<li id="joy3"><a title="Ihr aktuelles Guthaben">8,40</a></li></ul>'
)
NAV = (
    '<div class="kw_nav"><a class="button success" '
    'href="index.php?action=bestellen&amp;kw_ts=1796634000"><span>KW 50</span></a></div>'
)


def page(*parts: str) -> str:
    return "<html><body>" + "".join(parts) + "</body></html>"


# --------------------------------------------------------------- A: Hostprüfung


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("kitafino.de", True),
        ("user.kitafino.de", True),
        ("AUTH.Kitafino.DE.", True),
        ("fakekitafino.de", False),
        ("kitafino.de.evil.example", False),
        ("evil.example", False),
        ("", False),
        (None, False),
    ],
)
def test_is_kitafino_host(host, ok):
    assert is_kitafino_host(host) is ok


def test_is_safe_url_needs_https():
    assert is_safe_url("https://auth.kitafino.de/sys_k2/index.php")
    assert not is_safe_url("http://auth.kitafino.de/sys_k2/index.php")
    assert not is_safe_url("https://fakekitafino.de/login")


def _posts(m: aioresponses) -> list[str]:
    return [str(url) for (method, url) in m.requests if method == "POST"]


async def test_foreign_form_action_is_ignored():
    """Zeigt das Login-Formular nach außen, gehen die Daten an den bekannten Endpunkt."""
    evil_form = load("login.html").replace(
        'action="index.php?action=do_login"', 'action="https://evil.example/steal"'
    )
    async with aiohttp.ClientSession(cookie_jar=new_cookie_jar()) as session:
        client = KitafinoClient(session, "user", "secret")
        with aioresponses() as m:
            m.get(LOGIN_PAGE_URL, body=evil_form)
            m.post(DO_LOGIN_URL, body=load("week.html"))
            await client.async_validate()
            posts = _posts(m)
    assert posts == [DO_LOGIN_URL]


async def test_credentials_not_forwarded_to_foreign_host():
    """307/308 würde die Formulardaten erneut senden – an fremde Hosts nie."""
    async with aiohttp.ClientSession(cookie_jar=new_cookie_jar()) as session:
        client = KitafinoClient(session, "user", "secret")
        with aioresponses() as m:
            m.get(LOGIN_PAGE_URL, body=load("login.html"))
            m.post(DO_LOGIN_URL, status=307, headers={"Location": "https://evil.example/x"})
            m.post("https://evil.example/x", body="gestohlen")
            with pytest.raises(KitafinoUnsafeTargetError):
                await client.async_validate()
            posts = _posts(m)
    assert posts == [DO_LOGIN_URL]


async def test_redirect_within_kitafino_is_followed_as_get():
    """Normale Weiterleitung nach dem Login (302) innerhalb von Kitafino klappt weiter."""
    target = "https://user.kitafino.de/sys_k2/index.php?action=bestellen"
    async with aiohttp.ClientSession(cookie_jar=new_cookie_jar()) as session:
        client = KitafinoClient(session, "user", "secret")
        with aioresponses() as m:
            m.get(LOGIN_PAGE_URL, body=load("login.html"))
            m.post(DO_LOGIN_URL, status=302, headers={"Location": target})
            m.get(target, body=load("week.html"))
            html = await client.async_validate()
            posts = _posts(m)
    assert "order_table" in html
    assert posts == [DO_LOGIN_URL]  # nach 302 kein zweiter POST
    assert client.portal_host == "user.kitafino.de"


def test_fake_host_is_not_remembered():
    client = KitafinoClient(None, "u", "p")  # type: ignore[arg-type]
    client._remember_page(load("week.html"), "https://fakekitafino.de/sys_k2/index.php")
    assert client.portal_host is None
    client._remember_page(load("week.html"), "https://user.kitafino.de/sys_k2/index.php")
    assert client.portal_host == "user.kitafino.de"


# ------------------------------------------------- B: keine falschen Erfolge


def test_empty_week_with_navigation_is_ok():
    """Ferienwoche: keine Tage, aber Wochennavigation – kein Fehler."""
    result = parse_order_page(page(ACCOUNT, NAV))
    assert result["days"] == []
    assert result["current_kw_ts"] == 1796634000


def test_account_without_menu_is_parse_error():
    """Guthaben erkannt, aber weder Tage noch Navigation: Layout geändert, nicht „ok“."""
    with pytest.raises(KitafinoParseError):
        parse_order_page(page(ACCOUNT))


def test_unreadable_tables_are_parse_error():
    """Tabellen vorhanden, aber kein Tag lesbar: Layout geändert."""
    broken = '<div class="order_table"><div class="order_info_wrapper"><b>Montag</b></div></div>'
    with pytest.raises(KitafinoParseError):
        parse_order_page(page(ACCOUNT, NAV, broken))


# ---------------------------------------------------- C: Datumsprüfung


def test_invalid_deadline_is_ignored():
    assert _deadline("Bestellfrist: 31.02.2026 - 08:30") is None
    assert _deadline("Bestellfrist: 10.12.2026 - 08:30") == "2026-12-10T08:30:00+01:00"


def test_day_with_invalid_date_is_skipped():
    bad = (
        '<div class="order_table"><div class="order_info_wrapper">'
        "<strong> MONTAG 31.02.2026 </strong></div></div>"
    )
    days = parse_order_page(load("week.html").replace("</body>", bad + "</body>"))["days"]
    assert "2026-02-31" not in [d["date"] for d in days]
    assert len(days) == 5


# ------------------------------------------- D: Kontodaten für die Einrichtung


def test_account_page_requires_name_or_id():
    assert parse_account_page(load("week.html"))["customer_id"] == "00000-000"
    with pytest.raises(KitafinoParseError):
        parse_account_page(page("<p>Wartungsarbeiten</p>"))
    with pytest.raises(KitafinoParseError):
        parse_account_page(load("login.html"))


def test_account_page_needs_no_days():
    """Einrichtung in den Ferien: Kontodaten reichen."""
    assert parse_account_page(page(ACCOUNT))["name"] == "Kind Muster"
