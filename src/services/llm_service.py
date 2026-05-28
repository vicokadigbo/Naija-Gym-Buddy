from __future__ import annotations

import logging

import httpx

from src.core.config import Settings
from src.prompts.system_prompt import SYSTEM_PROMPT


logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate_reply(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        payload = {
            "inputs": self._build_prompt(user_message=user_message, context=context),
            "parameters": {"max_new_tokens": 220, "temperature": 0.4, "return_full_text": False},
        }
        url = f"https://api-inference.huggingface.co/models/{model_id}"
        headers = {"Authorization": f"Bearer {token}"}

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            logger.warning("Hugging Face request timed out.")
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _short_response_text(exc.response)
            logger.warning(
                "Hugging Face returned status %s: %s",
                exc.response.status_code,
                detail,
            )
            raise RuntimeError(f"The language model service returned {exc.response.status_code}: {detail}") from exc
        except httpx.HTTPError as exc:
            logger.warning("Hugging Face request failed: %s", exc)
            raise RuntimeError(f"The language model request failed: {exc}") from exc

        return self._parse_response(response.json())

    @staticmethod
    def _build_prompt(user_message: str, context: str) -> str:
        return f"{SYSTEM_PROMPT}\n\nContext:\n{context or 'No saved context yet.'}\n\nUser:\n{user_message}\n\nAssistant:"

    @staticmethod
    def _parse_response(payload: object) -> str:
        if isinstance(payload, list) and payload:
            first = payload[0]
            if isinstance(first, dict):
                text = first.get("generated_text") or first.get("summary_text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
        if isinstance(payload, dict):
            text = payload.get("generated_text")
            if isinstance(text, str) and text.strip():
                return text.strip()
            error = payload.get("error")
            if isinstance(error, str):
                raise RuntimeError(f"The language model returned an error: {error}")
        raise RuntimeError("The language model returned an unexpected response.")


def _short_response_text(response: httpx.Response) -> str:
    text = response.text.strip()
    if not text:
        return "empty response"
    return text[:300]
