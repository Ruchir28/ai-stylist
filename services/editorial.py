from __future__ import annotations

import hashlib
import logging
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed

from services.gemini import GeminiJsonService
from services.models import EditorialBlock, EditorialResult, Product
from utils.images import (
    ImageAsset,
    build_product_reference_board,
    decode_base64_image,
    download_image_asset,
)


logger = logging.getLogger("editorial")


class EditorialService:
    def __init__(self, gemini_service: GeminiJsonService) -> None:
        self._gemini = gemini_service
        self._result_cache: OrderedDict[str, EditorialResult] = OrderedDict()
        self._cache_limit = 48

    def generate(
        self,
        selected_outfit: dict[str, Product],
        style_profile: dict[str, object],
        occasion: str,
        reasoning: str,
    ) -> EditorialResult:
        if not selected_outfit:
            raise ValueError("Selected outfit is required for editorial generation.")

        photo_base64 = str(style_profile.get("photo_base64", "")).strip()
        photo_mime_type = str(style_profile.get("photo_mime_type", "")).strip()
        if not photo_base64 or not photo_mime_type:
            raise ValueError("The uploaded person photo is required for editorial generation.")

        ordered_products = sorted(selected_outfit.items(), key=lambda item: item[0])
        product_lines = [
            f"- {category}: {product.brand} / {product.name} / {product.description} / INR {product.price}"
            for category, product in ordered_products
        ]
        image_product_lines = [
            f"- {category}: {product.brand} / {product.name} / {product.description}"
            for category, product in ordered_products
        ]
        guidance = str(style_profile.get("style_guidance", "")).strip()
        cache_key = self._build_cache_key(
            occasion=occasion,
            reasoning=reasoning,
            guidance=guidance,
            photo_base64=photo_base64,
            ordered_products=ordered_products,
        )
        cached = self._result_cache.get(cache_key)
        if cached is not None:
            self._result_cache.move_to_end(cache_key)
            logger.info("Editorial cache hit for %s.", occasion)
            return cached.model_copy(deep=True)

        person_photo = decode_base64_image(photo_base64, photo_mime_type)
        with ThreadPoolExecutor(max_workers=1) as pool:
            product_asset_future = pool.submit(self._download_product_reference_assets, ordered_products)
            text_payload = self._gemini.generate_json(
                self._build_text_prompt(
                    occasion=occasion,
                    reasoning=reasoning,
                    guidance=guidance,
                    product_lines=product_lines,
                ),
                seed=self._build_text_seed(occasion, reasoning, ordered_products),
            )
            product_reference_assets = product_asset_future.result()

        copy_text = str(text_payload.get("copy", "")).strip()
        if not copy_text:
            raise ValueError("Gemini editorial output is missing the required text block.")

        image_prompt = self._build_image_prompt(
            occasion=occasion,
            guidance=guidance,
            product_lines=image_product_lines,
        )
        product_reference_board = build_product_reference_board(product_reference_assets)
        image_reference_assets = [
            ("Locked identity reference: uploaded person photo", person_photo),
            ("Combined product board for the selected outfit", product_reference_board),
        ]
        image_base64, image_mime_type = self._gemini.generate_image(
            image_prompt,
            image_reference_assets,
            seed=self._build_image_seed(
                occasion=occasion,
                guidance=guidance,
                person_photo=person_photo,
                ordered_products=ordered_products,
            ),
        )

        logger.info("Editorial image generated with %d reference images.", len(image_reference_assets))
        result = EditorialResult(
            blocks=[
                EditorialBlock(type="text", content=copy_text),
                EditorialBlock(type="image", content=image_base64, mime_type=image_mime_type),
            ]
        )
        self._result_cache[cache_key] = result.model_copy(deep=True)
        self._result_cache.move_to_end(cache_key)
        if len(self._result_cache) > self._cache_limit:
            self._result_cache.popitem(last=False)
        return result

    @staticmethod
    def _build_text_prompt(
        *,
        occasion: str,
        reasoning: str,
        guidance: str,
        product_lines: list[str],
    ) -> str:
        return (
            "Return strict JSON with key copy.\n"
            "Write one sharp editorial text block for a styling workspace. "
            "Use only the supplied products. Do not invent products or categories.\n"
            f"Occasion: {occasion}\n"
            f"Reasoning: {reasoning}\n"
            f"Style guidance: {guidance if guidance else 'none'}\n"
            "Selected outfit:\n"
            + "\n".join(product_lines)
        )

    @staticmethod
    def _build_image_prompt(
        *,
        occasion: str,
        guidance: str,
        product_lines: list[str],
    ) -> str:
        return (
            "Create one photorealistic fashion editorial image.\n"
            "The first image is the locked identity reference. Keep the exact same person, not a similar person.\n"
            "Preserve the person's face shape, eyes, nose, lips, eyebrows, skin tone, hairline, hairstyle, and overall age presentation.\n"
            "Preserve the person's body proportions and natural frame. Do not make the person slimmer, taller, shorter, younger, older, or a different ethnicity.\n"
            "Use the remaining images only as product references for the outfit. Change the outfit and styling, but keep the same person identity.\n"
            "Use only the referenced products and categories. Each referenced category must appear once. Do not invent extra garments, extra accessories, or substitute a different product.\n"
            "Preserve each selected product's visible color, color blocking, fabric texture, material finish, pattern, print, wash, embroidery, trim, and hardware details.\n"
            "Do not recolor products, simplify textures, remove patterns, change fabric type, or replace matte finishes with shiny ones. If the product board and styling instinct conflict, follow the product board.\n"
            "Keep the garment construction close to the selected products: preserve sleeve length, neckline, hemline, footwear shape, bag shape, and overall silhouette.\n"
            "Keep anatomy realistic: no warped limbs, no oversized head, no distorted hands or feet, no duplicate body parts, no duplicated garments.\n"
            "Keep grooming natural and close to the source photo: no dramatic makeup changes, no haircut change, no beard change, no beauty-filter look.\n"
            "Prefer a vertical premium editorial composition with the full outfit visible. If the source framing makes that difficult, expand the frame naturally without changing the person's identity or proportions.\n"
            "Use a clean light-cream editorial background with soft depth and minimal distraction. Avoid stark white, dark, noisy, or highly saturated backgrounds.\n"
            "Do not add text overlays, split panels, collage layouts, other people, or background props that distract from the outfit.\n"
            "The second image is a compact board containing every selected product. Read it carefully and use each product once.\n"
            f"Occasion: {occasion}\n"
            f"Style guidance: {guidance if guidance else 'none'}\n"
            "Selected outfit:\n"
            + "\n".join(product_lines)
        )

    @staticmethod
    def _download_product_reference_assets(
        ordered_products: list[tuple[str, Product]],
    ) -> list[tuple[str, Product, ImageAsset]]:
        def _download_one(category: str, product: Product) -> tuple[str, Product, ImageAsset]:
            return (category, product, download_image_asset(product.image_url))

        product_reference_assets: list[tuple[str, Product, ImageAsset]] = []
        with ThreadPoolExecutor(max_workers=len(ordered_products)) as pool:
            futures = {
                pool.submit(_download_one, category, product): category
                for category, product in ordered_products
            }
            for future in as_completed(futures):
                category_key = futures[future]
                try:
                    product_reference_assets.append(future.result())
                except Exception as exc:
                    raise ValueError(f"Failed to fetch the product image for {category_key}.") from exc

        category_order = {category: index for index, (category, _) in enumerate(ordered_products)}
        product_reference_assets.sort(key=lambda item: category_order[item[0]])
        return product_reference_assets

    @staticmethod
    def _build_text_seed(
        occasion: str,
        reasoning: str,
        ordered_products: list[tuple[str, Product]],
    ) -> int:
        seed_source = "|".join(
            [
                occasion.strip(),
                reasoning.strip(),
                *[
                    f"{category}:{product.brand}:{product.name}:{product.product_url}"
                    for category, product in ordered_products
                ],
            ]
        )
        return int(hashlib.sha256(seed_source.encode("utf-8")).hexdigest()[:8], 16)

    @staticmethod
    def _build_image_seed(
        *,
        occasion: str,
        guidance: str,
        person_photo: ImageAsset,
        ordered_products: list[tuple[str, Product]],
    ) -> int:
        digest = hashlib.sha256()
        digest.update(occasion.strip().encode("utf-8"))
        digest.update(b"|")
        digest.update(guidance.strip().encode("utf-8"))
        digest.update(b"|")
        digest.update(person_photo.data)
        for category, product in ordered_products:
            digest.update(b"|")
            digest.update(category.encode("utf-8"))
            digest.update(b":")
            digest.update(product.product_url.encode("utf-8"))
        return int(digest.hexdigest()[:8], 16)

    @staticmethod
    def _build_cache_key(
        *,
        occasion: str,
        reasoning: str,
        guidance: str,
        photo_base64: str,
        ordered_products: list[tuple[str, Product]],
    ) -> str:
        digest = hashlib.sha256()
        digest.update(occasion.strip().encode("utf-8"))
        digest.update(b"|")
        digest.update(reasoning.strip().encode("utf-8"))
        digest.update(b"|")
        digest.update(guidance.strip().encode("utf-8"))
        digest.update(b"|")
        digest.update(photo_base64.encode("utf-8"))
        for category, product in ordered_products:
            digest.update(b"|")
            digest.update(category.encode("utf-8"))
            digest.update(b":")
            digest.update(product.product_url.encode("utf-8"))
        return digest.hexdigest()
