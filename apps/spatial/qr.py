import segno


def generate_shelf_qr_svg(url: str) -> str:
    """Generate a crisp inline SVG QR code for a shelf's 3D location URL."""
    qr = segno.make(url, error="m")
    return qr.svg_inline(scale=3, border=1, dark="#0B1C30", light="#FFFFFF")
