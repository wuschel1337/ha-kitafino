"""Kitafino – rein lesende Home-Assistant-Integration für das Kitafino-Elternportal."""

from __future__ import annotations

from datetime import timedelta
import logging

import aiohttp

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval

from .api import KitafinoClient
from .coordinator import KitafinoConfigEntry, KitafinoCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.BUTTON,
]


async def async_setup_entry(hass: HomeAssistant, entry: KitafinoConfigEntry) -> bool:
    # Eigene Session mit eigenem Cookie-Jar: Kitafino-Cookies landen nicht in
    # der gemeinsamen HA-Session.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())
    client = KitafinoClient(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    coordinator = KitafinoCoordinator(hass, entry, client)

    if await coordinator.async_load_cache():
        # Neustart: sofort mit letztem Stand starten, Abruf im Hintergrund.
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), f"kitafino_refresh_{entry.entry_id}"
        )
    else:
        # Kein ConfigEntryNotReady: HA würde sonst in kurzen Abständen neu
        # versuchen und jedes Mal neu anmelden. Fehler zeigt der Status-Sensor,
        # der nächste Versuch kommt im normalen Abrufintervall.
        await coordinator.async_refresh()

    entry.runtime_data = coordinator

    # Zeitabhängige Werte (heute, Fristen) ohne neue Kitafino-Abfrage aktualisieren
    @callback
    def _tick(_now) -> None:
        if coordinator.data is not None:
            coordinator.async_update_listeners()

    entry.async_on_unload(async_track_time_change(hass, _tick, hour=0, minute=0, second=5))
    entry.async_on_unload(async_track_time_interval(hass, _tick, timedelta(minutes=5)))
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: KitafinoConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: KitafinoConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: KitafinoConfigEntry) -> None:
    """Cache beim Entfernen der Integration mit aufräumen."""
    from homeassistant.helpers.storage import Store

    from .const import DOMAIN, STORAGE_VERSION

    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
