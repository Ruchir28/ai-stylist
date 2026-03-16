from __future__ import annotations

import logging
from time import perf_counter
from dataclasses import dataclass
from uuid import uuid4

_logger = logging.getLogger("stylist_agent")

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from config import Settings
from services.catalog import CatalogProductSearchService
from services.editorial import EditorialService
from services.gemini import GeminiJsonService
from services.matching import match_looks
from services.models import EditorialRequest, EditorialResult, Product, StyleRequest, StyleResult
from services.planning import build_search_plan
from utils.json_utils import dump_json, parse_json_payload


ROOT_AGENT_INSTRUCTION = """
You are the single root AI Occasion Stylist agent.
You must orchestrate only these tools: plan_outfit, search_products, match_outfits, generate_editorial, regenerate_editorial.
Rules:
- Never hallucinate products.
- Only use products returned by search_products.
- For style requests call plan_outfit first, then search_products once per selected category, then match_outfits once.
- For editorial requests call exactly one editorial tool.
- For style requests, assemble the final JSON object as:
  {"plan": {...}, "products_by_category": {"shirt": [...], "trousers": [...]}, "looks": [...]}
- For editorial and regenerate requests, call exactly one tool and preserve its tool output without rewriting or summarizing it.
- Preserve the exact selected category coverage. Do not add or remove categories.
- Return strict JSON only, with no markdown fences and no commentary.
- If a tool fails, surface the exact error message in JSON using {"error":"..."}.
"""


@dataclass
class _Toolbox:
    settings: Settings
    search_service: CatalogProductSearchService
    editorial_service: EditorialService


_TOOLBOX: _Toolbox | None = None


def _require_toolbox() -> _Toolbox:
    if _TOOLBOX is None:
        raise ValueError("Stylist toolbox was not initialized.")
    return _TOOLBOX


def plan_outfit(
    occasion: str,
    user_input: str,
    selected_categories: list[str],
    preferred_brands: list[str],
    style_profile: dict,
) -> dict:
    """Create one catalog search hint for each selected category and return a strict SearchPlan JSON object."""
    _logger.info(
        "plan_outfit start occasion=%s categories=%s preferred_brands=%s",
        occasion,
        selected_categories,
        preferred_brands,
    )
    plan = build_search_plan(occasion, user_input, selected_categories, preferred_brands, style_profile)
    _logger.info("plan_outfit success categories=%d", len(plan.categories))
    return plan.model_dump(mode="json")


def search_products(category: str, search_hint: str) -> dict:
    """Retrieve exactly 3 or 4 catalog products for one category. Every product must include image_url and product_url."""
    search_service = _require_toolbox().search_service
    started = perf_counter()
    _logger.info("search_products start category=%s search_hint=%s", category, search_hint)
    products = search_service.search(category=category, search_hint=search_hint)
    _logger.info(
        "search_products success category=%s products=%d duration_ms=%.1f",
        category,
        len(products),
        (perf_counter() - started) * 1000,
    )
    return {"category": category, "products": [product.model_dump(mode="json") for product in products]}


def match_outfits(products_by_category: dict, occasion: str, style_profile: dict) -> dict:
    """Build exactly three looks using only the retrieved catalog products. Each look must cover every selected category."""
    started = perf_counter()
    _logger.info(
        "match_outfits start categories=%s occasion=%s",
        list(products_by_category),
        occasion,
    )
    normalized = {
        category: [Product.model_validate(item) for item in items]
        for category, items in products_by_category.items()
    }
    looks = match_looks(normalized, occasion, style_profile)
    _logger.info("match_outfits success looks=%d duration_ms=%.1f", len(looks), (perf_counter() - started) * 1000)
    return {"looks": [look.model_dump(mode="json") for look in looks]}


def generate_editorial(selected_outfit: dict, style_profile: dict, occasion: str, reasoning: str) -> dict:
    """Generate mixed-media editorial blocks using only the currently selected outfit."""
    selected = {category: Product.model_validate(product) for category, product in selected_outfit.items()}
    result = _require_toolbox().editorial_service.generate(selected, style_profile, occasion, reasoning)
    return result.model_dump(mode="json")


def regenerate_editorial(selected_outfit: dict, style_profile: dict, occasion: str, reasoning: str) -> dict:
    """Regenerate mixed-media editorial blocks using only the updated selected outfit. Do not re-plan or re-search."""
    return generate_editorial(selected_outfit, style_profile, occasion, reasoning)


