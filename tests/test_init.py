"""End-to-End: Config-Flow, Setup, Entitäten, Neustart aus dem Cache."""

from __future__ import annotations

import re
from unittest.mock import patch

from aioresponses import aioresponses
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.kitafino.const import (
    DEFAULT_APP_URL,
    DO_LOGIN_URL,
    DOMAIN,
    LOGIN_PAGE_URL,
)

from .conftest import load

NOW = "2026-12-08 07:00:00+01:00"  # Dienstag
NEXT = re.compile(r"https://[a-z.]*kitafino\.de/sys_k2/index\.php\?action=bestellen&kw_ts=1797238800")
CURRENT = DEFAULT_APP_URL + "?action=bestellen"


def mock_login(m: aioresponses, ok: bool = True) -> None:
    m.get(LOGIN_PAGE_URL, body=load("login.html"))
    m.post(DO_LOGIN_URL, body=load("week.html") if ok else load("login.html"))


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Kitafino Kind",
        unique_id="00000-000",
        data={CONF_USERNAME: "user", CONF_PASSWORD: "secret"},
    )


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    with aioresponses() as m:
        mock_login(m, ok=False)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_USERNAME: "user", CONF_PASSWORD: "falsch"}
        )
    assert result["errors"] == {"base": "invalid_auth"}

    with aioresponses() as m, patch(
        "custom_components.kitafino.async_setup_entry", return_value=True
    ):
        mock_login(m)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_USERNAME: "user", CONF_PASSWORD: "secret"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitafino Kind"
    assert result["result"].unique_id == "00000-000"


