"""
Unified LLM client — Groq (SDK natif ou LiteLLM) / Anthropic / OpenAI / Ollama.

Configure via .env:
  LLM_PROVIDER=groq
  LLM_MODEL=openai/gpt-oss-120b
  GROQ_API_KEY=gsk_...
"""

from __future__ import annotations

import json
import os
from typing import Any

import litellm

from core.config import settings
from core.logging_config import get_logger

log = get_logger(__name__)

litellm.suppress_debug_info = True

# Modèle fiable pour function calling si gpt-oss échoue
_GROQ_TOOL_FALLBACK = "groq/llama-3.3-70b-versatile"


def _configure() -> None:
    if settings.anthropic_api_key:
        os.environ.setdefault("ANTHROPIC_API_KEY", settings.anthropic_api_key)
    if settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)
    if settings.groq_api_key:
        os.environ.setdefault("GROQ_API_KEY", settings.groq_api_key)
    if settings.ollama_base_url:
        os.environ.setdefault("OLLAMA_API_BASE", settings.ollama_base_url)


def groq_model_id(model: str) -> str:
    return model.removeprefix("groq/")


def groq_litellm_model(model: str) -> str:
    clean = groq_model_id(model)
    return clean if clean.startswith("groq/") else f"groq/{clean}"


def _groq_sdk_available() -> bool:
    try:
        import groq  # noqa: F401

        return True
    except ImportError:
        return False


class LLMClient:
    def __init__(self) -> None:
        _configure()
        self._model = settings.llm_model
        self._max_tokens = settings.llm_max_tokens
        self._use_groq_sdk = settings.llm_provider == "groq" and _groq_sdk_available()
        if settings.llm_provider == "groq" and not self._use_groq_sdk:
            log.warning(
                "llm.groq_sdk_missing",
                hint="pip install groq — repli LiteLLM activé",
            )
        log.info(
            "llm.configured",
            provider=settings.llm_provider,
            model=self._model,
            groq_sdk=self._use_groq_sdk,
            enabled=settings.llm_enabled,
        )

    @property
    def model(self) -> str:
        return self._model

    async def call_with_tool(
        self,
        messages: list[dict],
        tool: dict,
        system: str,
        max_tokens: int | None = None,
    ) -> tuple[dict, int]:
        full_messages = [{"role": "system", "content": system}, *messages]
        tool_name = tool["function"]["name"]
        limit = max_tokens or self._max_tokens

        if settings.llm_provider == "groq" and self._use_groq_sdk:
            try:
                response = await self._groq_sdk_completion(full_messages, tool, tool_name, limit)
            except Exception as e:
                log.warning("llm.groq_sdk_failed", error=str(e))
                response = await self._groq_litellm_completion(full_messages, tool, tool_name, limit)
        elif settings.llm_provider == "groq":
            response = await self._groq_litellm_completion(full_messages, tool, tool_name, limit)
        else:
            response = await self._litellm_completion(full_messages, tool, tool_name, limit)

        choice = response.choices[0]
        tool_calls = choice.message.tool_calls
        if not tool_calls:
            raise ValueError(f"LLM '{self._model}' did not call tool '{tool_name}'")

        arguments = json.loads(tool_calls[0].function.arguments)
        usage = response.usage
        tokens_used = (usage.prompt_tokens or 0) + (usage.completion_tokens or 0)
        return arguments, tokens_used

    async def _groq_sdk_completion(
        self,
        messages: list[dict],
        tool: dict,
        tool_name: str,
        max_tokens: int,
    ) -> Any:
        from groq import AsyncGroq

        client = AsyncGroq(api_key=settings.groq_api_key)
        model = groq_model_id(self._model)
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "tools": [tool],
            "tool_choice": {"type": "function", "function": {"name": tool_name}},
            "max_completion_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
        }
        if settings.groq_reasoning_effort and "gpt-oss" in model:
            kwargs["reasoning_effort"] = settings.groq_reasoning_effort
        return await client.chat.completions.create(**kwargs)

    async def _groq_litellm_completion(
        self,
        messages: list[dict],
        tool: dict,
        tool_name: str,
        max_tokens: int,
    ) -> Any:
        primary = groq_litellm_model(self._model)
        for model in (primary, _GROQ_TOOL_FALLBACK):
            try:
                return await litellm.acompletion(
                    model=model,
                    messages=messages,
                    tools=[tool],
                    tool_choice={"type": "function", "function": {"name": tool_name}},
                    max_tokens=max_tokens,
                    temperature=0.2,
                )
            except Exception as e:
                log.warning("llm.groq_litellm_failed", model=model, error=str(e))
        raise RuntimeError("Groq indisponible — vérifiez GROQ_API_KEY et pip install groq litellm")

    async def _litellm_completion(
        self,
        messages: list[dict],
        tool: dict,
        tool_name: str,
        max_tokens: int,
    ) -> Any:
        return await litellm.acompletion(
            model=self._model,
            messages=messages,
            tools=[tool],
            tool_choice={"type": "function", "function": {"name": tool_name}},
            max_tokens=max_tokens,
        )

    async def complete_text(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int | None = None,
        temperature: float = 0.3,
    ) -> str:
        if not settings.llm_enabled:
            return ""
        limit = max_tokens or min(self._max_tokens, 600)
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        try:
            if settings.llm_provider == "groq" and self._use_groq_sdk:
                try:
                    from groq import AsyncGroq

                    client = AsyncGroq(api_key=settings.groq_api_key)
                    model = groq_model_id(self._model)
                    kwargs: dict[str, Any] = {
                        "model": model,
                        "messages": messages,
                        "max_completion_tokens": limit,
                        "temperature": temperature,
                        "stream": False,
                    }
                    if settings.groq_reasoning_effort and "gpt-oss" in model:
                        kwargs["reasoning_effort"] = settings.groq_reasoning_effort
                    response = await client.chat.completions.create(**kwargs)
                    return (response.choices[0].message.content or "").strip()
                except Exception as e:
                    log.warning("llm.groq_sdk_text_failed", error=str(e))

            model = (
                groq_litellm_model(self._model)
                if settings.llm_provider == "groq"
                else self._model
            )
            response = await litellm.acompletion(
                model=model,
                messages=messages,
                max_tokens=limit,
                temperature=temperature,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as e:
            log.warning("llm.complete_text_failed", error=str(e))
            return ""


llm_client = LLMClient()
