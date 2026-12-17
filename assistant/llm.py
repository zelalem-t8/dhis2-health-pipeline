"""One client for any OpenAI-compatible provider. Switch with LLM_PROVIDER / LLM_MODEL in .env."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from assistant.settings import ROOT

PROVIDERS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", "gemini-3.5-flash-lite"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
}


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    base_url: str
    api_key: str
    model: str


def load_config(provider: str | None = None) -> LLMConfig:
    load_dotenv(ROOT / ".env")
    provider = (provider or os.getenv("LLM_PROVIDER", "gemini")).lower()
    if provider not in PROVIDERS:
        raise RuntimeError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)}, not '{provider}'")
    base_url, key_var, default_model = PROVIDERS[provider]
    api_key = os.getenv(key_var)
    if not api_key:
        raise RuntimeError(f"Set {key_var} in .env to use {provider}")
    return LLMConfig(provider, base_url, api_key, os.getenv("LLM_MODEL") or default_model)


def make_client(config: LLMConfig):
    from openai import OpenAI  # imported lazily: only answering questions needs it

    # Free tiers return 429s under load; the SDK backs off and retries.
    return OpenAI(base_url=config.base_url, api_key=config.api_key, timeout=90, max_retries=5)
