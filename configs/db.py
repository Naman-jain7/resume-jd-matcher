from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Any

from pydantic import AliasChoices, Field, model_validator

class DatabaseConfig(BaseSettings):
    """PostgreSQL connection settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DB_DSN: str | None = Field(default=None, validation_alias=AliasChoices("DB_DSN", "DATABASE_URL"))
    
    @model_validator(mode="before")
    @classmethod
    def preprocess_empty_strings(cls, values: Any) -> Any:
        if isinstance(values, dict):
            return {
                k: (None if isinstance(v, str) and v.strip() == "" else v)
                for k, v in values.items()
            }
        return values