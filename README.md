# AI Occasion Stylist

AI Occasion Stylist is a hackathon MVP for the Gemini Live Agent Challenge. It is a strict styling workspace where the user uploads one photo, specifies an occasion, chooses 2-5 categories, adds brand preference and style guidance, receives product options with mandatory images, reviews the top 3 matched looks, selects one look, swaps products in-place, and regenerates the editorial view without re-running planning or search.

## Overview

- Frontend: React + Vite + TypeScript in [`frontend/`](/Users/ruchir/workplace/ai-stylist/frontend)
- Backend: FastAPI in [`main.py`](/Users/ruchir/workplace/ai-stylist/main.py)
- Agent framework: Google ADK root agent in [`agents/stylist_agent.py`](/Users/ruchir/workplace/ai-stylist/agents/stylist_agent.py)
- Gemini models: `gemini-3-flash-preview` for ADK orchestration, `gemini-3-flash-preview` for editorial copy, and `gemini-3.1-flash-image-preview` for higher-quality person-plus-product editorial image generation
- Google Cloud service: Vertex AI for Gemini, with backend deployment target on Cloud Run
- Product source: deterministic snapshot of Snitch catalog items with official product URLs and images

## Architecture

The backend follows the required modular shape:

- [`config.py`](/Users/ruchir/workplace/ai-stylist/config.py): environment-driven settings
- [`main.py`](/Users/ruchir/workplace/ai-stylist/main.py): FastAPI app and exact SSE endpoints
- [`agents/`](/Users/ruchir/workplace/ai-stylist/agents): one root ADK stylist agent
- [`services/`](/Users/ruchir/workplace/ai-stylist/services): planning, catalog search, matching, Gemini, editorial
- [`utils/`](/Users/ruchir/workplace/ai-stylist/utils): SSE helpers, JSON parsing, and image normalization helpers
- [`frontend/`](/Users/ruchir/workplace/ai-stylist/frontend): React workspace UI

Flow:

1. Frontend validates photo, occasion, categories, brands text, and guidance text.
2. `/style` validates the request, asks the ADK root agent to orchestrate `plan_outfit`, `search_products`, and `match_outfits`, then streams `thinking -> plan -> thinking -> products -> thinking -> looks -> done`.
3. Frontend renders grouped Snitch catalog products, top 3 looks, and the current look workspace.
4. User selects one look, which triggers `/editorial`.
5. `/editorial` calls the deterministic editorial service directly, then streams `thinking -> editorial -> done`.
6. Swapping any product updates only the current selected outfit and triggers `/regenerate`.
7. `/regenerate` calls the same deterministic editorial service with the swapped selection only. It does not re-plan, re-search, or re-rank.

Editorial generation path:

- Uses `gemini-3.1-flash-image-preview` for the editorial image because its quality is stronger for this experience, while still keeping the request bounded and predictable.
- Sends only two image references to Gemini: the locked person photo and one compact product board containing the selected products.
- Normalizes reference images to a 1024px max edge and compresses them as JPEG before upload.
- Caches downloaded product images and repeat editorial results for identical photo-plus-product combinations.
- Requests `TEXT` and `IMAGE` output from the image model so the mixed-media editorial flow stays aligned with the hackathon requirement for interleaved output.

Snitch catalog retrieval path:

- Uses a local snapshot of official Snitch catalog data in [`services/data/snitch_catalog.json`](/Users/ruchir/workplace/ai-stylist/services/data/snitch_catalog.json).
- The snapshot is generated from Snitch's Shopify collection JSON endpoints via [`scripts/fetch_snitch_catalog.py`](/Users/ruchir/workplace/ai-stylist/scripts/fetch_snitch_catalog.py).
- Rejects any catalog item missing `image_url`, `product_url`, `brand`, `name`, `price`, `description`, or `category`.
- Fails fast if a requested category has fewer than 3 valid image-backed items in the snapshot.
- Keeps swaps deterministic because `/style` freezes the retrieved product pool for the rest of the session.

## Why ADK

Google ADK is used exactly where it adds value here: the single root agent orchestrates the `/style` workflow instead of a swarm. That keeps the system easy to debug while still making Gemini the decision layer for planning, catalog retrieval, and matching. The editorial routes stay direct and deterministic to avoid unnecessary tool-calling latency and failure modes. The tools themselves stay explicit and bounded:

- `plan_outfit`
- `search_products`
- `match_outfits`
- `generate_editorial`
- `regenerate_editorial`

## Hackathon Rule Coverage

