"""Boot-logo conversion for UVTools2 Desktop.

The radio stores the boot logo as 8 pages x 128 columns, LSB at the top, the
same layout the web tool uses (1024 bytes).
"""

from __future__ import annotations

from PIL import Image

LOGO_WIDTH = 128
LOGO_HEIGHT = 64
LOGO_BITMAP_SIZE = 1024


def image_to_bitmap(image: Image.Image, threshold: int = 128,
                    invert: bool = False) -> bytes:
    """Fit an image on a white 128x64 canvas, threshold it, pack to ST7565."""
    image = image.convert("RGB")
    # Preserve aspect ratio and letterbox with white, like the web canvas.
    scale = min(LOGO_WIDTH / image.width, LOGO_HEIGHT / image.height)
    draw_w = max(1, round(image.width * scale))
    draw_h = max(1, round(image.height * scale))
    resized = image.resize((draw_w, draw_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (LOGO_WIDTH, LOGO_HEIGHT), (255, 255, 255))
    x = (LOGO_WIDTH - draw_w) // 2
    y = (LOGO_HEIGHT - draw_h) // 2
    canvas.paste(resized, (x, y))

    gray = canvas.convert("L")
    pixels = gray.load()
    bitmap = bytearray(LOGO_BITMAP_SIZE)

    for page in range(8):
        for column in range(LOGO_WIDTH):
            value = 0
            for bit in range(8):
                row = page * 8 + bit
                on = pixels[column, row] < threshold
                if invert:
                    on = not on
                if on:
                    value |= 1 << bit
            bitmap[page * LOGO_WIDTH + column] = value

    return bytes(bitmap)


def bitmap_to_image(bitmap: bytes) -> Image.Image:
    """Render a 1024-byte ST7565 bitmap as a black-on-white PIL image."""
    if len(bitmap) < LOGO_BITMAP_SIZE:
        bitmap = bitmap.ljust(LOGO_BITMAP_SIZE, b"\x00")

    image = Image.new("RGB", (LOGO_WIDTH, LOGO_HEIGHT), (255, 255, 255))
    pixels = image.load()
    for page in range(8):
        for column in range(LOGO_WIDTH):
            byte = bitmap[page * LOGO_WIDTH + column]
            for bit in range(8):
                if byte & (1 << bit):
                    pixels[column, page * 8 + bit] = (0, 0, 0)
    return image


def logo_bitmap_from_dump(dump: bytes, header_size: int = 8) -> bytes:
    """Extract the 1024-byte bitmap from a logo EEPROM dump."""
    start = header_size
    end = start + LOGO_BITMAP_SIZE
    if len(dump) < end:
        raise ValueError("Logo dump is too short")
    return dump[start:end]
