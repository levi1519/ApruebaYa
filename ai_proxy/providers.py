import json
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEEPSEEK_DEFAULT_MODEL = "deepseek-chat"
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
GROK_BASE_URL = "https://api.x.ai/v1"
GROK_DEFAULT_MODEL = "grok-4.3"


async def call_deepseek_async(
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any] | None:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        logger.error("call_deepseek_async: DEEPSEEK_API_KEY not configured")
        return None

    base_url = os.getenv("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL)
    resolved_model = model or os.getenv("DEEPSEEK_MODEL", DEEPSEEK_DEFAULT_MODEL)
    resolved_max_tokens = max_tokens or 8192
    timeout = float(os.getenv("AI_PROXY_TIMEOUT_SECONDS", "120"))

    payload = {
        "model": resolved_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "max_tokens": resolved_max_tokens,
        "response_format": {"type": "json_object"},
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except httpx.TimeoutException:
        logger.error("call_deepseek_async: timeout after %ss", timeout)
        return None
    except httpx.HTTPStatusError as e:
        logger.error("call_deepseek_async: HTTP error %s — %s", e, e.response.text[:500])
        return None
    except Exception as e:
        logger.error("call_deepseek_async: unexpected error — %s", str(e), exc_info=True)
        return None


async def call_grok_async(
    system_prompt: str,
    user_prompt: str,
    model: str | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any] | None:
    api_key = os.getenv("GROK_API_KEY", "").strip()
    if not api_key:
        logger.error("call_grok_async: GROK_API_KEY not configured")
        return None

    resolved_model = model or os.getenv("GROK_MODEL", GROK_DEFAULT_MODEL)
    resolved_max_tokens = max_tokens or 8192
    timeout = float(os.getenv("AI_PROXY_TIMEOUT_SECONDS", "120"))

    payload = {
        "model": resolved_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "max_tokens": resolved_max_tokens,
        "response_format": {"type": "json_object"},
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(
                f"{GROK_BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
            )
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except httpx.TimeoutException:
        logger.error("call_grok_async: timeout after %ss", timeout)
        return None
    except httpx.HTTPStatusError as e:
        logger.error("call_grok_async: HTTP error %s — %s", e, e.response.text[:500])
        return None
    except Exception as e:
        logger.error("call_grok_async: unexpected error — %s", str(e), exc_info=True)
        return None
