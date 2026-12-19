"""Resolve stage routes once, then lazily share identical clients within a batch."""
import asyncio
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from pydantic import SecretStr
from configs.core import settings
from src.utils.logger import APP_LOGGER


@dataclass(frozen=True)
class Route:
    provider: str
    model: str

    @property
    def label(self):
        return f"{self.provider}:{self.model}"


def validate(stage, route):
    keys = {"ollama": None, "gemini": "GOOGLE_API_KEY", "openrouter": "OPENROUTER_API_KEY",
            "ollama_cloud": "OLLAMA_CLOUD_API_KEY"}
    if route.provider not in keys or (stage == "EMBEDDING" and route.provider == "ollama_cloud"):
        raise ValueError(f"Unsupported {stage}_PROVIDER. See .env.example for supported providers.")
    if not route.model:
        raise ValueError(f"Set {stage}_MODEL for {route.provider}.")
    key = keys[route.provider]
    if key and not (getattr(settings.llm, key) or "").strip():
        raise ValueError(f"{stage}_PROVIDER requires {key}.")
    return route


@lru_cache(maxsize=1)
def routes():
    config = settings.llm
    resolved = {}
    for stage in ("JD_EXTRACTION", "EVIDENCE_ASSESSMENT", "FALLBACK", "REWRITE"):
        provider = getattr(config, stage + "_PROVIDER").strip().lower()
        model = getattr(config, stage + "_MODEL").strip()
        if stage == "FALLBACK" and not provider:
            primary = resolved["EVIDENCE_ASSESSMENT"]
            provider = primary.provider
            model = model or primary.model
        default = getattr(config, provider.upper() + "_DEFAULT_MODEL", "")
        resolved[stage] = validate(stage, Route(provider, model or default.strip()))

    # Legacy installations often have an unrelated sentence-transformers EMBEDDING_MODEL.
    embed = settings.embedding
    provider = embed.EMBEDDING_PROVIDER.strip().lower()
    model = embed.EMBEDDING_MODEL.strip() if provider else ""
    if not provider or provider == "ollama":
        model = model or embed.OLLAMA_EMBED_MODEL.strip()
    resolved["EMBEDDING"] = validate("EMBEDDING", Route(provider or "ollama", model))
    return resolved


def build_chat(route):
    if route.provider == "ollama":
        from src.llm.ollama import OllamaProvider
        return OllamaProvider(model=route.model, temperature=0, num_ctx=16384, num_predict=4096)
    if route.provider == "gemini":
        from src.llm.gemini import GeminiProvider
        return GeminiProvider(model=route.model)
    if route.provider == "openrouter":
        from src.llm.openrouter import OpenRouterProvider
        return OpenRouterProvider(model=route.model, temperature=0, max_completion_tokens=4096)
    if route.provider == "ollama_cloud":
        from src.llm.ollama_cloud import OllamaProvider
        return OllamaProvider(model=route.model, temperature=0, max_completion_tokens=4096)
    raise ValueError("Unsupported chat provider")


class ProviderFactory:
    def __init__(self):
        self.routes = routes()
        self.clients = {}
        self.lock = asyncio.Lock()
        self.digests = {}

    async def chat(self, stage):
        route = self.routes[stage]
        async with self.lock:
            if route not in self.clients:
                self.clients[route] = await asyncio.to_thread(build_chat, route)
            return self.clients[route]

    def discover(self):
        if not any(self.routes[s].provider == "ollama" for s in
                   ("JD_EXTRACTION", "EVIDENCE_ASSESSMENT", "EMBEDDING")):
            return
        from ollama import Client
        client = Client(host=settings.llm.OLLAMA_BASE_URL, timeout=15)
        try:
            self.digests = {m.model: m.digest for m in client.list().models if m.digest}
        except Exception as exc:
            APP_LOGGER.warning("ollama_discovery_failed type=%s", type(exc).__name__)
        finally:
            client.close()

    def digest(self, stage):
        route = self.routes[stage]
        if route.provider != "ollama":
            return "unknown"
        return self.digests.get(route.model) or self.digests.get(route.model + ":latest", "unknown")

    def version(self, stage):
        route = self.routes[stage]
        if route.provider != "ollama":
            return route.label
        digest = self.digest(stage)
        if digest == "unknown":
            return ""
        # Ollama digests identify immutable content. Preserve local plan and vector cache keys.
        return f"{route.model}@{digest}" if stage == "EMBEDDING" else digest


@contextmanager
def embedding_client(route):
    if route.provider == "ollama":
        from ollama import Client
        client = Client(host=settings.llm.OLLAMA_BASE_URL, timeout=90)
        try:
            yield client
        finally:
            client.close()
    elif route.provider == "gemini":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        key = settings.llm.GOOGLE_API_KEY
        yield GoogleGenerativeAIEmbeddings(model=route.model, api_key=SecretStr(key) if key else None)
    elif route.provider == "openrouter":
        from openai import OpenAI
        with OpenAI(api_key=settings.llm.OPENROUTER_API_KEY, base_url="https://openrouter.ai/api/v1",
                    timeout=settings.llm.OPENROUTER_TIMEOUT) as client:
            yield client
    else:
        raise ValueError("Unsupported embedding provider")
