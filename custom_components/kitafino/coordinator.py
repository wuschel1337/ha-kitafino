"""DataUpdateCoordinator für Kitafino."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    KitafinoAuthError,
    KitafinoCaptchaError,
    KitafinoClient,
    KitafinoConnectionError,
    KitafinoError,
    KitafinoSessionError,
)
from .const import (
    CONF_NEXT_WEEK_HOURS,
    CONF_SCAN_INTERVAL,
    DEFAULT_NEXT_WEEK_HOURS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    KEEP_PAST_DAYS,
    STATUS_AUTH,
    STATUS_CACHED,
    STATUS_CAPTCHA,
    STATUS_CONNECTION,
    STATUS_OK,
    STATUS_PARSE,
    STATUS_SESSION,
    STORAGE_VERSION,
)
from .model import merge_days
from .parser import KitafinoParseError, parse_order_page

_LOGGER = logging.getLogger(__name__)

type KitafinoConfigEntry = ConfigEntry[KitafinoCoordinator]


class KitafinoCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holt die Bestellseite, merged Wochen und hält einen persistenten Cache."""

    config_entry: KitafinoConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: KitafinoConfigEntry, client: KitafinoClient
    ) -> None:
        minutes = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(minutes=minutes),
        )
        self.client = client
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.status: str = STATUS_CACHED
        self.last_error: str | None = None
        self.last_success: datetime | None = None
        self.force_next_week = False
        self.next_week_error: str | None = None

    # ------------------------------------------------------------------ Cache

    async def async_load_cache(self) -> bool:
        """Letzten Datenstand laden – Entitäten haben nach Neustart sofort Werte."""
        cached = await self._store.async_load()
        if not cached or "days" not in cached or "account" not in cached:
            return False
        self.data = cached
        if cached.get("fetched_at"):
            self.last_success = dt_util.parse_datetime(cached["fetched_at"])
        self.status = STATUS_CACHED
        return True

    async def async_remove_cache(self) -> None:
        await self._store.async_remove()

    # ------------------------------------------------------------------ Update

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self._fetch()
        except KitafinoCaptchaError as err:
            self._fail(STATUS_CAPTCHA, str(err))
            raise ConfigEntryAuthFailed(str(err)) from err
        except KitafinoAuthError as err:
            # Kein automatischer Neuversuch -> Reauth-Dialog, Account wird nicht gesperrt
            self._fail(STATUS_AUTH, str(err))
            raise ConfigEntryAuthFailed(str(err)) from err
        except KitafinoSessionError as err:
            self._fail(STATUS_SESSION, str(err))
            raise UpdateFailed(str(err)) from err
        except KitafinoConnectionError as err:
            self._fail(STATUS_CONNECTION, str(err))
            raise UpdateFailed(str(err)) from err
        except (KitafinoParseError, KitafinoError) as err:
            self._fail(STATUS_PARSE, str(err))
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001
            # Unerwartetes (z. B. ungewöhnliche Seitenstruktur): Status ehrlich setzen,
            # statt den letzten Status (evtl. „ok“) stehen zu lassen
            _LOGGER.exception("Unerwarteter Fehler beim Kitafino-Abruf")
            self._fail(STATUS_PARSE, f"Unerwarteter Fehler: {type(err).__name__}: {err}")
            raise UpdateFailed(str(err)) from err

        self.status = STATUS_OK
        self.last_error = None
        self.last_success = dt_util.now()
        self._store.async_delay_save(lambda: data, 5)
        return data

    def _fail(self, status: str, message: str) -> None:
        self.status = status
        self.last_error = message
        # Listener informieren, damit der Status-Sensor den Fehler zeigt,
        # obwohl die übrigen Entitäten mit dem letzten Stand weiterlaufen.
        self.hass.loop.call_soon(self.async_update_listeners)

    async def _fetch(self) -> dict[str, Any]:
        now = dt_util.now()
        old = self.data or {}
        keep_from = (now - timedelta(days=KEEP_PAST_DAYS)).date()

        page = parse_order_page(await self.client.async_fetch_order_page())
        days = merge_days(old.get("days", {}), page["days"], keep_from)

        weeks = page["weeks"] or old.get("weeks", [])
        current_kw = page["current_kw_ts"]
        next_week_fetched = old.get("next_week_fetched_at")
        next_week_attempted = old.get("next_week_attempted_at") or next_week_fetched
        next_week_ts = old.get("next_week_kw_ts")

        # Folgewoche nur alle paar Stunden abrufen (Account schonen)
        upcoming = [w["kw_ts"] for w in weeks if current_kw and w["kw_ts"] > current_kw]
        if upcoming:
            target = upcoming[0]
            hours = self.config_entry.options.get(CONF_NEXT_WEEK_HOURS, DEFAULT_NEXT_WEEK_HOURS)
            # Auch nach einem Fehlversuch erst wieder nach dem Intervall (keine Login-Serie)
            last = dt_util.parse_datetime(next_week_attempted) if next_week_attempted else None
            due = (
                self.force_next_week
                or last is None
                or (target != next_week_ts and next_week_fetched is not None)
                or now - last >= timedelta(hours=hours)
            )
            if due:
                next_week_attempted = now.isoformat()
                try:
                    nxt = parse_order_page(await self.client.async_fetch_order_page(target))
                    days = merge_days(days, nxt["days"], keep_from)
                    next_week_fetched = now.isoformat()
                    next_week_ts = target
                    self.next_week_error = None
                except KitafinoAuthError:
                    raise
                except Exception as err:  # noqa: BLE001
                    # auch Unerwartetes: die aktuelle Woche soll davon nicht kaputtgehen
                    # Aktuelle Woche ist da – Folgewoche nach dem Intervall erneut versuchen
                    self.next_week_error = str(err)
                    _LOGGER.warning("Folgewoche konnte nicht gelesen werden: %s", err)
        self.force_next_week = False

        account = page["account"]
        if account.get("balance") is None and old.get("account"):
            account["balance"] = old["account"].get("balance")

        return {
            "account": account,
            "weeks": weeks,
            "current_kw_ts": current_kw,
            "next_week_kw_ts": next_week_ts,
            "next_week_fetched_at": next_week_fetched,
            "next_week_attempted_at": next_week_attempted,
            "fetched_at": now.isoformat(),
            "days": days,
        }
