"""Parser-Tests gegen synthetische Kitafino-Seiten."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from custom_components.kitafino.parser import (
    is_login_page,
    parse_amount,
    parse_login_form,
    parse_order_page,
)

from .conftest import load


def test_amounts():
    assert parse_amount("€ 1.234,50") == 1234.5
    assert parse_amount(" 16,80") == 16.8
    assert parse_amount("€ -3,20") == -3.2
    assert parse_amount("") is None


def test_login_detection():
    assert is_login_page(load("login.html"))
    assert not is_login_page(load("week.html"))
    form = parse_login_form(load("login.html"))
    assert form["user_field"] == "benutzername"
    assert form["pass_field"] == "passwort"
    assert form["fields"] == {"token": "abc123"}  # Checkbox nicht gesetzt


def test_account():
    page = parse_order_page(load("week.html"))
    acc = page["account"]
    assert acc["name"] == "Kind Muster"
    assert acc["customer_id"] == "00000-000"
    assert acc["facility"] == "Testeinrichtung"
    assert acc["balance"] == 8.4
    assert acc["low_balance_hint"] == "Ihr Guthaben ist bald aufgebraucht"


def test_weeks():
    page = parse_order_page(load("week.html"))
    assert [w["label"] for w in page["weeks"]] == ["KW 49", "KW 50", "KW 51"]
    assert page["current_kw_ts"] == 1796634000


def test_days():
    days = {d["date"]: d for d in parse_order_page(load("week.html"))["days"]}
    assert list(days) == ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]

    mon = days["2026-12-07"]
    assert mon["locked"] is True
    assert mon["order_deadline"] == "2026-12-04T08:30:00+01:00"
    m1 = mon["meals"][0]
    assert m1["name"] == "Spaghetti Bolognese (Rind) mit Reibekäse"
    assert m1["ordered"] is True and m1["changeable"] is False and m1["price"] == 4.9
    assert mon["meals"][1]["vegetarian"] is True  # aus der Menülinie

    tue = days["2026-12-08"]
    assert not any(m["ordered"] for m in tue["meals"])
    assert tue["meals"][1]["name"] == "Kartoffelpuffer mit Apfelmus"
    assert tue["meals"][1]["changeable"] is True

    wed = days["2026-12-09"]
    assert wed["meals"][0]["ordered"] is True
    assert wed["meals"][0]["name"] == "Milchreis mit Kirschen"

    thu = days["2026-12-10"]
    assert thu["meals"] == []
    assert thu["note"] == "Studientag – kein Essensangebot"


REAL = os.environ.get("KITAFINO_REAL_HTML_DIR")


@pytest.mark.skipif(not REAL, reason="echte Beispielseiten nicht vorhanden")
def test_real_pages():
    """Optional: gegen lokal abgelegte, echte Seiten prüfen (nicht im Repo)."""
    for path in Path(REAL).glob("*.html"):
        page = parse_order_page(path.read_text(encoding="utf-8"))
        assert page["account"]["balance"] is not None, path
        assert page["days"], path
        for day in page["days"]:
            for meal in day["meals"]:
                assert meal["name"] and "€" not in meal["name"] and "BESTELLT" not in meal["name"]


async def test_cookie_jar_sends_values_unquoted():
    from http.cookies import SimpleCookie

    import aiohttp
    from yarl import URL

    from custom_components.kitafino.api import new_cookie_jar

    url = URL("https://user.kitafino.de/sys_k2/index.php")
    cookie = SimpleCookie()
    cookie.load("token=a/b+c==; Path=/")

    standard = aiohttp.CookieJar()
    standard.update_cookies(cookie, url)
    ours = new_cookie_jar()
    ours.update_cookies(cookie, url)

    # aiohttp-Standard verändert den Wert, unser Jar sendet ihn wie ein Browser
    assert standard.filter_cookies(url)["token"].coded_value != "a/b+c=="
    assert ours.filter_cookies(url)["token"].coded_value == "a/b+c=="


async def test_host_cookie_wins_over_domain_cookie():
    """Gleichnamige PHPSESSID für Domain und Host: der Host-Cookie wird gesendet."""
    from http.cookies import SimpleCookie
    from unittest.mock import MagicMock

    from yarl import URL

    from custom_components.kitafino.api import KitafinoClient, new_cookie_jar

    jar = new_cookie_jar()
    domain_cookie = SimpleCookie()
    domain_cookie.load("PHPSESSID=login; Domain=kitafino.de; Path=/")
    jar.update_cookies(domain_cookie, URL("https://auth.kitafino.de/"))
    host_cookie = SimpleCookie()
    host_cookie.load("PHPSESSID=bestellung; Path=/")
    jar.update_cookies(host_cookie, URL("https://user.kitafino.de/"))

    session = MagicMock()
    session.cookie_jar = jar
    sent = {}

    class _Resp:
        status = 200
        url = URL("https://user.kitafino.de/sys_k2/index.php")

        async def text(self, errors=None):
            return "<html></html>"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    def _request(method, url, **kwargs):
        sent.update(kwargs.get("cookies") or {})
        return _Resp()

    session.request = _request
    client = KitafinoClient(session, "u", "p")
    await client._request("GET", "https://user.kitafino.de/sys_k2/index.php?action=bestellen")
    assert sent == {"PHPSESSID": "bestellung"}
