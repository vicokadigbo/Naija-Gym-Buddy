from __future__ import annotations

import json
import logging
from typing import Any

from huggingface_hub import AsyncInferenceClient
from huggingface_hub.errors import HfHubHTTPError, InferenceTimeoutError

from src.core.config import Settings


logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate_reply(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        messages = self._build_messages(
            user_message=user_message,
            context=context,
            system_prompt=self.settings.get_prompt("system"),
        )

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
        tool_router_prompt = self.settings.get_prompt("tool_router")
        messages = [
            {"role": "system", "content": f"{tool_router_prompt}\n\nContext:\n{context or 'No saved context yet.'}"},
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

    async def generate_profile_update(self, user_message: str, context: str = "") -> dict[str, Any]:
        token, model_id = self.settings.require_hugging_face()
        messages = self._build_profile_update_messages(
            user_message=user_message,
            context=context,
            profile_update_prompt=self.settings.get_prompt("profile_update"),
        )

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=300,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("Hugging Face profile update request timed out.")
            raise RuntimeError("The profile update model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("Hugging Face profile update returned an HTTP error: %s", detail)
            raise RuntimeError(f"The profile update model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("Hugging Face profile update request failed: %s", exc)
            raise RuntimeError(f"The profile update model request failed: {exc}") from exc

        try:
            payload = _loads_json_object(self._parse_response(response))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("The profile update model did not return usable JSON.") from exc

        updates = payload.get("updates")
        if not isinstance(updates, dict):
            raise RuntimeError("The profile update model did not return an updates object.")
        return updates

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
            system_prompt=self.settings.get_prompt("system"),
            tool_response_prompt=self.settings.get_prompt("tool_response"),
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
    def _build_messages(user_message: str, context: str, system_prompt: str) -> list[dict[str, str]]:
        system_content = f"{system_prompt}\n\nContext:\n{context or 'No saved context yet.'}"
        return [
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_message},
        ]

    @staticmethod
    def _build_profile_update_messages(
        user_message: str,
        context: str,
        profile_update_prompt: str,
    ) -> list[dict[str, str]]:
        system_content = f"{profile_update_prompt}\n\nContext:\n{context or 'No saved context yet.'}"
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
        system_prompt: str,
        tool_response_prompt: str,
    ) -> list[dict[str, str]]:
        tool_result_json = json.dumps(tool_result, ensure_ascii=False, default=str)
        system_content = (
            f"{system_prompt}\n\n"
            f"{tool_response_prompt}\n\n"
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


def _loads_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("Language model did not return a JSON object.")

    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Language model returned JSON that is not an object.")
    return payload
