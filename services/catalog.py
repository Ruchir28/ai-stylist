from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from config import Settings
from services.models import Product


logger = logging.getLogger("ai_stylist.catalog")
CATALOG_PATH = Path(__file__).resolve().parent / "data" / "snitch_catalog.json"
PREMIUM_HINT_TOKENS = {"luxe", "luxury", "premium", "elevated", "editorial", "rich", "sharp"}
PREMIUM_PRODUCT_TOKENS = {
    "luxe",
    "jacquard",
    "embroidered",
    "embroidery",
    "linen",
    "herringbone",
    "gurkha",
    "pleated",
    "textured",
    "popover",
    "legacy",
}


def _tokenize(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {token for token in cleaned.split() if len(token) > 1}


def _clean_text(text: str) -> str:
    return " ".join(text.split())


@lru_cache(maxsize=1)
def _load_catalog(path: str) -> dict[str, list[Product]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Catalog file must contain a JSON array.")

    grouped: dict[str, list[Product]] = defaultdict(list)
    for item in raw:
        product = Product.model_validate(item)
        grouped[product.category].append(product)

    return dict(grouped)


class CatalogProductSearchService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._catalog = _load_catalog(str(CATALOG_PATH))

    def search(self, category: str, search_hint: str, limit: int = 4) -> list[Product]:
        if limit not in (3, 4):
            raise ValueError("search_products must return exactly 3 or 4 products.")

        logger.info("catalog search start category=%s limit=%d", category, limit)
        available = list(self._catalog.get(category, []))
        if len(available) < 3:
            raise ValueError(f"Snitch catalog does not have enough products for category '{category}'.")

        preferred_brands = self._preferred_brands_from_hint(search_hint)
        if preferred_brands:
            available = [product for product in available if product.brand.lower() in preferred_brands]
            if len(available) < 3:
                raise ValueError(
                    f"Snitch catalog cannot satisfy preferred brands {sorted(preferred_brands)} for category '{category}'."
                )

        ranked = sorted(
            available,
            key=lambda product: self._score_product(product, search_hint),
            reverse=True,
        )
        selected = ranked[:limit]
        if len(selected) < 3:
            raise ValueError(f"Snitch catalog returned fewer than 3 products for category '{category}'.")

        logger.info("catalog search success category=%s available=%d returned=%d", category, len(available), len(selected))
        return selected

    @staticmethod
    def _preferred_brands_from_hint(search_hint: str) -> set[str]:
        hint = search_hint.strip()
        match = re.search(r"preferred brands\s+(.*?)(?:\s+Snitch catalog snapshot|$)", hint, re.IGNORECASE)
        if not match:
            return set()
        return {
            _clean_text(brand).lower()
            for brand in match.group(1).split(",")
            if _clean_text(brand)
        }

    @staticmethod
    def _score_product(product: Product, search_hint: str) -> tuple[int, int, float, str]:
        query_tokens = _tokenize(search_hint)
        product_tokens = _tokenize(f"{product.name} {product.brand} {product.description}")
        overlap = len(query_tokens & product_tokens)
        shirt_bonus = 2 if "shirt" in query_tokens and product.category == "shirt" else 0
        tailored_bonus = 2 if "tailored" in query_tokens and "tailored" in product_tokens else 0
        occasion_bonus = 1 if query_tokens & {"formal", "dinner", "office", "party", "festive"} & product_tokens else 0
        premium_bonus = 0
        if query_tokens & PREMIUM_HINT_TOKENS and product_tokens & PREMIUM_PRODUCT_TOKENS:
            premium_bonus = 3
        if product.category == "trousers" and query_tokens & {"formal", "dinner", "party", "elevated"}:
            premium_bonus += len(product_tokens & {"luxe", "linen", "herringbone", "gurkha", "pleated"})
        return (
            overlap + shirt_bonus + tailored_bonus + occasion_bonus + premium_bonus,
            premium_bonus,
            -product.price,
            product.product_url,
        )
