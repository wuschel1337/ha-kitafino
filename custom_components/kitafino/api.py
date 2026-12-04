"""Schlanker, rein lesender Client für das Kitafino-Elternportal."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import urljoin, urlparse

import aiohttp

from .const import (
    DEFAULT_APP_URL,
    DO_LOGIN_URL,
    LOGIN_PAGE_URL,
    REQUEST_TIMEOUT,
    USER_AGENT,
)
from .parser import has_captcha, is_login_page, login_error_hint, parse_login_form

_LOGGER = logging.getLogger(__name__)


class KitafinoError(Exception):
    """Allgemeiner Fehler."""


class KitafinoConnectionError(KitafinoError):
    """Kitafino nicht erreichbar oder HTTP-Fehler."""


class KitafinoAuthError(KitafinoError):
    """Zugangsdaten abgelehnt."""


class KitafinoCaptchaError(KitafinoAuthError):
    """Kitafino verlangt ein Captcha – wird bewusst nicht umgangen."""


class KitafinoClient:
    """Eine Kitafino-Session (ein Login = ein Kind).

    Es werden ausschließlich lesende GET-Anfragen auf die Bestellseite gestellt.
    Die Session wird wiederverwendet; neu angemeldet wird nur, wenn Kitafino
    statt der Bestellseite wieder das Login-Formular liefert.
    """

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._app_url = DEFAULT_APP_URL
        self._lock = asyncio.Lock()
        self._landing_html: str | None = None
        self.login_count = 0
        self.request_count = 0

    # ------------------------------------------------------------------ intern

    async def _request(self, method: str, url: str, **kwargs) -> tuple[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Language": "de-DE,de;q=0.9",
            **kwargs.pop("headers", {}),
        }
        self.request_count += 1
        try:
            async with self._session.request(
                method,
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                **kwargs,
            ) as resp:
                text = await resp.text(errors="replace")
                if resp.status >= 400:
                    raise KitafinoConnectionError(f"HTTP {resp.status} bei {urlparse(url).path}")
                return text, str(resp.url)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise KitafinoConnectionError(f"Kitafino nicht erreichbar: {err}") from err

    def _remember_app_url(self, final_url: str) -> None:
        parsed = urlparse(final_url)
        host = parsed.hostname or ""
        if host.endswith("kitafino.de") and not host.startswith("auth.") and parsed.path.endswith(
            "index.php"
        ):
            self._app_url = f"{parsed.scheme}://{host}{parsed.path}"

    async def _login(self) -> str:
        """Anmelden. Liefert das HTML der Seite nach dem Login."""
        self.login_count += 1
        _LOGGER.debug("Kitafino: melde an")
        self._session.cookie_jar.clear()

        post_url = DO_LOGIN_URL
        fields: dict[str, str] = {}
        user_field, pass_field = "benutzername", "passwort"
        referer = LOGIN_PAGE_URL
        try:
            page, page_url = await self._request("GET", LOGIN_PAGE_URL)
            if has_captcha(page):
                raise KitafinoCaptchaError("Kitafino verlangt ein Captcha")
            if (form := parse_login_form(page)) is not None:
                fields = form["fields"]
                user_field, pass_field = form["user_field"], form["pass_field"]
                if form["action"]:
                    post_url = urljoin(page_url, form["action"])
                referer = page_url
        except KitafinoConnectionError:
            _LOGGER.debug("Login-Seite nicht lesbar, nutze direkten Login-Endpunkt")

        fields[user_field] = self._username
        fields[pass_field] = self._password

        html, final_url = await self._request(
            "POST", post_url, data=fields, headers={"Referer": referer}
        )
        if is_login_page(html):
            if has_captcha(html):
                raise KitafinoCaptchaError("Kitafino verlangt ein Captcha")
            hint = login_error_hint(html)
            raise KitafinoAuthError(
                "Kitafino hat die Anmeldung abgelehnt" + (f" ({hint})" if hint else "")
            )
        self._remember_app_url(final_url)
        return html

    # ---------------------------------------------------------------- öffentlich

    async def async_validate(self) -> str:
        """Einmal anmelden (Config-Flow). Liefert die Startseite nach Login."""
        async with self._lock:
            html = await self._login()
            self._landing_html = html
            return html

    async def async_fetch_order_page(self, kw_ts: int | None = None) -> str:
        """Bestellseite (aktuelle oder bestimmte Woche) holen."""
        async with self._lock:
            # Nach dem Login liefert Kitafino direkt die aktuelle Bestellwoche –
            # diese Seite einmalig wiederverwenden spart eine Anfrage.
            if kw_ts is None and self._landing_html is not None:
                html, self._landing_html = self._landing_html, None
                if "order_table" in html:
                    return html

            url = f"{self._app_url}?action=bestellen"
            if kw_ts is not None:
                url += f"&kw_ts={kw_ts}"

            html, final_url = await self._request("GET", url)
            if not is_login_page(html):
                self._remember_app_url(final_url)
                return html

            _LOGGER.debug("Kitafino-Session abgelaufen, melde neu an")
            await self._login()
            url = f"{self._app_url}?action=bestellen" + (
                f"&kw_ts={kw_ts}" if kw_ts is not None else ""
            )
            html, _ = await self._request("GET", url)
            if is_login_page(html):
                raise KitafinoAuthError("Session nach erneutem Login ungültig")
            return html
