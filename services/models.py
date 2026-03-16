from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


SupportedCategory = Literal[
    "blazer",
    "shirt",
    "trousers",
    "shoes",
    "dress",
    "saree",
    "lehenga",
    "kurta",
    "bag",
    "accessories",
]

SUPPORTED_CATEGORIES: tuple[SupportedCategory, ...] = (
    "blazer",
    "shirt",
    "trousers",
    "shoes",
    "dress",
    "saree",
    "lehenga",
    "kurta",
    "bag",
    "accessories",
)


class Product(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    brand: str = Field(min_length=1)
    price: float = Field(gt=0)
    description: str = Field(min_length=1)
    product_url: str = Field(min_length=1)
    image_url: str = Field(min_length=1)
    category: SupportedCategory

    @field_validator("product_url", "image_url")
    @classmethod
    def validate_urls(cls, value: str) -> str:
        if not value.startswith("http://") and not value.startswith("https://"):
            raise ValueError("URL fields must start with http:// or https://.")
        return value

    @field_validator("brand", "name", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return " ".join(value.split())


class SearchPlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: SupportedCategory
    search_hint: str = Field(min_length=1)
    priority: Literal["primary"]


class SearchPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[SearchPlanItem]
    reasoning: str = Field(min_length=1)

    @model_validator(mode="after")
    def ensure_unique_categories(self) -> "SearchPlan":
        seen = [item.category for item in self.categories]
        if len(set(seen)) != len(seen):
            raise ValueError("SearchPlan categories must be unique.")
        return self


class LookOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    look_id: str = Field(min_length=1)
    selected: dict[SupportedCategory, Product]
    score: float = Field(ge=0, le=10)
    reasoning: str = Field(min_length=1)


class StyleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occasion: str = Field(min_length=1)
    user_input: str
    selected_categories: list[SupportedCategory]
    preferred_brands: list[str]
    style_profile: dict[str, Any]
    photo_present: bool

    @field_validator("occasion", "user_input")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("preferred_brands")
    @classmethod
    def normalize_brands(cls, value: list[str]) -> list[str]:
        return [brand.strip() for brand in value if brand and brand.strip()]

    @field_validator("selected_categories")
    @classmethod
    def validate_categories(cls, value: list[SupportedCategory]) -> list[SupportedCategory]:
        if not value:
            raise ValueError("Select between 2 and 5 categories.")
        if len(value) < 2 or len(value) > 5:
            raise ValueError("Select between 2 and 5 categories.")
        if len(set(value)) != len(value):
            raise ValueError("Duplicate categories are not allowed.")
        return value

    @model_validator(mode="after")
    def ensure_photo_present(self) -> "StyleRequest":
        if not self.photo_present:
            raise ValueError("A photo upload is required before styling.")
        return self


class EditorialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected: dict[SupportedCategory, Product]
    occasion: str = Field(min_length=1)
    style_profile: dict[str, Any]
    reasoning: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_selected(self) -> "EditorialRequest":
        if len(self.selected) < 2 or len(self.selected) > 5:
            raise ValueError("Selected look must include between 2 and 5 categories.")
        photo_base64 = str(self.style_profile.get("photo_base64", "")).strip()
        photo_mime_type = str(self.style_profile.get("photo_mime_type", "")).strip()
        if not photo_base64 or not photo_mime_type:
            raise ValueError("The uploaded photo bytes are required for editorial generation.")
        return self


class StyleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: SearchPlan
    products_by_category: dict[SupportedCategory, list[Product]]
    looks: list[LookOption]


class EditorialBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["text", "image"]
    content: str = Field(min_length=1)
    mime_type: str | None = None


class EditorialResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    blocks: list[EditorialBlock]
