from dotenv import load_dotenv
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from configs.llm import LLMSettings
from configs.embeddings import EmbeddingSettings
from configs.app import AppConfig
from configs.db import DatabaseConfig


load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[1]
    

class Settings(BaseSettings):
    """Master Settings Object."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm: LLMSettings = Field(default_factory=lambda: LLMSettings())
    embedding: EmbeddingSettings = Field(default_factory=lambda: EmbeddingSettings())
    db: DatabaseConfig = Field(default_factory=lambda: DatabaseConfig())
    app: AppConfig = Field(default_factory=lambda: AppConfig())


settings = Settings()
