"""Master-key representation helpers shared by startup and tests."""
from __future__ import annotations
import base64


def decode_master_key(raw_value: str | None) -> bytes:
    """Decode a 32-byte key from legacy hex or documented URL-safe Base64.

    The returned bytes are the cryptographic key itself. Accepting both text
    encodings avoids accidental key rotation for existing Termux installations.
    """
    raw = str(raw_value or '').strip()
    if not raw:
        raise RuntimeError('APP_MASTER_KEY sozlanmagan. Mavjud .env faylini tekshiring.')
    if len(raw) == 64 and all(ch in '0123456789abcdefABCDEF' for ch in raw):
        try:
            key = bytes.fromhex(raw)
        except ValueError as exc:
            raise RuntimeError('APP_MASTER_KEY hex formatida noto‘g‘ri.') from exc
    else:
        try:
            key = base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))
        except Exception as exc:
            raise RuntimeError('APP_MASTER_KEY 64 belgili hex yoki 32 baytli Base64 formatida bo‘lishi kerak.') from exc
    if len(key) != 32:
        raise RuntimeError('APP_MASTER_KEY 32 baytni ifodalashi kerak.')
    return key
