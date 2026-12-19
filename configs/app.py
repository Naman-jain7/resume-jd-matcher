from pydantic_settings import BaseSettings, SettingsConfigDict

from pydantic import Field


class AppConfig(BaseSettings):
    """Core application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = Field(default="Resume JD Matcher", validation_alias="APP_NAME")
    APP_VERSION: str = Field(default="1.0.0", validation_alias="APP_VERSION")

    SECRET_KEY: str = Field(default="", validation_alias="SECRET_KEY")
    
    LANGCHAIN_PROJECT: str = Field(default="resume-matcher", validation_alias="LANGCHAIN_PROJECT")
