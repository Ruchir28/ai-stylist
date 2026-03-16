from __future__ import annotations

from collections import Counter
from itertools import product
from statistics import median

from services.models import LookOption, Product


CORE_CATEGORIES = {"blazer", "shirt", "trousers", "dress", "saree", "lehenga", "kurta"}
OCCASION_KEYWORDS = {
    "formal": {"office", "meeting", "formal", "presentation", "business", "conference"},
    "festive": {"wedding", "festive", "sangeet", "mehendi", "haldi", "puja", "cocktail", "engagement", "reception", "diwali"},
    "casual": {"casual", "brunch", "weekend", "lunch", "travel", "errand", "vacation"},
    "evening": {"dinner", "date", "night", "party", "gallery", "launch"},
}
COLOR_WORDS = {
    "black",
    "white",
    "off",
    "beige",
    "tan",
    "brown",
    "navy",
    "blue",
    "grey",
    "gray",
    "green",
    "olive",
    "red",
    "pink",
    "purple",
    "mustard",
    "orange",
    "coral",
    "maroon",
    "burgundy",
    "cream",
    "gold",
    "silver",
}
NEUTRALS = {"black", "white", "beige", "tan", "brown", "navy", "grey", "gray", "cream", "off"}
FIT_WORDS = {"slim", "straight", "tailored", "fit", "flare", "a-line", "structured", "flared"}


