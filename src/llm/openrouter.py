from collections.abc import AsyncIterator, Iterator
from typing import Any, List, Dict, Optional, Type, Union

from langchain_openai import ChatOpenAI
from langsmith import traceable
from pydantic import BaseModel, SecretStr

from configs.core import settings
from src.llm.base import _convert_messages, _clean_markdown_json
from src.utils.exception import ExternalServiceError
from src.utils.logger import LLM_LOGGER



class OpenRouterProvider:
    """Client for OpenRouter generation."""

    def __init__(
        self,
        temperature: float = settings.llm.DEFAULT_TEMPERATURE,
        max_completion_tokens: int = settings.llm.DEFAULT_MAX_TOKENS,
        model: str | None = None,
        **default_kwargs: Any,
    ) -> None:

        self.model = model or settings.llm.OPENROUTER_DEFAULT_MODEL
        self.temperature = temperature
        self.max_completion_tokens = max_completion_tokens
        self.default_kwargs = default_kwargs

        key = settings.llm.OPENROUTER_API_KEY
        self.llm = ChatOpenAI(
            model=self.model,
            api_key=SecretStr(key) if key else None,
            base_url="https://openrouter.ai/api/v1",
            temperature=self.temperature,
            max_completion_tokens=self.max_completion_tokens,
            timeout=settings.llm.OPENROUTER_TIMEOUT,
            **self.default_kwargs,
        )

        LLM_LOGGER.info(
            "OpenRouter provider initialized: model=%s",
            self.model,
        )

    @traceable(run_type="llm", name="OpenRouter_generate")
    def generate(
        self,
        messages: List[Dict[str, str]],
        response_format: Optional[Type[BaseModel]] = None,
    ) -> Union[str, BaseModel]:
        """Generate a synchronous answer."""

        formatted_messages = _convert_messages(messages)
        try:
            if response_format:
                try:
                    structured_llm = self.llm.with_structured_output(response_format)
                    return response_format.model_validate(structured_llm.invoke(formatted_messages))
                except Exception as struct_err:
                    LLM_LOGGER.warning(
                        "OpenRouter with_structured_output failed (%s), falling back to raw JSON parsing.",
                        type(struct_err).__name__,
                    )
                    response = self.llm.invoke(formatted_messages)
                    raw_text = str(response.text)
                    cleaned_json = _clean_markdown_json(raw_text)
                    return response_format.model_validate_json(cleaned_json)

            response = self.llm.invoke(formatted_messages)
            return str(response.text)

        except Exception as e:
            raise ExternalServiceError(
                message=f"Openrouter generation failed: {str(e)}",
                payload={"model": self.model},
            ) from e

    @traceable(run_type="llm", name="OpenRouter_agenerate")
    async def agenerate(
        self,
        messages: List[Dict[str, str]],
        response_format: Optional[Type[BaseModel]] = None,
    ) -> Union[str, BaseModel]:
        """Generate an asynchronous answer."""

        formatted_messages = _convert_messages(messages)
        try:
            if response_format:
                try:
                    structured_llm = self.llm.with_structured_output(response_format)
                    return response_format.model_validate(await structured_llm.ainvoke(formatted_messages))
                except Exception as struct_err:
                    LLM_LOGGER.warning(
                        "OpenRouter async with_structured_output failed (%s), falling back to raw JSON parsing.",
                        type(struct_err).__name__,
                    )
                    response = await self.llm.ainvoke(formatted_messages)
                    raw_text = str(response.text)
                    cleaned_json = _clean_markdown_json(raw_text)
                    return response_format.model_validate_json(cleaned_json)

            response = await self.llm.ainvoke(formatted_messages)
            return str(response.text)

        except Exception as e:
            raise ExternalServiceError(
                message=f"Openrouter async generation failed: {str(e)}",
                payload={"model": self.model},
            ) from e

    @traceable(run_type="llm", name="OpenRouter_stream")
    def stream(
        self,
        messages: List[Dict[str, str]],
    ) -> Iterator[str]:
        """Stream chunks of the response."""

        formatted_messages = _convert_messages(messages)

        try:
            for chunk in self.llm.stream(formatted_messages):
                if chunk.content:
                    yield str(chunk.text)

        except Exception as e:
            raise ExternalServiceError(
                message=f"Openrouter streaming interrupted: {str(e)}",
                payload={"model": self.model},
            ) from e

    @traceable(run_type="llm", name="OpenRouter_astream")
    async def astream(
        self,
        messages: List[Dict[str, str]],
    ) -> AsyncIterator[str]:
        """Asynchronously stream chunks of the response."""

        formatted_messages = _convert_messages(messages)

        try:
            async for chunk in self.llm.astream(formatted_messages):
                if chunk.content:
                    yield str(chunk.text)

        except Exception as e:
            raise ExternalServiceError(
                message=f"Openrouter async streaming interrupted: {str(e)}",
                payload={"model": self.model},
            ) from e

