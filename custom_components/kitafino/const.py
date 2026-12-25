"""Konstanten der Kitafino-Integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "kitafino"
VERSION: Final = "2026.12.10"

AUTH_URL: Final = "https://auth.kitafino.de/sys_k2/index.php"
LOGIN_PAGE_URL: Final = f"{AUTH_URL}?action=login"
DO_LOGIN_URL: Final = f"{AUTH_URL}?action=do_login"
DEFAULT_APP_URL: Final = "https://user.kitafino.de/sys_k2/index.php"
HOMEPAGE_URL: Final = "https://www.kitafino.de"

USER_AGENT: Final = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT: Final = 30

# Optionen
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_NEXT_WEEK_HOURS: Final = "next_week_hours"
CONF_LOW_BALANCE: Final = "low_balance"
CONF_DEADLINE_HOURS: Final = "deadline_hours"

# 45 Minuten halten die PHP-Session (3600 s) meist am Leben -> kaum neue Logins.
DEFAULT_SCAN_INTERVAL: Final = 45  # Minuten
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 240
DEFAULT_NEXT_WEEK_HOURS: Final = 6
DEFAULT_LOW_BALANCE: Final = 10.0
DEFAULT_DEADLINE_HOURS: Final = 24

# Manuelles Aktualisieren höchstens alle 5 Minuten (Account schonen)
MANUAL_REFRESH_COOLDOWN: Final = 300

# Vergangene Tage, die im Cache bleiben
KEEP_PAST_DAYS: Final = 7

STORAGE_VERSION: Final = 1

STATUS_OK: Final = "ok"
STATUS_AUTH: Final = "auth_error"
STATUS_CAPTCHA: Final = "captcha"
STATUS_CONNECTION: Final = "connection_error"
STATUS_PARSE: Final = "parse_error"
STATUS_SESSION: Final = "session_error"
STATUS_CACHED: Final = "cached"
STATUS_OPTIONS: Final = [
    STATUS_OK,
    STATUS_CACHED,
    STATUS_AUTH,
    STATUS_CAPTCHA,
    STATUS_CONNECTION,
    STATUS_PARSE,
    STATUS_SESSION,
]