class StylistAgentRunner:
    def __init__(self, settings: Settings) -> None:
        global _TOOLBOX
        settings.configure_google_genai_environment()
        gemini_service = GeminiJsonService(settings)
        search_service = CatalogProductSearchService(settings)
        editorial_service = EditorialService(gemini_service)
        _TOOLBOX = _Toolbox(settings=settings, search_service=search_service, editorial_service=editorial_service)
        self._settings = settings
        self._session_service = InMemorySessionService()
        self._runner = Runner(
            agent=Agent(
                name="ai_occasion_stylist_root",
                model=settings.gemini_agent_model,
                instruction=ROOT_AGENT_INSTRUCTION.strip(),
                tools=[
                    plan_outfit,
                    search_products,
                    match_outfits,
                    generate_editorial,
                    regenerate_editorial,
                ],
            ),
            app_name=settings.app_name,
            session_service=self._session_service,
        )

    async def run_style(self, payload: StyleRequest) -> StyleResult:
        started = perf_counter()
        _logger.info(
            "run_style start occasion=%s categories=%s preferred_brands=%s",
            payload.occasion,
            payload.selected_categories,
            payload.preferred_brands,
        )
        prompt = (
            "TASK=STYLE\n"
            "Execute the exact /style workflow.\n"
            "Return JSON with keys plan, products_by_category, looks.\n"
            f"INPUT={dump_json(payload.model_dump(mode='json'))}"
        )
        result = await self._run_json(prompt)
        if "error" in result:
            raise ValueError(str(result["error"]))
        validated = StyleResult.model_validate(result)
        _logger.info(
            "run_style success products=%s looks=%d duration_ms=%.1f",
            {category: len(products) for category, products in validated.products_by_category.items()},
            len(validated.looks),
            (perf_counter() - started) * 1000,
        )
        return validated

    async def run_editorial(self, payload: EditorialRequest) -> EditorialResult:
        prompt = (
            "TASK=EDITORIAL\n"
            "Call generate_editorial exactly once.\n"
            "Do not rewrite, summarize, or transform the tool output.\n"
            f"INPUT={dump_json(payload.model_dump(mode='json'))}"
        )
        result = await self._run_tool_response(prompt, expected_tool_name="generate_editorial")
        if "error" in result:
            raise ValueError(str(result["error"]))
        return EditorialResult.model_validate(result)

    async def run_regenerate(self, payload: EditorialRequest) -> EditorialResult:
        prompt = (
            "TASK=REGENERATE\n"
            "Call regenerate_editorial exactly once.\n"
            "Do not rewrite, summarize, or transform the tool output.\n"
            f"INPUT={dump_json(payload.model_dump(mode='json'))}"
        )
        result = await self._run_tool_response(prompt, expected_tool_name="regenerate_editorial")
        if "error" in result:
            raise ValueError(str(result["error"]))
        return EditorialResult.model_validate(result)

    async def _run_json(self, prompt: str) -> dict:
        session_id = str(uuid4())
        started = perf_counter()
        await self._session_service.create_session(
            app_name=self._settings.app_name,
            user_id="workspace-user",
            session_id=session_id,
        )
        _logger.info("ADK session created session_id=%s", session_id)
        final_text = ""
        event_count = 0
        async for event in self._runner.run_async(
            user_id="workspace-user",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
        ):
            event_count += 1
            if event.is_final_response() and event.content and event.content.parts:
                final_text += "".join(part.text for part in event.content.parts if getattr(part, "text", None))
        if not final_text:
            raise ValueError("ADK agent returned an empty final response.")
        _logger.info(
            "ADK run finished session_id=%s events=%d duration_ms=%.1f response_chars=%d",
            session_id,
            event_count,
            (perf_counter() - started) * 1000,
            len(final_text),
        )
        parsed = parse_json_payload(final_text)
        if not isinstance(parsed, dict):
            raise ValueError("ADK agent response must be a JSON object.")
        return parsed

    async def _run_tool_response(self, prompt: str, *, expected_tool_name: str) -> dict:
        session_id = str(uuid4())
        await self._session_service.create_session(
            app_name=self._settings.app_name,
            user_id="workspace-user",
            session_id=session_id,
        )
        captured_response: dict | None = None
        final_text = ""
        async for event in self._runner.run_async(
            user_id="workspace-user",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
        ):
            for function_response in event.get_function_responses() or []:
                _logger.warning("Got function_response: name=%s", function_response.name)
                if function_response.name != expected_tool_name:
                    continue
                if not isinstance(function_response.response, dict):
                    raise ValueError(f"{expected_tool_name} must return a JSON object.")
                captured_response = function_response.response
            if event.is_final_response() and event.content and event.content.parts:
                final_text += "".join(part.text for part in event.content.parts if getattr(part, "text", None))

        if captured_response is not None:
            _logger.warning("Returning captured tool response for %s", expected_tool_name)
            return captured_response
        _logger.warning("Tool %s was NOT called by the agent. Falling back to text: %s", expected_tool_name, final_text[:200])
        if not final_text:
            raise ValueError(f"ADK agent did not return a usable {expected_tool_name} response.")
        parsed = parse_json_payload(final_text)
        if not isinstance(parsed, dict):
            raise ValueError("ADK agent response must be a JSON object.")
        return parsed
