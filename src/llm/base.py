from abc import ABC, abstractmethod
from typing import Any
from collections.abc import AsyncIterator
from configs.llm import ProviderConfig
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

import re

class BaseLLMProvider(ABC):
    @abstractmethod
    def __init__(self, config: ProviderConfig) -> None:
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    async def generate_stream(self, messages: list[dict], **kwargs) -> AsyncIterator[Any]:
        pass

    @abstractmethod
    async def generate_structured(self, messages: list[dict], schema: type, **kwargs):
        pass

    @abstractmethod
    async def is_available(self) -> bool:  # quick health ping
        pass

    @property
    @abstractmethod
    def config(self) -> ProviderConfig:
        pass


def _convert_messages(messages: list[Any]) -> list[BaseMessage]:
    """Convert a list of dicts or LangChain messages into LangChain message objects."""
    formatted: list[BaseMessage] = []

    for msg in messages:
        if isinstance(msg, BaseMessage):
            formatted.append(msg)
        elif isinstance(msg, dict):
            role = msg.get("role", "user").lower()
            content = msg.get("content", "")
            if role == "system":
                formatted.append(SystemMessage(content=content))
            elif role == "assistant":
                formatted.append(AIMessage(content=content))
            else:
                formatted.append(HumanMessage(content=content))
        else:
            formatted.append(HumanMessage(content=str(msg)))

    return formatted

def _clean_markdown_json(raw_str: str) -> str:
    """Strip markdown code block fences (e.g. ```json ... ```) and extract JSON body."""
    if not raw_str:
        return ""

    cleaned = re.sub(r"^\s*```(?:json)?\s*", "", raw_str, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```\s*$", "", cleaned)

    first_brace = cleaned.find("{")
    first_bracket = cleaned.find("[")
    indices = [i for i in [first_brace, first_bracket] if i != -1]
    if indices:
        start_idx = min(indices)
        last_brace = cleaned.rfind("}")
        last_bracket = cleaned.rfind("]")
        end_idx = max(last_brace, last_bracket)
        if end_idx >= start_idx:
            cleaned = cleaned[start_idx : end_idx + 1]

    return cleaned.strip()