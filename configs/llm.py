from typing import Optional

from pydantic import AliasChoices, BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict



class ProviderConfig(BaseModel):
    name: str
    model: str
    api_key: Optional[str] | None
    base_url: Optional[str] = None
    priority: int  # lower = tried first

class RetryConfig:
    max_attempts: int = 3
    min_wait: float = 1.0  # seconds
    max_wait: float = 60.0
    jitter: float = 2.0

class CircuitBreakerConfig:
    """Fallback class if circuit config not provided for any llm"""

    fail_threshold: int = 5
    cooldown: float = 30.0  # seconds before half-open

class LLMSettings(BaseSettings):
    """LLM and Provider Configurations."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    JD_EXTRACTION_PROVIDER: str = "ollama"
    JD_EXTRACTION_MODEL: str = ""
    EVIDENCE_ASSESSMENT_PROVIDER: str = "ollama"
    EVIDENCE_ASSESSMENT_MODEL: str = ""
    FALLBACK_PROVIDER: str = ""
    FALLBACK_MODEL: str = ""
    REWRITE_PROVIDER: str = "ollama"
    REWRITE_MODEL: str = ""

    GEMINI_DEFAULT_MODEL: str = Field(default="", validation_alias="GEMINI_DEFAULT_MODEL")
    GOOGLE_API_KEY: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    GEMINI_PRIORITY: int = Field(default=3, validation_alias="GEMINI_PRIORITY")
    GEMINI_TIMEOUT: float = Field(default=30.0, validation_alias="GEMINI_TIMEOUT")

    OPENROUTER_DEFAULT_MODEL: str = Field(default="", validation_alias="OPENROUTER_DEFAULT_MODEL")
    OPENROUTER_API_KEY: str | None = Field(default=None, validation_alias="OPENROUTER_API_KEY")
    OPENROUTER_PRIORITY: int = Field(default=2, validation_alias="OPENROUTER_PRIORITY")
    OPENROUTER_TIMEOUT: float = Field(default=60.0, validation_alias="OPENROUTER_TIMEOUT")

    OLLAMA_CLOUD_DEFAULT_MODEL: str = Field(default="", validation_alias="OLLAMA_CLOUD_DEFAULT_MODEL")
    OLLAMA_CLOUD_API_KEY: str | None = Field(default=None, validation_alias=AliasChoices("OLLAMA_CLOUD_API_KEY", "OLLAMA_API_KEY"))
    OLLAMA_CLOUD_PRIORITY: int = Field(default=4, validation_alias=AliasChoices("OLLAMA_CLOUD_PRIORITY", "OLLAMA_PRIORITY"))
    OLLAMA_CLOUD_TIMEOUT: float = Field(default=60.0, validation_alias="OLLAMA_CLOUD_TIMEOUT")

    OLLAMA_DEFAULT_MODEL: str = Field(default="gemma3:4b", min_length=1, validation_alias=AliasChoices("OLLAMA_DEFAULT_MODEL", "OLLAMA_LOCAL_MODEL_NAME"))
    OLLAMA_BASE_URL: str = Field(default="http://localhost:11434", validation_alias=AliasChoices("OLLAMA_BASE_URL", "OLLAMA_LOCAL_BASE_URL"))
    OLLAMA_PRIORITY: int = Field(default=1, validation_alias=AliasChoices("OLLAMA_LOCAL_PRIORITY", "OLLAMA_PRIORITY"))

    DEFAULT_MAX_TOKENS: int = Field(default=1024, validation_alias="DEFAULT_MAX_TOKENS")
    DEFAULT_TEMPERATURE: float = Field(default=0.3, validation_alias="DEFAULT_TEMPERATURE")