- Gemini model: yes, via Gemini API or Vertex AI Gemini
- Google ADK: yes, one root agent only for the multi-step styling workflow
- Google Cloud service: yes, Vertex AI and Cloud Run
- React frontend only: yes, Vite React app, no Next.js
- Separate Python FastAPI backend: yes
- Cloud Run deployable backend: yes, via [`Dockerfile`](/Users/ruchir/workplace/ai-stylist/Dockerfile) and [`deploy.sh`](/Users/ruchir/workplace/ai-stylist/deploy.sh)
- Deterministic and strict: yes, bounded tool flow, typed validation, no silent fallback
- Product images mandatory: yes, catalog candidates without `image_url` are discarded
- Brand preference first-class: yes, preferred brands are passed into planning and materially influence catalog ranking

## Endpoint Contract

Only these endpoints exist:

- `POST /style`
- `POST /editorial`
- `POST /regenerate`

There are no additional API routes.

## Local Run

### Backend

1. Create and activate a Python 3.11 virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Copy the env file:

```bash
cp .env.example .env
```

4. Choose one local auth mode:

API key only, simplest local setup:

```bash
GOOGLE_API_KEY=your-key
GOOGLE_GENAI_USE_VERTEXAI=FALSE
```

Vertex AI Express Mode with an API key:

```bash
GOOGLE_API_KEY=your-key
GOOGLE_GENAI_USE_VERTEXAI=TRUE
```

Vertex AI with a Google Cloud project and ADC:

```bash
gcloud auth application-default login
```

Also set:

```bash
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=us-central1
GOOGLE_GENAI_USE_VERTEXAI=TRUE
```

5. Start the API:

```bash
uvicorn main:app --reload
```

The backend defaults to `http://localhost:8000`.

Notes:

- Local development does not require `gcloud auth application-default login` if you are using `GOOGLE_API_KEY`.
- Cloud Run deployment still requires a Google Cloud project because Cloud Run itself is a Google Cloud service.
- Google AI Studio API keys are still associated with a Google Cloud project behind the scenes.
- `/style` reads from the local Snitch catalog snapshot. No separate search API or search engine setup is required.

### Frontend

1. Install dependencies:

```bash
cd frontend
npm install
```

2. Start Vite:

```bash
npm run dev
```

The frontend defaults to `http://localhost:5173` and talks to `http://localhost:8000`.

## Cloud Run Deployment

The backend is packaged for Cloud Run:

```bash
chmod +x deploy.sh
./deploy.sh
```

Cloud Run notes:

- The deploying service account needs Vertex AI access.
- `GOOGLE_CLOUD_PROJECT` must be set before running the deploy script.
- `GOOGLE_CLOUD_LOCATION` defaults to `us-central1` if not set.
- If you decide to deploy with API-key auth instead of service-account auth, store the key in Secret Manager rather than hardcoding it into deployment commands.

## Assumptions

- The fixed API contract for `/style` accepts `photo_present: true` rather than raw image bytes, so the frontend validates and previews the uploaded photo locally while the backend enforces presence through the boolean contract.
- `/editorial` and `/regenerate` require the uploaded person photo to be sent inside `style_profile` as `photo_base64` and `photo_mime_type`, because Gemini image generation needs the person reference image plus the selected product references.
- Product retrieval is deterministic: this MVP uses a local snapshot of Snitch catalog items generated from official Snitch collection JSON endpoints.
- The current demo catalog covers `blazer`, `shirt`, `trousers`, `shoes`, `bag`, and `accessories`. Other supported backend category values will fail fast until more catalog sources are added.
- Editorial copy is generated from the selected catalog products only, and the editorial image is generated with Gemini from the uploaded person photo plus the selected product images for the current look.
- The image generation request uses `TEXT` and `IMAGE` output for `gemini-3.1-flash-image-preview` so the editorial system remains mixed-media and hackathon-aligned.

## Deliberately Not Implemented

- Full body-aware virtual try-on fidelity guarantees
- Session persistence beyond the current backend process
- Extra routes beyond the three required endpoints
- Category inference when the user has not explicitly selected categories

## Validation Checklist

- Category selection is required and must be between 2 and 5
- Preferred brands are passed into the search plan and search scoring
- Every shown product has `image_url`
- Every shown product has `product_url`
- `/style` returns exactly 3 looks
- Every look covers every selected category
- `/editorial` returns text + image blocks
- `/editorial` and `/regenerate` use the uploaded person photo plus the currently selected catalog products
- `/regenerate` uses only swapped selected products
- Swap does not trigger planning, search, or look reranking
- Backend has a Cloud Run deployment path
