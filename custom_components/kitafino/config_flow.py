"""Config-Flow: Einrichtung, Reauth, Neukonfiguration und Optionen."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import (
    KitafinoAuthError,
    KitafinoCaptchaError,
    KitafinoClient,
    KitafinoConnectionError,
    KitafinoUnsafeTargetError,
    new_cookie_jar,
)
from .const import (
    CONF_DEADLINE_HOURS,
    CONF_LOW_BALANCE,
    CONF_NEXT_WEEK_HOURS,
    CONF_SCAN_INTERVAL,
    DEFAULT_DEADLINE_HOURS,
    DEFAULT_LOW_BALANCE,
    DEFAULT_NEXT_WEEK_HOURS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .parser import KitafinoParseError, parse_account_page

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD, autocomplete="current-password")
)
USER_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT, autocomplete="username")
)


async def _validate(hass, username: str, password: str) -> dict[str, Any]:
    """Genau ein Login. Liefert Kontodaten (Name, Kundennummer).

    Ein Login allein reicht nicht: Werden keine Kontodaten erkannt, wird
    nichts eingerichtet (KitafinoParseError).
    """
    session = async_create_clientsession(hass, cookie_jar=new_cookie_jar())
    client = KitafinoClient(session, username, password)
    html = await client.async_validate()
    if "order_table" not in html and "joy2" not in html:
        html = await client.async_fetch_order_page()
    return parse_account_page(html)


class KitafinoConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _try(self, user_input: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
        errors: dict[str, str] = {}
        try:
            account = await _validate(
                self.hass, user_input[CONF_USERNAME].strip(), user_input[CONF_PASSWORD]
            )
            return account, errors
        except KitafinoCaptchaError:
            errors["base"] = "captcha"
        except KitafinoAuthError:
            errors["base"] = "invalid_auth"
        except KitafinoConnectionError:
            errors["base"] = "cannot_connect"
        except KitafinoUnsafeTargetError:
            errors["base"] = "unsafe_target"
        except KitafinoParseError:
            errors["base"] = "invalid_response"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unerwarteter Fehler bei der Kitafino-Anmeldung")
            errors["base"] = "unknown"
        return None, errors

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            account, errors = await self._try(user_input)
            if account is not None:
                uid = account.get("customer_id") or user_input[CONF_USERNAME].strip().lower()
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_configured()
                first = (account.get("name") or "").split(" ")[0]
                title = f"Kitafino {first}".strip() if first else "Kitafino"
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_USERNAME: user_input[CONF_USERNAME].strip(),
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): USER_SELECTOR,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_USERNAME: entry.data[CONF_USERNAME], CONF_PASSWORD: user_input[CONF_PASSWORD]}
            account, errors = await self._try(data)
            if account is not None:
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            account, errors = await self._try(user_input)
            if account is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME].strip(),
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): USER_SELECTOR,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return KitafinoOptionsFlow()


class KitafinoOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_NEXT_WEEK_HOURS: int(user_input[CONF_NEXT_WEEK_HOURS]),
                    CONF_LOW_BALANCE: float(user_input[CONF_LOW_BALANCE]),
                    CONF_DEADLINE_HOURS: int(user_input[CONF_DEADLINE_HOURS]),
                }
            )
        opts = self.config_entry.options

        def num(minimum, maximum, step, unit):
            return selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=minimum, max=maximum, step=step, unit_of_measurement=unit,
                    mode=selector.NumberSelectorMode.BOX,
                )
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): num(MIN_SCAN_INTERVAL, MAX_SCAN_INTERVAL, 5, "min"),
                vol.Required(
                    CONF_NEXT_WEEK_HOURS,
                    default=opts.get(CONF_NEXT_WEEK_HOURS, DEFAULT_NEXT_WEEK_HOURS),
                ): num(1, 24, 1, "h"),
                vol.Required(
                    CONF_LOW_BALANCE, default=opts.get(CONF_LOW_BALANCE, DEFAULT_LOW_BALANCE)
                ): num(0, 200, 0.5, "€"),
                vol.Required(
                    CONF_DEADLINE_HOURS,
                    default=opts.get(CONF_DEADLINE_HOURS, DEFAULT_DEADLINE_HOURS),
                ): num(1, 168, 1, "h"),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
