from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
from bs4 import BeautifulSoup


BASE_URL = "https://www.snitch.co.in"
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "services" / "data" / "snitch_catalog.json"
CATEGORY_COLLECTIONS = {
    "shirt": [
        "shirts",
        "snitch-luxe",
        "snitch-luxe-collection",
        "statement-shirt-1",
        "celebration-shirts",
    ],
    "trousers": [
        "formal-trousers",
        "formal-trouser-new",
        "bottomwear-new",
        "korean-pants",
        "pants",
    ],
    "blazer": ["suits-blazer"],
    "shoes": ["shoes"],
    "bag": ["bags"],
    "accessories": ["accessories"],
}
ITEMS_PER_CATEGORY = 12
CATEGORY_PRODUCT_TYPES = {
    "shirt": {"shirts"},
    "trousers": {"trousers"},
    "blazer": {"blazers"},
    "shoes": {"shoes"},
    "bag": {"bags"},
    "accessories": {"accessories"},
}


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _extract_description(body_html: str) -> str:
    text = BeautifulSoup(body_html or "", "html.parser").get_text(" ", strip=True)
    return _clean_text(text)


def _extract_image_url(product: dict) -> str:
    images = product.get("images") or []
    if not images:
        return ""
    first = images[0]
    if isinstance(first, dict):
        return str(first.get("src") or first.get("url") or "").strip()
    return str(first).strip()


def _extract_price(product: dict) -> float | None:
    prices = []
    for variant in product.get("variants") or []:
        raw = variant.get("price")
        if raw in (None, ""):
            continue
        prices.append(float(raw))
    return min(prices) if prices else None


def _matches_category(product: dict, category: str) -> bool:
    product_type = _clean_text(str(product.get("product_type") or "")).lower()
    if not product_type:
        return True
    return product_type in CATEGORY_PRODUCT_TYPES[category]


def _fetch_products(client: httpx.Client, category: str, collection_handle: str) -> list[dict[str, object]]:
    response = client.get(f"/collections/{collection_handle}/products.json?limit={ITEMS_PER_CATEGORY}")
    response.raise_for_status()
    payload = response.json()
    products = payload.get("products")
    if not isinstance(products, list) or len(products) < 3:
        raise ValueError(
            f"Snitch collection '{collection_handle}' returned fewer than 3 products for category '{category}'."
        )

    normalized: list[dict[str, object]] = []
    for product in products:
        if not isinstance(product, dict):
            continue
        if not _matches_category(product, category):
            continue
        handle = str(product.get("handle") or "").strip()
        title = _clean_text(str(product.get("title") or ""))
        brand = _clean_text(str(product.get("vendor") or ""))
        description = _extract_description(str(product.get("body_html") or ""))
        image_url = _extract_image_url(product)
        price = _extract_price(product)
        if not handle or not title or not brand or not description or not image_url or price is None:
            continue
        normalized.append(
            {
                "name": title,
                "brand": brand,
                "price": round(price, 2),
                "description": description,
                "product_url": f"{BASE_URL}/products/{handle}",
                "image_url": image_url,
                "category": category,
            }
        )

    if len(normalized) < 3:
        raise ValueError(f"Snitch collection '{collection_handle}' did not yield 3 valid products for '{category}'.")
    return normalized


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    all_products: list[dict[str, object]] = []
    seen_urls: set[str] = set()
    with httpx.Client(base_url=BASE_URL, timeout=20.0, follow_redirects=True) as client:
        for category, collection_handles in CATEGORY_COLLECTIONS.items():
            category_count_before = len(all_products)
            for collection_handle in collection_handles:
                for product in _fetch_products(client, category, collection_handle):
                    product_url = str(product["product_url"])
                    if product_url in seen_urls:
                        continue
                    seen_urls.add(product_url)
                    all_products.append(product)
            category_count = len(all_products) - category_count_before
            if category_count < 3:
                raise ValueError(f"Category '{category}' yielded fewer than 3 valid Snitch products.")

    OUTPUT_PATH.write_text(json.dumps(all_products, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(all_products)} Snitch catalog products to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
