from pydantic_settings import BaseSettings, SettingsConfigDict

from pydantic import Field, model_validator

class EmbeddingSettings(BaseSettings):
    """Embedding model and chunking settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
    
    EMBEDDING_PROVIDER: str = ""
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"

    HUGGINGFACEHUB_API_TOKEN: str = Field(default="", validation_alias="HUGGINGFACEHUB_API_TOKEN")
    
    EMBEDDING_MODEL: str = Field(default="", validation_alias="EMBEDDING_MODEL")
    EMBEDDING_DIMENSION: str = Field(default="", validation_alias="EMBEDDING_DIMENSION")

    RERANKER_MODEL: str = Field(default="", validation_alias="RERANKER_MODEL")