async def test_setup_and_entities(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry.add_to_hass(hass)
    with aioresponses() as m:
        mock_login(m)  # Session neu -> erster GET liefert Login-Seite
        m.get(CURRENT, body=load("login.html"))
        m.get(CURRENT, body=load("week.html"))
        m.get(NEXT, body=load("week_next.html"))
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    s = lambda e: hass.states.get(e)  # noqa: E731
    assert s("sensor.kitafino_kind_guthaben").state == "8.4"
    assert s("sensor.kitafino_kind_essen_heute").state == "Nicht bestellt"
    assert s("sensor.kitafino_kind_nachster_essenstag").state == "Milchreis mit Kirschen"
    assert s("sensor.kitafino_kind_offene_bestelltage").state == "1"
    assert s("sensor.kitafino_kind_nachste_bestellfrist").state == "2026-12-10T07:30:00+00:00"
    assert s("sensor.kitafino_kind_nachste_stornofrist").state == "2026-12-09T07:30:00+00:00"
    week = s("sensor.kitafino_kind_bestellte_tage_woche")
    assert week.state == "2"
    assert week.attributes["kosten"] == 9.8
    assert s("sensor.kitafino_kind_status").state == "ok"
    assert s("binary_sensor.kitafino_kind_heute_bestellt").state == "off"
    assert s("binary_sensor.kitafino_kind_nachster_essenstag_bestellt").state == "on"
    assert s("binary_sensor.kitafino_kind_guthaben_niedrig").state == "on"
    assert s("binary_sensor.kitafino_kind_bestellfrist_lauft_ab").state == "off"
    cal = s("calendar.kitafino_kind_speiseplan")
    assert cal.attributes["message"] == "Kein Essen bestellt"  # Dienstag
    assert cal.state == "on"

    # Folgewoche (Mo 14.12., bestellt) ist mit drin
    coordinator = entry.runtime_data
    assert "2026-12-14" in coordinator.data["days"]
    assert coordinator.client.login_count == 1

    # Zeit läuft: Do 10.12. 07:00 -> Frist Freitag (Do 08:30) läuft ab, ohne neue Abfrage
    freezer.move_to("2026-12-10 07:00:00+01:00")
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert s("binary_sensor.kitafino_kind_bestellfrist_lauft_ab").state == "on"
    soon = s("binary_sensor.kitafino_kind_bestellfrist_lauft_ab").attributes["tage"]
    assert soon[0]["menues"] == ["Hähnchen-Nuggets mit Pommes"]
    assert s("sensor.kitafino_kind_essen_heute").state == "Studientag – kein Essensangebot"

    # Samstag: kein Essenstag statt "Keine Daten"
    freezer.move_to("2026-12-12 12:00:00+01:00")
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert s("sensor.kitafino_kind_essen_heute").state == "Wochenende"


async def test_restart_uses_cache_and_survives_outage(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry.add_to_hass(hass)
    with aioresponses() as m:
        mock_login(m)
        m.get(CURRENT, body=load("login.html"))
        m.get(CURRENT, body=load("week.html"))
        m.get(NEXT, body=load("week_next.html"))
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        # Cache schreiben (delay_save)
        freezer.tick(10)
        await entry.runtime_data._store._async_handle_write_data()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # "Neustart" bei Kitafino-Ausfall: Werte kommen aus dem Cache, nichts wird unavailable
    with aioresponses() as m:
        m.get(re.compile(r".*kitafino\.de.*"), status=503, repeat=True)
        m.post(re.compile(r".*kitafino\.de.*"), status=503, repeat=True)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get("sensor.kitafino_kind_guthaben").state == "8.4"
    assert hass.states.get("binary_sensor.kitafino_kind_heute_bestellt").state == "off"
    assert hass.states.get("sensor.kitafino_kind_status").state == "connection_error"


async def test_wrong_password_triggers_reauth_without_retry(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    with aioresponses() as m:
        m.get(CURRENT, body=load("login.html"))
        mock_login(m, ok=False)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.runtime_data.client.login_count == 1  # genau ein Versuch
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_portal_host_from_login_and_no_reauth(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Bestellseite liegt nicht unter der Standardadresse: die Seite nach dem Login zählt."""
    freezer.move_to(NOW)
    entry.add_to_hass(hass)
    with aioresponses() as m:
        m.get(CURRENT, body=load("login.html"), repeat=True)  # Standardadresse kennt die Session nie
        mock_login(m)  # Login liefert direkt die Bestellwoche (auth-Host)
        m.get(NEXT, body=load("week_next.html"))
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        requested = [str(k[1]) for k in m.requests]

    assert hass.states.get("sensor.kitafino_kind_guthaben").state == "8.4"
    assert hass.states.get("sensor.kitafino_kind_status").state == "ok"
    assert entry.runtime_data.client.login_count == 1
    # Folgewoche wurde auf dem Host der echten Bestellseite geholt
    assert any("auth.kitafino.de" in u and "kw_ts=1797238800" in u for u in requested)
    assert not [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]


async def test_session_not_kept_is_no_password_error(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Login klappt, Sitzung hält nicht: kein Reauth-Dialog, Status zeigt es."""
    entry.add_to_hass(hass)
    landing = '<html><ul><li id="joy2"><a>Muster, Kind</a></li></ul></html>'  # ohne Bestellwoche
    with aioresponses() as m:
        m.get(re.compile(r".*action=bestellen.*"), body=load("login.html"), repeat=True)
        m.get(LOGIN_PAGE_URL, body=load("login.html"), repeat=True)
        m.post(DO_LOGIN_URL, body=landing, repeat=True)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        logins = entry.runtime_data.client.login_count

    # Kein Setup-Retry-Sturm: Integration läuft, nächster Versuch erst im Abrufintervall
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert logins == 1
    assert hass.states.get("sensor.kitafino_kind_status").state == "session_error"
    assert not [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]


async def test_next_week_failure_keeps_current_week(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Folgewoche scheitert an der Sitzung: aktuelle Woche bleibt, Fehler steht am Status."""
    freezer.move_to(NOW)
    entry.add_to_hass(hass)
    with aioresponses() as m:
        m.get(re.compile(r".*action=bestellen.*"), body=load("login.html"), repeat=True)
        m.get(LOGIN_PAGE_URL, body=load("login.html"), repeat=True)
        m.post(DO_LOGIN_URL, body=load("week.html"), repeat=True)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    status = hass.states.get("sensor.kitafino_kind_status")
    assert status.state == "ok"
    assert "Sitzung" in status.attributes["folgewoche_fehler"]

    # Nächster Abruf: Folgewoche wird NICHT sofort erneut versucht (nur ein Login)
    coordinator = entry.runtime_data
    before = coordinator.client.login_count
    freezer.tick(45 * 60)
    with aioresponses() as m:
        m.get(re.compile(r".*action=bestellen.*"), body=load("login.html"), repeat=True)
        m.get(LOGIN_PAGE_URL, body=load("login.html"), repeat=True)
        m.post(DO_LOGIN_URL, body=load("week.html"), repeat=True)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    assert coordinator.client.login_count == before + 1
    assert hass.states.get("sensor.kitafino_kind_essen_heute").state == "Nicht bestellt"
    assert not [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]


async def test_config_flow_rejects_unreadable_page(hass: HomeAssistant) -> None:
    """Login klappt, aber keine Kontodaten erkennbar: kein Eintrag, verständlicher Fehler."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    odd = "<html><body><p>Wartungsarbeiten</p></body></html>"
    with aioresponses() as m:
        m.get(LOGIN_PAGE_URL, body=load("login.html"))
        m.post(DO_LOGIN_URL, body=odd)
        m.get(CURRENT, body=odd)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_USERNAME: "user", CONF_PASSWORD: "secret"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_response"}
    assert not hass.config_entries.async_entries(DOMAIN)


async def _setup_ok(hass, entry, freezer):
    freezer.move_to(NOW)
    entry.add_to_hass(hass)
    with aioresponses() as m:
        mock_login(m)
        m.get(CURRENT, body=load("login.html"))
        m.get(CURRENT, body=load("week.html"))
        m.get(NEXT, body=load("week_next.html"))
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get("sensor.kitafino_kind_status").state == "ok"
    return entry.runtime_data


async def test_layout_change_is_parse_error_not_ok(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Guthaben lesbar, Speiseplan nicht: Status parse_error, alte Werte bleiben."""
    coordinator = await _setup_ok(hass, entry, freezer)
    changed = (
        '<html><body><ul><li id="joy2"><a>Muster, Kind</a></li>'
        '<li id="joy3"><a title="Ihr aktuelles Guthaben">5,00</a></li></ul></body></html>'
    )
    with aioresponses() as m:
        m.get(re.compile(r".*action=bestellen.*"), body=changed, repeat=True)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    assert hass.states.get("sensor.kitafino_kind_status").state == "parse_error"
    assert hass.states.get("sensor.kitafino_kind_guthaben").state == "8.4"


async def test_unexpected_error_sets_status(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Ein unerwarteter Fehler darf den alten Status „ok“ nicht stehen lassen."""
    coordinator = await _setup_ok(hass, entry, freezer)
    with aioresponses() as m, patch(
        "custom_components.kitafino.coordinator.parse_order_page",
        side_effect=ValueError("kaputt"),
    ):
        m.get(re.compile(r".*action=bestellen.*"), body=load("week.html"), repeat=True)
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    status = hass.states.get("sensor.kitafino_kind_status")
    assert status.state == "parse_error"
    assert "ValueError" in status.attributes["letzter_fehler"]
    assert hass.states.get("sensor.kitafino_kind_guthaben").state == "8.4"
