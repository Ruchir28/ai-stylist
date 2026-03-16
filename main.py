from __future__ import annotations

import asyncio
import logging
from functools import lru_cache
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from agents import StylistAgentRunner
from config import get_settings
from services.editorial import EditorialService
from services.gemini import GeminiJsonService
from services.models import EditorialRequest, StyleRequest
from utils.sse import emit_sse_sequence, encode_sse


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("ai_stylist.api")

settings = get_settings()
app = FastAPI(title="AI Occasion Stylist")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["POST"],
    allow_headers=["*"],
)


@lru_cache(maxsize=1)
def get_agent_runner() -> StylistAgentRunner:
    return StylistAgentRunner(settings)


@lru_cache(maxsize=1)
def get_editorial_service() -> EditorialService:
    return EditorialService(GeminiJsonService(settings))


@app.post("/style")
async def style_endpoint(payload: StyleRequest) -> StreamingResponse:
    request_id = str(uuid4())[:8]

    async def stream() -> object:
        logger.info(
            "[%s] /style start occasion=%s categories=%s brands=%s",
            request_id,
            payload.occasion,
            payload.selected_categories,
            payload.preferred_brands,
        )
        yield encode_sse("thinking", {"step": "Validating styling brief"})
        await asyncio.sleep(settings.sse_step_delay_ms / 1000)
        try:
            result = await get_agent_runner().run_style(payload)
            logger.info(
                "[%s] /style success products=%s looks=%d",
                request_id,
                {category: len(products) for category, products in result.products_by_category.items()},
                len(result.looks),
            )
        except ValueError as exc:
            logger.warning("[%s] /style validation error: %s", request_id, exc)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return
        except Exception as exc:  # pragma: no cover - surfaced as API failure
            logger.exception("[%s] /style unhandled error", request_id)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return

        steps = [
            ("plan", {"plan": result.plan.model_dump(mode="json")}),
            ("thinking", {"step": "Loading Snitch catalog products"}),
            (
                "products",
                {
                    "products_by_category": {
                        category: [product.model_dump(mode="json") for product in products]
                        for category, products in result.products_by_category.items()
                    }
                },
            ),
            ("thinking", {"step": "Matching the top three looks"}),
            ("looks", {"looks": [look.model_dump(mode="json") for look in result.looks]}),
            ("done", {"status": "complete"}),
        ]
        async for chunk in emit_sse_sequence(steps, settings.sse_step_delay_ms):
            yield chunk

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/editorial")
async def editorial_endpoint(payload: EditorialRequest) -> StreamingResponse:
    request_id = str(uuid4())[:8]

    async def stream() -> object:
        logger.info("[%s] /editorial start selected_categories=%s", request_id, list(payload.selected))
        yield encode_sse("thinking", {"step": "Generating the current editorial view"})
        await asyncio.sleep(settings.sse_step_delay_ms / 1000)
        try:
            result = await asyncio.to_thread(
                get_editorial_service().generate,
                selected_outfit=payload.selected,
                style_profile=payload.style_profile,
                occasion=payload.occasion,
                reasoning=payload.reasoning,
            )
            logger.info("[%s] /editorial success blocks=%d", request_id, len(result.blocks))
        except ValueError as exc:
            logger.warning("[%s] /editorial validation error: %s", request_id, exc)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return
        except Exception as exc:  # pragma: no cover - surfaced as API failure
            logger.exception("[%s] /editorial unhandled error", request_id)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return

        steps = [
            ("editorial", result.model_dump(mode="json")),
            ("done", {"status": "complete"}),
        ]
        async for chunk in emit_sse_sequence(steps, settings.sse_step_delay_ms):
            yield chunk

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/regenerate")
async def regenerate_endpoint(payload: EditorialRequest) -> StreamingResponse:
    request_id = str(uuid4())[:8]

    async def stream() -> object:
        logger.info("[%s] /regenerate start selected_categories=%s", request_id, list(payload.selected))
        yield encode_sse("thinking", {"step": "Refreshing the editorial after the swap"})
        await asyncio.sleep(settings.sse_step_delay_ms / 1000)
        try:
            result = await asyncio.to_thread(
                get_editorial_service().generate,
                selected_outfit=payload.selected,
                style_profile=payload.style_profile,
                occasion=payload.occasion,
                reasoning=payload.reasoning,
            )
            logger.info("[%s] /regenerate success blocks=%d", request_id, len(result.blocks))
        except ValueError as exc:
            logger.warning("[%s] /regenerate validation error: %s", request_id, exc)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return
        except Exception as exc:  # pragma: no cover - surfaced as API failure
            logger.exception("[%s] /regenerate unhandled error", request_id)
            yield encode_sse("done", {"status": "error", "detail": str(exc)})
            return

        steps = [
            ("editorial", result.model_dump(mode="json")),
            ("done", {"status": "complete"}),
        ]
        async for chunk in emit_sse_sequence(steps, settings.sse_step_delay_ms):
            yield chunk

    return StreamingResponse(stream(), media_type="text/event-stream")
