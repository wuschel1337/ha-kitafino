"""Diagnose-Download ohne Zugangsdaten und personenbezogene Daten."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import VERSION
from .coordinator import KitafinoConfigEntry

TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, "name", "customer_id", "facility", "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: KitafinoConfigEntry
) -> dict[str, Any]:
    c = entry.runtime_data
    data = c.data or {}
    return {
        "version": VERSION,
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "status": c.status,
        "last_error": c.last_error,
        "last_success": c.last_success.isoformat() if c.last_success else None,
        "logins_since_start": c.client.login_count,
        "requests_since_start": c.client.request_count,
        "account": async_redact_data(data.get("account", {}), TO_REDACT),
        "weeks": data.get("weeks"),
        "current_kw_ts": data.get("current_kw_ts"),
        "next_week_fetched_at": data.get("next_week_fetched_at"),
        "days": data.get("days"),
    }
