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


class KitafinoUnsafeTargetError(KitafinoError):
    """Zugangsdaten sollten an eine Adresse außerhalb von Kitafino gehen – abgebrochen."""


_REDIRECTS = (301, 302, 303, 307, 308)
_MAX_REDIRECTS = 5


def is_kitafino_host(host: str | None) -> bool:
    """True nur für kitafino.de selbst und echte Subdomains (nicht fakekitafino.de)."""
    host = (host or "").lower().rstrip(".")
    return host == "kitafino.de" or host.endswith(".kitafino.de")


def is_safe_url(url: str) -> bool:
    """HTTPS und ein Kitafino-Host – nur dorthin dürfen Zugangsdaten gehen."""
    parsed = urlparse(url)
    return parsed.scheme == "https" and is_kitafino_host(parsed.hostname)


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
        _status, text, final_url, _location = await self._send(method, url, **kwargs)
        return text, final_url

    async def _send(
        self, method: str, url: str, *, allow_redirects: bool = True, **kwargs
    ) -> tuple[int, str, str, str | None]:
        """Anfrage senden. Liefert Status, Text, End-Adresse und ggf. Weiterleitungsziel."""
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
                allow_redirects=allow_redirects,
                **kwargs,
            ) as resp:
                text = await resp.text(errors="replace")
                if resp.status >= 400:
                    raise KitafinoConnectionError(f"HTTP {resp.status} bei {urlparse(url).path}")
                location = None
                if not allow_redirects and resp.status in _REDIRECTS:
                    location = resp.headers.get("Location")
                return resp.status, text, str(resp.url), location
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
        if is_safe_url(final_url) and ("order_table" in html or 'id="joy2"' in html):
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
                    candidate = urljoin(page_url, form["action"])
                    if is_safe_url(candidate):
                        post_url = candidate
                    else:
                        # Formular zeigt nach außerhalb: fest hinterlegten Endpunkt nehmen
                        _LOGGER.warning(
                            "Kitafino-Login-Formular zeigt auf fremde Adresse (%s) – "
                            "nutze den bekannten Login-Endpunkt",
                            urlparse(candidate).hostname,
                        )
                if is_safe_url(page_url):
                    referer = page_url
        except KitafinoConnectionError:
            _LOGGER.debug("Login-Seite nicht lesbar, nutze direkten Login-Endpunkt")

        fields[user_field] = self._username
        fields[pass_field] = self._password

        html, final_url = await self._post_credentials(post_url, fields, referer)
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

    async def _post_credentials(
        self, url: str, fields: dict[str, str], referer: str
    ) -> tuple[str, str]:
        """Login-POST mit selbst verfolgten Weiterleitungen.

        Zugangsdaten gehen nur per HTTPS an Kitafino-Hosts. Jede Weiterleitung
        wird vor dem Folgen geprüft – auch eine, die ohne Formulardaten weitergeht.
        """
        method: str = "POST"
        data: dict[str, str] | None = fields
        for _ in range(_MAX_REDIRECTS + 1):
            if not is_safe_url(url):
                raise KitafinoUnsafeTargetError(
                    f"Login-Ziel {urlparse(url).hostname or url} ist keine Kitafino-Adresse "
                    "– Zugangsdaten wurden nicht gesendet"
                )
            kwargs: dict = {"headers": {"Referer": referer}}
            if data is not None:
                kwargs["data"] = data
            status, text, final_url, location = await self._send(
                method, url, allow_redirects=False, **kwargs
            )
            if status not in _REDIRECTS or not location:
                return text, final_url
            referer, url = url, urljoin(url, location)
            if status in (301, 302, 303):
                # Wie ein Browser: danach als GET ohne Formulardaten weiter
                method, data = "GET", None
        raise KitafinoConnectionError("Zu viele Weiterleitungen beim Kitafino-Login")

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
