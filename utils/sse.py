from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Iterable


def encode_sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


async def emit_sse_sequence(
    steps: Iterable[tuple[str, Any]],
    delay_ms: int,
) -> AsyncIterator[str]:
    for index, (event, payload) in enumerate(steps):
        if index:
            await asyncio.sleep(delay_ms / 1000)
        yield encode_sse(event, payload)
