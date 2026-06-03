from __future__ import annotations

import json
import logging
from typing import Any

from huggingface_hub import AsyncInferenceClient
from huggingface_hub.errors import HfHubHTTPError, InferenceTimeoutError

from src.core.config import Settings
from src.prompts.system_prompt import SYSTEM_PROMPT
from src.prompts.tool_router_prompt import TOOL_ROUTER_PROMPT


logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate_reply(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        messages = self._build_messages(user_message=user_message, context=context)

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
            )
        except InferenceTimeoutError as exc:
            logger.warning("Hugging Face request timed out.")
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("Hugging Face returned an HTTP error: %s", detail)
            raise RuntimeError(f"The language model service returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("Hugging Face request failed: %s", exc)
            raise RuntimeError(f"The language model request failed: {exc}") from exc

        return self._parse_response(response)

    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        messages = [
            {"role": "system", "content": f"{TOOL_ROUTER_PROMPT}\n\nContext:\n{context or 'No saved context yet.'}"},
            {"role": "user", "content": user_message},
        ]

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=350,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("Hugging Face router request timed out.")
            raise RuntimeError("The routing model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("Hugging Face router returned an HTTP error: %s", detail)
            raise RuntimeError(f"The routing model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("Hugging Face router request failed: %s", exc)
            raise RuntimeError(f"The routing model request failed: {exc}") from exc

        return self._parse_response(response)

    async def generate_tool_response(
        self,
        user_message: str,
        context: str,
        tool_name: str,
        tool_result: dict[str, Any],
    ) -> str:
        token, model_id = self.settings.require_hugging_face()
        messages = self._build_tool_messages(
            user_message=user_message,
            context=context,
            tool_name=tool_name,
            tool_result=tool_result,
        )

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=650,
                temperature=0.55,
            )
        except InferenceTimeoutError as exc:
            logger.warning("Hugging Face tool response request timed out.")
            raise RuntimeError("The language model timed out while writing the tool response.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("Hugging Face tool response returned an HTTP error: %s", detail)
            raise RuntimeError(f"The language model returned an error while writing the tool response: {detail}") from exc
        except Exception as exc:
            logger.warning("Hugging Face tool response request failed: %s", exc)
            raise RuntimeError(f"The language model request failed while writing the tool response: {exc}") from exc

        return self._parse_response(response)

    @staticmethod
    async def _chat_completion(
        token: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
        temperature: float = 0.7,
    ) -> object:
        client = AsyncInferenceClient(provider="auto", api_key=token, timeout=30)
        return await client.chat_completion(
            model=model_id,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )

    @staticmethod
    def _build_messages(user_message: str, context: str) -> list[dict[str, str]]:
        system_content = f"{SYSTEM_PROMPT}\n\nContext:\n{context or 'No saved context yet.'}"
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_message},
        ]

    @staticmethod
    def _build_tool_messages(
        user_message: str,
        context: str,
        tool_name: str,
        tool_result: dict[str, Any],
    ) -> list[dict[str, str]]:
        tool_result_json = json.dumps(tool_result, ensure_ascii=False, default=str)
        system_content = (
            f"{SYSTEM_PROMPT}\n\n"
            "You are writing the final answer after an internal tool has already run.\n"
            "Use the tool result as the source of truth. Do not expose raw JSON, internal tool names, or implementation details.\n"
            "Answer the user's actual question conversationally, using recent conversation context when helpful.\n"
            "If the tool produced estimates, say they are estimates and explain uncertainty naturally.\n"
            "If the tool produced a plan, make it feel like coaching rather than a report.\n\n"
            f"Context:\n{context or 'No saved context yet.'}"
        )
        user_content = (
            f"User question:\n{user_message}\n\n"
            f"Internal tool used:\n{tool_name}\n\n"
            f"Tool result:\n{tool_result_json}\n\n"
            "Write the final response to the user."
        )
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_content},
        ]

    @staticmethod
    def _parse_response(payload: object) -> str:
        choices = getattr(payload, "choices", None)
        if choices:
            message = getattr(choices[0], "message", None)
            content = getattr(message, "content", None)
            if isinstance(content, str) and content.strip():
                return content.strip()
        raise RuntimeError("The language model returned an unexpected response.")