def _tokenize(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {token for token in cleaned.split() if token}


def _extract_colors(product: Product) -> set[str]:
    tokens = _tokenize(f"{product.name} {product.description}")
    colors = tokens & COLOR_WORDS
    return colors or {"neutral"}


def _occasion_mode(text: str) -> str:
    tokens = _tokenize(text)
    scores = {mode: len(tokens & keywords) for mode, keywords in OCCASION_KEYWORDS.items()}
    winner = max(scores.items(), key=lambda item: item[1])
    return winner[0] if winner[1] else "formal"


def _target_formality(mode: str) -> float:
    return {
        "casual": 3.0,
        "evening": 4.0,
        "formal": 4.6,
        "festive": 5.0,
    }[mode]


def _product_formality(product: Product) -> float:
    base = {
        "blazer": 5.0,
        "shirt": 4.2,
        "trousers": 4.4,
        "shoes": 4.4,
        "dress": 3.8,
        "saree": 5.0,
        "lehenga": 5.0,
        "kurta": 4.4,
        "bag": 3.4,
        "accessories": 3.6,
    }[product.category]
    tokens = _tokenize(f"{product.name} {product.description}")
    if {"party", "cocktail", "embroidered", "embellished"} & tokens:
        base += 0.4
    if {"casual", "weekend", "cotton", "printed"} & tokens:
        base -= 0.2
    return max(1.0, min(5.0, base))


def _occasion_fit(selected: dict[str, Product], mode: str, text: str) -> float:
    tokens = _tokenize(text)
    category_set = set(selected)
    score = 6.0
    if mode == "festive" and category_set & {"saree", "lehenga", "kurta"}:
        score += 2.0
    if mode in {"formal", "evening"} and {"shirt", "trousers"} <= category_set:
        score += 1.5
    if "blazer" in category_set and mode in {"formal", "evening"}:
        score += 0.8
    if "dress" in category_set and mode in {"evening", "casual"}:
        score += 1.0
    overlap = 0
    for product in selected.values():
        overlap += len(tokens & _tokenize(f"{product.name} {product.description}"))
    score += min(1.8, overlap * 0.2)
    return min(10.0, score)


def _color_harmony(selected: dict[str, Product], mode: str) -> float:
    palette: list[str] = []
    for product in selected.values():
        palette.extend(_extract_colors(product))
    color_counter = Counter(palette)
    accent_count = sum(count for color, count in color_counter.items() if color not in NEUTRALS and color != "neutral")
    neutral_count = sum(count for color, count in color_counter.items() if color in NEUTRALS or color == "neutral")
    if accent_count == 0:
        score = 8.8
    elif accent_count <= 2:
        score = 8.2
    elif accent_count == 3 and mode == "festive":
        score = 8.0
    else:
        score = 6.8
    if neutral_count >= len(selected):
        score += 0.5
    return min(10.0, score)


def _formality_alignment(selected: dict[str, Product], mode: str) -> float:
    target = _target_formality(mode)
    average = sum(_product_formality(product) for product in selected.values()) / len(selected)
    delta = abs(target - average)
    return max(0.0, min(10.0, 10.0 - delta * 2.4))


def _silhouette_coherence(selected: dict[str, Product]) -> float:
    fit_terms = Counter()
    for product in selected.values():
        fit_terms.update(_tokenize(f"{product.name} {product.description}") & FIT_WORDS)
    if not fit_terms:
        return 7.4
    dominant_count = fit_terms.most_common(1)[0][1]
    return min(10.0, 6.8 + dominant_count * 0.7)


def _brand_coherence(selected: dict[str, Product]) -> float:
    counts = Counter(product.brand for product in selected.values())
    max_repeat = counts.most_common(1)[0][1]
    same_brand_bonus = 1.4 if max_repeat >= 2 else 0.4
    return min(10.0, 6.0 + same_brand_bonus + (max_repeat / len(selected)) * 2.0)


def _budget_fit(total_price: float, median_total: float) -> float:
    if median_total <= 0:
        return 7.0
    variance = abs(total_price - median_total) / median_total
    return max(5.5, min(10.0, 9.0 - variance * 4.0))


def _look_reasoning(selected: dict[str, Product], mode: str, score_parts: dict[str, float]) -> str:
    sorted_parts = sorted(score_parts.items(), key=lambda item: item[1], reverse=True)
    palette = sorted({color for product in selected.values() for color in _extract_colors(product)})
    palette_text = ", ".join(palette[:3]).replace("off", "off-white")
    top_reason = sorted_parts[0][0].replace("_", " ")
    second_reason = sorted_parts[1][0].replace("_", " ")
    occasion_phrase = {
        "formal": "keeps the look polished for a formal setting",
        "evening": "lands cleanly for an evening occasion",
        "casual": "keeps the outfit easy without losing structure",
        "festive": "brings the right amount of ceremony and richness",
    }[mode]
    return (
        f"The {palette_text or 'balanced'} palette {occasion_phrase}, while strong {top_reason} and "
        f"{second_reason} keep the combination coherent."
    )


def match_looks(
    products_by_category: dict[str, list[Product]],
    occasion: str,
    style_profile: dict[str, object],
) -> list[LookOption]:
    requested_categories = list(products_by_category)
    if len(requested_categories) < 2:
        raise ValueError("At least two categories are required to match looks.")
    if any(len(products) < 3 for products in products_by_category.values()):
        raise ValueError("Each category needs at least three retrieved products before matching.")

    mode = _occasion_mode(f"{occasion} {style_profile.get('style_guidance', '')}")
    core_categories = [category for category in requested_categories if category in CORE_CATEGORIES]
    completing_categories = [category for category in requested_categories if category not in CORE_CATEGORIES]

    if core_categories:
        core_combos = []
        for combo in product(*(products_by_category[category] for category in core_categories)):
            selected = {category: item for category, item in zip(core_categories, combo)}
            partial_score = (
                _occasion_fit(selected, mode, occasion)
                + _color_harmony(selected, mode)
                + _formality_alignment(selected, mode)
                + _silhouette_coherence(selected)
            )
            signature = tuple(item.product_url for item in selected.values())
            core_combos.append((partial_score, signature, selected))
        core_combos.sort(key=lambda item: (-item[0], item[1]))
        seeded = [selected for _, _, selected in core_combos[:18]]
    else:
        seeded = [{}]

    full_candidates: list[tuple[float, tuple[str, ...], dict[str, Product], dict[str, float]]] = []
    for seeded_selected in seeded:
        if completing_categories:
            completing_iterable = product(*(products_by_category[category] for category in completing_categories))
        else:
            completing_iterable = [tuple()]
        for completing_combo in completing_iterable:
            selected = dict(seeded_selected)
            for category, item in zip(completing_categories, completing_combo):
                selected[category] = item
            if set(selected) != set(requested_categories):
                continue
            full_candidates.append((0.0, tuple(item.product_url for item in selected.values()), selected, {}))

    if len(full_candidates) < 3:
        raise ValueError("Unable to assemble three complete looks from the retrieved products.")

    median_total = median(sum(product.price for product in selected.values()) for _, _, selected, _ in full_candidates)
    scored: list[tuple[float, tuple[str, ...], dict[str, Product], dict[str, float]]] = []
    for _, signature, selected, _ in full_candidates:
        score_parts = {
            "occasion_fit": _occasion_fit(selected, mode, occasion),
            "color_harmony": _color_harmony(selected, mode),
            "formality_alignment": _formality_alignment(selected, mode),
            "silhouette_coherence": _silhouette_coherence(selected),
            "budget_fit": _budget_fit(sum(item.price for item in selected.values()), median_total),
            "brand_coherence": _brand_coherence(selected),
        }
        weighted = (
            score_parts["occasion_fit"] * 0.26
            + score_parts["color_harmony"] * 0.18
            + score_parts["formality_alignment"] * 0.18
            + score_parts["silhouette_coherence"] * 0.16
            + score_parts["budget_fit"] * 0.10
            + score_parts["brand_coherence"] * 0.12
        )
        scored.append((round(weighted, 2), signature, selected, score_parts))

    scored.sort(key=lambda item: (-item[0], item[1]))
    deduped: list[LookOption] = []
    seen = set()
    for score, signature, selected, score_parts in scored:
        if signature in seen:
            continue
        seen.add(signature)
        look_id = f"look_{len(deduped) + 1}"
        deduped.append(
            LookOption(
                look_id=look_id,
                selected=selected,
                score=round(score, 1),
                reasoning=_look_reasoning(selected, mode, score_parts),
            )
        )
        if len(deduped) == 3:
            break

    if len(deduped) != 3:
        raise ValueError("Matching must return exactly three looks.")
    return deduped
