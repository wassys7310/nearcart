"""QR code generation for reservation pickup (spec P2 #20).

Renders the pickup token as an inline SVG QR so no image file needs storing
and the code works offline in the browser. Uses the `qrcode` library's SVG
path-image factory, which has no external runtime dependency beyond qrcode
itself.
"""
import io

import qrcode
import qrcode.image.svg


def qr_svg(data):
    """Returns an SVG string encoding `data`, or None on failure."""
    if not data:
        return None
    try:
        factory = qrcode.image.svg.SvgPathImage
        img = qrcode.make(data, image_factory=factory, box_size=10, border=2)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8")
    except Exception:
        return None
