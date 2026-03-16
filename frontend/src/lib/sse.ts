export type SseEvent = {
  event: string;
  data: unknown;
};

function parseChunk(raw: string): SseEvent | null {
  const lines = raw.split("\n").map((line) => line.trimEnd());
  let eventName = "message";
  let dataText = "";

  for (const line of lines) {
    if (!line) {
      continue;
    }
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    }
    if (line.startsWith("data:")) {
      dataText += line.slice(5).trim();
    }
  }

  if (!dataText) {
    return null;
  }

  return {
    event: eventName,
    data: JSON.parse(dataText)
  };
}

export async function streamJsonSse(
  url: string,
  body: unknown,
  onEvent: (event: SseEvent) => void
): Promise<void> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try {
      const payload = JSON.parse(text) as { detail?: string };
      detail = payload.detail ?? text;
    } catch {
      detail = text;
    }
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  if (!response.body) {
    throw new Error("The response stream is missing.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";

    for (const chunk of chunks) {
      const parsed = parseChunk(chunk);
      if (parsed) {
        onEvent(parsed);
        if (
          parsed.event === "done" &&
          typeof parsed.data === "object" &&
          parsed.data !== null &&
          "status" in parsed.data &&
          (parsed.data as { status?: string }).status === "error"
        ) {
          throw new Error(
            (parsed.data as { detail?: string }).detail ?? "The streamed request failed."
          );
        }
      }
    }
  }

  if (buffer.trim()) {
    const parsed = parseChunk(buffer);
    if (parsed) {
      onEvent(parsed);
      if (
        parsed.event === "done" &&
        typeof parsed.data === "object" &&
        parsed.data !== null &&
        "status" in parsed.data &&
        (parsed.data as { status?: string }).status === "error"
      ) {
        throw new Error(
          (parsed.data as { detail?: string }).detail ?? "The streamed request failed."
        );
      }
    }
  }
}
