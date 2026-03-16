from __future__ import annotations

import base64
import logging
from time import perf_counter

from google.genai import Client, types

from config import Settings
from utils.json_utils import parse_json_payload
from utils.images import ImageAsset


INT32_MAX = 2_147_483_647
logger = logging.getLogger("ai_stylist.gemini")


class GeminiJsonService:
    def __init__(self, settings: Settings) -> None:
        settings.require_genai_credentials()
        settings.configure_google_genai_environment()
        self._settings = settings
        if settings.use_vertex_ai_backend():
            client_kwargs: dict[str, object] = {"vertexai": True}
            if settings.google_api_key:
                client_kwargs["api_key"] = settings.google_api_key
            if settings.google_cloud_project:
                client_kwargs["project"] = settings.google_cloud_project
                client_kwargs["location"] = settings.google_cloud_location
            self._client = Client(**client_kwargs)
        else:
            if not settings.google_api_key:
                raise ValueError("GOOGLE_API_KEY is required for Gemini Developer API mode.")
            self._client = Client(api_key=settings.google_api_key)

    def generate_json(self, prompt: str, *, seed: int = 17) -> dict:
        normalized_seed = self._normalize_seed(seed)
        started = perf_counter()
        logger.info(
            "gemini generate_json start model=%s seed=%d prompt_chars=%d",
            self._settings.gemini_editorial_model,
            normalized_seed,
            len(prompt),
        )
        response = self._client.models.generate_content(
            model=self._settings.gemini_editorial_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.1,
                seed=normalized_seed,
                response_mime_type="application/json",
            ),
        )
        if not response.text:
            raise ValueError("Gemini returned an empty response.")
        logger.info(
            "gemini generate_json success model=%s duration_ms=%.1f response_chars=%d",
            self._settings.gemini_editorial_model,
            (perf_counter() - started) * 1000,
            len(response.text),
        )
        parsed = parse_json_payload(response.text)
        if not isinstance(parsed, dict):
            raise ValueError("Gemini response must be a JSON object.")
        return parsed

    def generate_image(
        self,
        prompt: str,
        reference_assets: list[tuple[str, ImageAsset]],
        *,
        seed: int,
    ) -> tuple[str, str]:
        if not reference_assets:
            raise ValueError("At least one image asset is required for Gemini image generation.")
        normalized_seed = self._normalize_seed(seed)
        started = perf_counter()
        logger.info(
            "gemini image start model=%s seed=%d references=%d prompt_chars=%d",
            self._settings.gemini_image_model,
            normalized_seed,
            len(reference_assets),
            len(prompt),
        )

        contents: list[types.Part] = [types.Part.from_text(text=prompt)]
        for label, image_asset in reference_assets:
            contents.append(types.Part.from_text(text=label))
            contents.append(types.Part.from_bytes(data=image_asset.data, mime_type=image_asset.mime_type))

        response = self._client.models.generate_content(
            model=self._settings.gemini_image_model,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.1,
                seed=normalized_seed,
                response_modalities=["TEXT", "IMAGE"],
                image_config=types.ImageConfig(
                    aspect_ratio="3:4",
                    image_size="1K",
                ),
            ),
        )

        for candidate in response.candidates or []:
            content = getattr(candidate, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline_data = getattr(part, "inline_data", None)
                if not inline_data or not inline_data.data or not inline_data.mime_type:
                    continue
                if not inline_data.mime_type.startswith("image/"):
                    continue
                logger.info(
                    "gemini image success model=%s duration_ms=%.1f mime_type=%s bytes=%d",
                    self._settings.gemini_image_model,
                    (perf_counter() - started) * 1000,
                    inline_data.mime_type,
                    len(inline_data.data),
                )
                return (
                    base64.b64encode(inline_data.data).decode("ascii"),
                    inline_data.mime_type,
                )

        raise ValueError("Gemini image generation did not return an image block.")

    @staticmethod
    def _normalize_seed(seed: int) -> int:
        # Gemini expects an int32 seed. Keep seeds deterministic while forcing them
        # into the valid positive range for both Developer API and Vertex requests.
        return int(seed) & INT32_MAX
