from __future__ import annotations

from services.models import SearchPlan, SearchPlanItem, SupportedCategory


CATEGORY_HINTS: dict[SupportedCategory, str] = {
    "blazer": "sharp tailored blazer polished outer layer",
    "shirt": "clean shirt refined top layer",
    "trousers": "tailored trousers balanced leg line",
    "shoes": "polished shoes finishing footwear",
    "dress": "statement dress occasion-ready silhouette",
    "saree": "elevated saree festive drape",
    "lehenga": "celebration lehenga rich movement",
    "kurta": "structured kurta refined ethnic base",
    "bag": "functional bag finish detail",
    "accessories": "select accessories finishing accents",
}


def build_search_plan(
    occasion: str,
    user_input: str,
    selected_categories: list[SupportedCategory],
    preferred_brands: list[str],
    style_profile: dict[str, object],
) -> SearchPlan:
    if not selected_categories:
        raise ValueError("Selected categories are required for planning.")

    guidance = " ".join(
        part.strip()
        for part in [
            user_input,
            str(style_profile.get("style_guidance", "")).strip(),
        ]
        if part and part.strip()
    ).strip()
    brand_fragment = f"preferred brands {', '.join(preferred_brands)}".strip() if preferred_brands else ""

    items: list[SearchPlanItem] = []
    for category in selected_categories:
        fragments = [
            CATEGORY_HINTS[category],
            occasion.strip(),
            guidance,
            brand_fragment,
            "Snitch catalog snapshot",
        ]
        search_hint = " ".join(fragment for fragment in fragments if fragment).strip()
        items.append(
            SearchPlanItem(
                category=category,
                search_hint=search_hint,
                priority="primary",
            )
        )

    reasoning = (
        f"The user selected {', '.join(selected_categories)} for {occasion.strip()}."
        f" Brand preference: {', '.join(preferred_brands) if preferred_brands else 'open choice'}."
        f" Style guidance: {guidance if guidance else 'not specified'}."
    )
    return SearchPlan(categories=items, reasoning=reasoning)
