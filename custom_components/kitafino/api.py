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


class KitafinoSessionError(KitafinoError):
    """Login klappt, aber die Sitzung wird nicht gehalten (kein Passwortproblem)."""


def new_cookie_jar() -> aiohttp.CookieJar:
    """Cookie-Jar wie ein Browser: Werte unverändert zurücksenden.

    aiohttp setzt Cookie-Werte sonst in Anführungszeichen (quote_cookie=True);
    ein PHP-Server erkennt so veränderte Werte unter Umständen nicht wieder.
    """
    return aiohttp.CookieJar(quote_cookie=False)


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
        # Adresse der Bestellseite: wird aus der Seite übernommen, die Kitafino
        # nach dem Login tatsächlich liefert (Host nicht fest annehmen).
        self._page_url = DEFAULT_APP_URL
        self.portal_host: str | None = None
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
        # Kitafino setzt PHPSESSID mehrfach: die angemeldete Sitzung domainweit
        # (kitafino.de) und zusätzlich je Host eine eigene. Ein Browser sendet beide,
        # die ältere domainweite zuerst, und PHP nimmt die erste. aiohttp sendet pro
        # Name nur einen Wert (den spezifischsten) – daher den domainweiten vorziehen.
        if own := self._browser_cookies(urlparse(url).hostname or ""):
            kwargs["cookies"] = own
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

    def _browser_cookies(self, host: str) -> dict[str, str]:
        """Je Cookie-Name den Wert mit der breitesten passenden Domain."""
        chosen: dict[str, tuple[int, str]] = {}
        for c in self._session.cookie_jar:
            domain = (c["domain"] or "").lstrip(".")
            if not domain or not (host == domain or host.endswith("." + domain)):
                continue
            if c.key not in chosen or len(domain) < chosen[c.key][0]:
                chosen[c.key] = (len(domain), c.value)
        return {name: value for name, (_, value) in chosen.items()}

    @property
    def cookie_info(self) -> list[str]:
        """Namen und Domains der gespeicherten Cookies (ohne Werte) für die Diagnose."""
        return sorted(
            f"{c.key}@{c['domain'] or '(host)'}{c['path'] or ''}" for c in self._session.cookie_jar
        )

    def _remember_page(self, html: str, final_url: str) -> None:
        """Adresse merken, unter der die Bestellseite wirklich ausgeliefert wurde."""
        host = urlparse(final_url).hostname or ""
        if host.endswith("kitafino.de") and ("order_table" in html or 'id="joy2"' in html):
            self._page_url = final_url
            self.portal_host = host

    def _order_url(self, kw_ts: int | None) -> str:
        url = urljoin(self._page_url, "index.php?action=bestellen")
        return url + (f"&kw_ts={kw_ts}" if kw_ts is not None else "")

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
        self._remember_page(html, final_url)
        _LOGGER.debug("Kitafino: angemeldet, Bestellseite auf %s", self.portal_host)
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

            html, final_url = await self._request("GET", self._order_url(kw_ts))
            if not is_login_page(html):
                self._remember_page(html, final_url)
                return html

            _LOGGER.debug("Kitafino-Session abgelaufen, melde neu an")
            landing = await self._login()
            # Die Seite direkt nach dem Login ist bereits die aktuelle Bestellwoche
            if kw_ts is None and "order_table" in landing:
                return landing

            html, final_url = await self._request("GET", self._order_url(kw_ts))
            if is_login_page(html):
                # Zugangsdaten stimmen (Login war erfolgreich) – kein Reauth auslösen
                raise KitafinoSessionError(
                    "Login erfolgreich, aber Kitafino hält die Sitzung nicht"
                )
            self._remember_page(html, final_url)
            return html
