from __future__ import annotations

from functools import lru_cache
import os
from typing import Any

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ai-occasion-stylist"
    google_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    )
    google_cloud_project: str | None = Field(default=None, alias="GOOGLE_CLOUD_PROJECT")
    google_cloud_location: str = Field(default="us-central1", alias="GOOGLE_CLOUD_LOCATION")
    google_genai_use_vertexai: bool = Field(default=False, alias="GOOGLE_GENAI_USE_VERTEXAI")
    gemini_agent_model: str = "gemini-3-flash-preview"
    gemini_editorial_model: str = "gemini-3-flash-preview"
    gemini_image_model: str = "gemini-3.1-flash-image-preview"
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    sse_step_delay_ms: int = 180

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_string_list(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, list):
            return value
        raise ValueError("List settings must be a comma-separated string or a list.")

    def require_genai_credentials(self) -> None:
        if self.google_api_key or self.google_cloud_project:
            return
        raise ValueError(
            "Missing Gemini credentials. Set GOOGLE_API_KEY for API-key auth, or set GOOGLE_CLOUD_PROJECT and use Vertex AI credentials."
        )

    def use_vertex_ai_backend(self) -> bool:
        if self.google_genai_use_vertexai:
            return True
        return not bool(self.google_api_key)

    def configure_google_genai_environment(self) -> None:
        self.require_genai_credentials()
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE" if self.use_vertex_ai_backend() else "FALSE"
        if self.google_api_key:
            os.environ["GOOGLE_API_KEY"] = self.google_api_key
        if self.google_cloud_project:
            os.environ["GOOGLE_CLOUD_PROJECT"] = self.google_cloud_project
        if self.google_cloud_location:
            os.environ["GOOGLE_CLOUD_LOCATION"] = self.google_cloud_location

    def require_cloud_project_for_deploy(self) -> None:
        if not self.google_cloud_project:
            raise ValueError(
                "Missing GOOGLE_CLOUD_PROJECT. A Google Cloud project is still required for Cloud Run deployment."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
