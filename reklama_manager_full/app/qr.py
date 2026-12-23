"""Local SVG QR-code rendering for short-lived Telegram MTProto login tokens."""
from __future__ import annotations

import base64
import io

import qrcode
from qrcode.image.svg import SvgPathImage


def telegram_qr_data_uri(login_url: str) -> str:
    """Render a Telegram login URI as an inline SVG data URI.

    QR login tokens are bearer credentials. Rendering is deliberately local;
    this function never contacts an external QR-image provider.
    """
    if not isinstance(login_url, str) or not login_url.startswith("tg://login?token="):
        raise ValueError("Telegram QR login URL formati yaroqsiz.")
    code = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    code.add_data(login_url)
    code.make(fit=True)
    image = code.make_image(image_factory=SvgPathImage)
    output = io.BytesIO()
    image.save(output)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
