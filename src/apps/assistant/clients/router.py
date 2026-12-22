"""
The LiteLLM router in front of the model API, so one failing key or provider doesn't take the
assistant down.

- The primary model gets one deployment per key (LLM_API_KEY + LLM_API_KEYS). Requests are spread
  across them; a key that is rate limited (429) or failing rests for LLM_ROUTER_COOLDOWN seconds
  while the others carry on. A 429 switches straight away; timeouts and 5xx are retried first.
- When every primary key has failed, the router moves through LLM_FALLBACK_1 … LLM_FALLBACK_5 in
  order (another model, or another OpenAI-compatible provider with its own keys).
- One router per process, so it remembers which keys are resting between requests.

Every endpoint is treated as OpenAI-compatible (Groq, OpenRouter, Together, Cerebras, OpenAI…).
"""

from __future__ import annotations

import functools
import logging
from dataclasses import dataclass
from typing import Any

import litellm
from django.conf import settings
from litellm import Router
from litellm.router import RetryPolicy

PRIMARY = "primary"
PREFIX = "openai/"  # LiteLLM's name for "any OpenAI-compatible API at api_base"

# Quiet by default: no telemetry, no banners, and provider-specific options (reasoning effort,
# usage in streams) are dropped where a fallback provider doesn't support them.
litellm.telemetry = False
litellm.suppress_debug_info = True
litellm.drop_params = True
for name in ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy"):
    logging.getLogger(name).setLevel(logging.WARNING)


@dataclass(frozen=True)
class Target:
    """One model at one endpoint, with the keys that may call it."""

    group: str
    model: str
    base_url: str
    api_keys: tuple[str, ...]


def targets() -> list[Target]:
    """The primary model, then the fallbacks in order; anything without a key is left out."""
    found = [Target(PRIMARY, settings.LLM_MODEL, settings.LLM_BASE_URL, tuple(settings.LLM_API_KEYS))]
    for n, fallback in enumerate(settings.LLM_FALLBACKS, start=1):
        found.append(Target(f"fallback-{n}", fallback["model"], fallback["base_url"], tuple(fallback["api_keys"])))
    return [t for t in found if t.model and t.api_keys]


def model_list(chain: list[Target]) -> list[dict[str, Any]]:
    """One LiteLLM deployment per (model, key)."""
    deployments = []
    for target in chain:
        for index, key in enumerate(target.api_keys, start=1):
            params: dict[str, Any] = {"model": PREFIX + target.model, "api_key": key}
            if target.base_url:
                params["api_base"] = target.base_url
            deployments.append(
                {
                    "model_name": target.group,
                    "litellm_params": params,
                    "model_info": {"id": f"{target.group}-key-{index}"},
                }
            )
    return deployments


def fallback_order(chain: list[Target]) -> list[dict[str, list[str]]]:
    """The primary falls back to every fallback, tried in order."""
    rest = [t.group for t in chain if t.group != PRIMARY]
    return [{PRIMARY: rest}] if rest else []


def retry_policy() -> RetryPolicy:
    """
    Rate limits, bad keys and bad requests move straight to another key or model (waiting would only
    keep the visitor waiting); timeouts and provider errors get LLM_ROUTER_RETRIES more tries first.
    """
    retries = settings.LLM_ROUTER_RETRIES
    return RetryPolicy(
        RateLimitErrorRetries=0,
        AuthenticationErrorRetries=0,
        BadRequestErrorRetries=0,
        ContentPolicyViolationErrorRetries=0,
        NotFoundErrorRetries=0,
        TimeoutErrorRetries=retries,
        InternalServerErrorRetries=retries,
        ServiceUnavailableErrorRetries=retries,
        DefaultRetries=retries,
    )


@functools.cache
def router() -> Router:
    chain = targets()
    return Router(
        model_list=model_list(chain),
        fallbacks=fallback_order(chain),
        routing_strategy="simple-shuffle",
        num_retries=settings.LLM_ROUTER_RETRIES,
        retry_policy=retry_policy(),
        allowed_fails=settings.LLM_ROUTER_ALLOWED_FAILS,
        cooldown_time=settings.LLM_ROUTER_COOLDOWN,
        timeout=settings.ASSISTANT_TIMEOUT,
    )


def model_name(deployment: str) -> str:
    """The model's own name, as the provider calls it, from what LiteLLM reports."""
    return deployment.removeprefix(PREFIX)
