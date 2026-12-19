"""Basis-Entität."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, HOMEPAGE_URL, VERSION
from .coordinator import KitafinoCoordinator


class KitafinoEntity(CoordinatorEntity[KitafinoCoordinator]):
    """Gemeinsame Geräte-Infos; bleibt mit letztem Stand verfügbar."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: KitafinoCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id or entry.entry_id}_{key}"
        self._attr_translation_key = key
        account = (coordinator.data or {}).get("account", {})
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name=entry.title,
            manufacturer="Kitafino",
            model=account.get("facility") or "Elternportal",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=HOMEPAGE_URL,
        )

    @property
    def available(self) -> bool:
        # Bei Verbindungsfehlern den letzten bekannten Stand weiter zeigen –
        # kein Wechsel auf "unavailable" (verhindert Fehlauslöser in Automationen).
        return self.coordinator.data is not None

    @property
    def data(self) -> dict[str, Any]:
        return self.coordinator.data or {}
