from collections.abc import AsyncIterator, Iterator
from typing import Any, Union, Optional, Type, List, Dict

from langchain_ollama import ChatOllama
from langsmith import traceable
from pydantic import BaseModel

from configs.core import settings
from src.llm.base import _convert_messages, _clean_markdown_json
from src.utils.exception import ExternalServiceError
from src.utils.logger import LLM_LOGGER



class OllamaProvider:
    """Client for local Ollama generation."""

    def __init__(
        self,
        temperature: float = settings.llm.DEFAULT_TEMPERATURE,
        think: bool = False,
        num_predict: int = settings.llm.DEFAULT_MAX_TOKENS,
        model: str | None = None,
        **default_kwargs: Any,
    ) -> None:

        self._validate_connection()

        self.model = model or settings.llm.OLLAMA_DEFAULT_MODEL
        self.temperature = temperature
        self.num_predict = num_predict
        self.default_kwargs = default_kwargs

        self.llm = ChatOllama(
            model=self.model,
            base_url=settings.llm.OLLAMA_BASE_URL,
            temperature=self.temperature,
            num_predict=self.num_predict,
            reasoning=think,
            client_kwargs={"timeout": 120.0, "headers": {"Connection": "close"}},
            validate_model_on_init=True,
            **self.default_kwargs,
        )

        LLM_LOGGER.info(
            "Ollama Local provider initialized: model=%s",
            self.model,
        )

    def _validate_connection(self) -> None:
        """Ping the local Ollama endpoint to verify it is reachable."""
        import urllib.request

        # Strips trailing slash if present and builds the root ping path
        base_url = settings.llm.OLLAMA_BASE_URL

        try:
            # A simple GET request to the root Ollama port (returns 'Ollama is running')
            with urllib.request.urlopen(base_url, timeout=2.0) as response:
                if response.status != 200:
                    raise Exception(f"Received status code {response.status}")
        except Exception as e:
            raise ExternalServiceError(
                message="Local Ollama service is not running or unreachable.",
                payload={"base_url": base_url, "original_error": str(e)},
            )

    def generate(
        self,
        messages: list[dict[str, str]],
        response_format: Optional[Type[BaseModel]] = None,
    ) -> Union[str, BaseModel]:
        """Generate a synchronous answer from a local Ollama model."""

        formatted_messages = _convert_messages(messages)
        try:
            if response_format:
                try:
                    structured_llm = self.llm.with_structured_output(response_format)
                    return response_format.model_validate(structured_llm.invoke(formatted_messages))
                except Exception as struct_err:
                    LLM_LOGGER.warning(
                        "Local Ollama with_structured_output failed (%s), falling back to raw JSON parsing.",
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
                message=f"Local Ollama generation failed: {str(e)}",
                payload={"model": self.model},
            ) from e

    async def agenerate(
        self,
        messages: List[Dict[str, str]],
        response_format: Optional[Type[BaseModel]] = None,
    ) -> Union[str, BaseModel]:
        """Generate an asynchronous answer (great for concurrent API tasks)."""
        formatted_messages = _convert_messages(messages)
        try:
            if response_format:
                try:
                    structured_llm = self.llm.with_structured_output(response_format)
                    return response_format.model_validate(await structured_llm.ainvoke(formatted_messages))
                except Exception as struct_err:
                    LLM_LOGGER.warning(
                        "Local Ollama async with_structured_output failed (%s), falling back to raw JSON parsing.",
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
                message=f"Local Ollama async generation failed: {str(e)}",
                payload={"model": self.model},
            ) from e

    def stream(
        self,
        messages: List[Dict[str, str]],
    ) -> Iterator[str]:
        """Stream chunks of the response in real-time."""

        formatted_messages = _convert_messages(messages)
        try:
            for chunk in self.llm.stream(formatted_messages):
                if chunk.content:
                    yield str(chunk.text)
        except Exception as e:
            raise ExternalServiceError(
                message=f"Local Ollama streaming interrupted: {str(e)}",
                payload={"model": self.model},
            ) from e

    async def astream(
        self,
        messages: List[Dict[str, str]],
    ) -> AsyncIterator[str]:
        """Asynchronously stream chunks of the response in real-time."""

        formatted_messages = _convert_messages(messages)
        try:
            async for chunk in self.llm.astream(formatted_messages):
                yield str(chunk.text)

        except Exception as e:
            raise ExternalServiceError(
                message=f"Local Ollama async streaming interrupted: {str(e)}",
                payload={"model": self.model},
            ) from e

