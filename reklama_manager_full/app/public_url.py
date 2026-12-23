"""Validation helpers for public Telegram Web App URLs."""
from __future__ import annotations

from urllib.parse import urlsplit


def normalize_public_app_url(value: str | None) -> str:
    """Return a safe HTTPS origin for Telegram WebApp buttons, or an empty string.

    Telegram rejects malformed/non-HTTPS WebApp URLs at send time with
    BUTTON_URL_INVALID. Placeholder hosts are also rejected so a fresh install
    cannot accidentally publish an example.com button.
    """
    raw = str(value or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return ""
    try:
        parsed = urlsplit(raw)
        hostname = (parsed.hostname or "").lower().rstrip(".")
        # APP_URL is an origin, not an arbitrary route/query/fragment.
        if parsed.scheme.lower() != "https" or not hostname:
            return ""
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            return ""
        if parsed.path not in ("", "/"):
            return ""
        port = parsed.port
        if port is not None and not (1 <= port <= 65535):
            return ""
        if hostname in {"localhost", "example.com", "www.example.com", "your-domain.example"}:
            return ""
        if hostname.endswith((".example", ".invalid", ".test", ".localhost", ".local")):
            return ""
        if "." not in hostname:
            return ""
        # Reject loopback/private IP literals; public domain names (including
        # Cloudflare quick-tunnel hosts) are accepted.
        try:
            import ipaddress
            ip = ipaddress.ip_address(hostname)
            if not ip.is_global:
                return ""
        except ValueError:
            pass
        netloc = parsed.netloc.lower()
        return f"https://{netloc}"
    except (TypeError, ValueError):
        return ""


def valid_telegram_invite_url(value: str | None) -> str:
    """Accept only HTTPS t.me invite/public-chat URLs for campaign join buttons."""
    raw = str(value or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return ""
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() != "t.me":
            return ""
        if parsed.username or parsed.password or not parsed.path or parsed.path == "/":
            return ""
        if parsed.port not in (None, 443):
            return ""
        return f"https://t.me{parsed.path}"
    except (TypeError, ValueError):
        return ""
