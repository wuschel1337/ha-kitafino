"""Button: manuell aktualisieren (mit Sperrzeit, um den Account zu schonen)."""

from __future__ import annotations

import logging
import time

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, MANUAL_REFRESH_COOLDOWN
from .coordinator import KitafinoConfigEntry
from .entity import KitafinoEntity

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KitafinoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([KitafinoRefreshButton(entry.runtime_data, "refresh")])


class KitafinoRefreshButton(KitafinoEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _last_press = 0.0

    @property
    def available(self) -> bool:
        return True

    async def async_press(self) -> None:
        wait = MANUAL_REFRESH_COOLDOWN - (time.monotonic() - self._last_press)
        if wait > 0:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="refresh_cooldown",
                translation_placeholders={"seconds": str(int(wait))},
            )
        self._last_press = time.monotonic()
        self.coordinator.force_next_week = True
        await self.coordinator.async_refresh()
