"""Application configuration.

Central ``Settings`` object loaded from environment / ``.env`` via
pydantic-settings. All tunables (LLM, vector store, database, CORS, upload
limits) live here so nothing else in the codebase reads ``os.environ`` directly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the backend service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    app_name: str = "AI Due Diligence Copilot"
    version: str = "0.1.0"
    environment: str = Field(default="development")
    debug: bool = False

    # --- LLM (Anthropic) ---
    # ┌────────────────────────────────────────────────────────────────────┐
    # │ 👉 API KEY GOES HERE (indirectly).                                  │
    # │ Do NOT hard-code your key in this file. Instead, copy               │
    # │ `backend/.env.example` to `backend/.env` and set:                   │
    # │     ANTHROPIC_API_KEY=sk-ant-...                                    │
    # │ This field is populated from that env var at startup. Leaving it    │
    # │ unset runs the app fully offline with a deterministic MockLLM.      │
    # │ Get a key at https://console.anthropic.com/settings/keys           │
    # └────────────────────────────────────────────────────────────────────┘
    anthropic_api_key: Optional[str] = Field(default=None)
    anthropic_model: str = Field(default="claude-sonnet-5")
    llm_max_tokens: int = Field(default=2048, ge=1)
    llm_temperature: float = Field(default=0.2, ge=0.0, le=1.0)

    # --- Vector store ---
    # Empty QDRANT_URL -> services fall back to an in-memory vector store.
    qdrant_url: Optional[str] = Field(default=None)
    qdrant_api_key: Optional[str] = Field(default=None)
    embedding_model: str = Field(default="BAAI/bge-small-en-v1.5")

    # --- Database ---
    database_url: str = Field(default="sqlite+aiosqlite:///./dd_copilot.db")

    # --- CORS ---
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:5173",
        ]
    )

    # --- Upload limits ---
    max_upload_size_mb: int = Field(default=50, ge=1)
    max_batch_files: int = Field(default=50, ge=1)
    allowed_extensions: list[str] = Field(
        default_factory=lambda: [
            "pdf", "pptx", "docx", "xlsx", "xls", "csv",
            "md", "markdown", "txt", "png", "jpg", "jpeg", "tiff",
        ]
    )

    @field_validator("cors_origins", "allowed_extensions", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept a comma-separated string from env for list fields."""
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    def extension_allowed(self, filename: str) -> bool:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        return ext in {e.lower() for e in self.allowed_extensions}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide cached settings singleton."""
    return Settings()
