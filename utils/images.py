from __future__ import annotations

import base64
import binascii
import io
import textwrap
from dataclasses import dataclass
from functools import lru_cache

import httpx
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from services.models import Product


MAX_IMAGE_EDGE = 1024
HTTP_TIMEOUT_SECONDS = 20.0
REQUEST_HEADERS = {
    "User-Agent": "AI-Occasion-Stylist/1.0",
}
JPEG_QUALITY = 82


@dataclass(frozen=True)
class ImageAsset:
    data: bytes
    mime_type: str


def decode_base64_image(data: str, mime_type: str) -> ImageAsset:
    normalized_data = data.strip()
    normalized_mime = mime_type.strip()
    if not normalized_data:
        raise ValueError("Photo image data is required.")
    if not normalized_mime.startswith("image/"):
        raise ValueError("Photo mime type must be an image/* value.")
    return _decode_base64_image_cached(normalized_data, normalized_mime)


@lru_cache(maxsize=32)
def _decode_base64_image_cached(data: str, mime_type: str) -> ImageAsset:
    try:
        decoded = base64.b64decode(data, validate=True)
    except binascii.Error as exc:
        raise ValueError("Photo data must be valid base64.") from exc
    return normalize_image_bytes(decoded)


@lru_cache(maxsize=256)
def download_image_asset(url: str) -> ImageAsset:
    response = httpx.get(
        url,
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers=REQUEST_HEADERS,
    )
    response.raise_for_status()
    return normalize_image_bytes(response.content)


def normalize_image_bytes(data: bytes) -> ImageAsset:
    if not data:
        raise ValueError("Image data is empty.")

    try:
        image = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("Image bytes could not be parsed.") from exc

    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")

    width, height = image.size
    largest_edge = max(width, height)
    if largest_edge > MAX_IMAGE_EDGE:
        scale = MAX_IMAGE_EDGE / largest_edge
        resized = (
            max(1, int(round(width * scale))),
            max(1, int(round(height * scale))),
        )
        image = image.resize(resized, Image.Resampling.LANCZOS)

    background = Image.new("RGB", image.size, color="white")
    if image.mode == "RGBA":
        background.paste(image, mask=image.getchannel("A"))
    else:
        background.paste(image)

    output = io.BytesIO()
    background.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return ImageAsset(data=output.getvalue(), mime_type="image/jpeg")


def build_product_reference_board(
    product_references: list[tuple[str, Product, ImageAsset]],
) -> ImageAsset:
    if not product_references:
        raise ValueError("At least one product reference is required to build the reference board.")

    if len(product_references) > 5:
        raise ValueError("The product reference board supports up to five products.")

    board = Image.new("RGB", (960, 1280), color=ImageColor.getrgb("#f7efe4"))
    draw = ImageDraw.Draw(board)
    draw.rounded_rectangle((32, 24, 928, 118), radius=28, fill=ImageColor.getrgb("#fff9f0"))
    draw.text((60, 48), "Selected Product References", fill=ImageColor.getrgb("#2b241f"), font=_load_font(30))
    draw.text(
        (60, 86),
        "Use every product exactly once when styling the person.",
        fill=ImageColor.getrgb("#8a5c38"),
        font=_load_font(18),
    )

    columns = 2
    card_width = 420
    card_height = 340 if len(product_references) <= 4 else 300
    gutter_x = 28
    gutter_y = 24
    start_x = 46
    start_y = 150
    title_font = _load_font(19)
    body_font = _load_font(15)
    tag_font = _load_font(14)

    for index, (category, product, asset) in enumerate(product_references):
        column = index % columns
        row = index // columns
        x = start_x + column * (card_width + gutter_x)
        y = start_y + row * (card_height + gutter_y)

        card = Image.new("RGB", (card_width, card_height), color=ImageColor.getrgb("#fffaf3"))
        card_draw = ImageDraw.Draw(card)
        card_draw.rounded_rectangle(
            (0, 0, card_width - 1, card_height - 1),
            radius=24,
            outline=ImageColor.getrgb("#ddc8b0"),
            width=2,
        )

        source_image = Image.open(io.BytesIO(asset.data)).convert("RGB")
        fitted = ImageOps.fit(source_image, (card_width - 28, card_height - 122), method=Image.Resampling.LANCZOS)
        card.paste(fitted, (14, 14))

        tag_box_top = card_height - 98
        card_draw.rounded_rectangle(
            (18, tag_box_top, card_width - 18, card_height - 18),
            radius=18,
            fill=ImageColor.getrgb("#fff4e5"),
        )
        card_draw.text((34, tag_box_top + 14), category.upper(), fill=ImageColor.getrgb("#9e5d2b"), font=tag_font)
        name_lines = textwrap.wrap(f"{product.brand} {product.name}", width=30)
        card_draw.text((34, tag_box_top + 36), "\n".join(name_lines[:2]), fill=ImageColor.getrgb("#2b241f"), font=title_font)
        card_draw.text((34, tag_box_top + 74), product.category, fill=ImageColor.getrgb("#5d655e"), font=body_font)

        board.paste(card, (x, y))

    output = io.BytesIO()
    board.save(output, format="PNG", optimize=True)
    return normalize_image_bytes(output.getvalue())


def _load_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("Arial.ttf", size=size)
    except OSError:
        return ImageFont.load_default()
