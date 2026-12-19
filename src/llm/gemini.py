"""Gemini structured chat adapter for matcher stages."""
from langchain_google_genai import ChatGoogleGenerativeAI

from configs.core import settings
from src.llm.base import _convert_messages


class GeminiProvider:
    def __init__(self, model):
        self.llm = ChatGoogleGenerativeAI(
            model=model, api_key=settings.llm.GOOGLE_API_KEY, temperature=0,
            max_tokens=4096, request_timeout=settings.llm.GEMINI_TIMEOUT,
        )

    async def agenerate(self, messages, response_format):
        structured = self.llm.with_structured_output(response_format, method="json_schema")
        return await structured.ainvoke(_convert_messages(messages))
