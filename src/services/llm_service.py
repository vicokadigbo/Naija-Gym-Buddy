from __future__ import annotations

import json
from typing import Any

from huggingface_hub import AsyncInferenceClient
from huggingface_hub.errors import HfHubHTTPError, InferenceTimeoutError

from src.core.config import Settings
from src.core.logger import get_logger


logger = get_logger(__name__)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: AsyncInferenceClient | None = None
        self._client_token: str | None = None

    async def generate_reply(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        logger.info("llm.general_chat.start model=%s message_chars=%s context_chars=%s", model_id, len(user_message), len(context))
        messages = self._build_messages(
            user_message=user_message,
            context=context,
            system_prompt=self.settings.get_prompt("system"),
            task_prompt=self.settings.get_prompt("general_chat"),
        )

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=350,
                temperature=0.55,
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

        reply = self._parse_response(response)
        logger.info("llm.general_chat.done reply_chars=%s", len(reply))
        return reply

    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        token, model_id = self.settings.require_hugging_face()
        logger.info("llm.router.start model=%s message_chars=%s context_chars=%s", model_id, len(user_message), len(context))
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
                max_tokens=300,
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

        reply = self._parse_response(response)
        logger.info("llm.router.done response_chars=%s", len(reply))
        return reply

    async def generate_router_repair_decision(
        self,
        user_message: str,
        context: str,
        first_decision: dict[str, Any],
    ) -> str:
        token, model_id = self.settings.require_hugging_face()
        logger.info("llm.router_repair.start model=%s message_chars=%s context_chars=%s", model_id, len(user_message), len(context))
        repair_prompt = self.settings.get_prompt("route_repair")
        messages = [
            {"role": "system", "content": f"{repair_prompt}\n\nContext:\n{context or 'No saved context yet.'}"},
            {
                "role": "user",
                "content": (
                    f"Current user message:\n{user_message}\n\n"
                    f"First router decision:\n{json.dumps(first_decision, ensure_ascii=False, default=str)}"
                ),
            },
        ]

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=300,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("Hugging Face router repair request timed out.")
            raise RuntimeError("The routing repair model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("Hugging Face router repair returned an HTTP error: %s", detail)
            raise RuntimeError(f"The routing repair model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("Hugging Face router repair request failed: %s", exc)
            raise RuntimeError(f"The routing repair model request failed: {exc}") from exc

        reply = self._parse_response(response)
        logger.info("llm.router_repair.done response_chars=%s", len(reply))
        return reply

    async def generate_profile_update(self, user_message: str, context: str = "") -> dict[str, Any]:
        token, model_id = self.settings.require_hugging_face()
        logger.info("llm.profile_update.start model=%s message_chars=%s context_chars=%s", model_id, len(user_message), len(context))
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
                max_tokens=240,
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
        logger.info("llm.profile_update.done update_keys=%s", [key for key, value in updates.items() if value])
        return updates

    async def generate_tool_response(
        self,
        user_message: str,
        context: str,
        tool_name: str,
        tool_result: dict[str, Any],
    ) -> str:
        token, model_id = self.settings.require_hugging_face()
        logger.info(
            "llm.tool_response.start model=%s tool_name=%s result_keys=%s",
            model_id,
            tool_name,
            list(tool_result.keys()),
        )
        messages = self._build_tool_messages(
            user_message=user_message,
            context=context,
            tool_name=tool_name,
            tool_result=tool_result,
            system_prompt=self.settings.get_prompt("system"),
            tool_response_prompt=self.settings.get_prompt(_tool_response_prompt_name(tool_name)),
        )

        try:
            response = await self._chat_completion(
                token,
                model_id,
                messages,
                max_tokens=500,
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

        reply = self._parse_response(response)
        logger.info("llm.tool_response.done tool_name=%s reply_chars=%s", tool_name, len(reply))
        return reply

    async def _chat_completion(
        self,
        token: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
        temperature: float = 0.7,
    ) -> object:
        client = self._get_client(token)
        return await client.chat_completion(
            model=model_id,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )

    def _get_client(self, token: str) -> AsyncInferenceClient:
        if self._client is None or self._client_token != token:
            self._client = AsyncInferenceClient(provider="auto", api_key=token, timeout=30)
            self._client_token = token
        return self._client

    @staticmethod
    def _build_messages(
        user_message: str,
        context: str,
        system_prompt: str,
        task_prompt: str,
    ) -> list[dict[str, str]]:
        system_content = f"{system_prompt}\n\n{task_prompt}\n\nContext:\n{context or 'No saved context yet.'}"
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


def _tool_response_prompt_name(tool_name: str) -> str:
    prompt_by_tool = {
        "profile_update": "profile_update_response",
        "calorie_estimation_tool": "calorie_estimation_response",
        "diet_suggestion_tool": "diet_suggestion_response",
        "workout_rest_tool": "workout_rest_response",
        "multi_tool": "multi_tool_response",
        "web_search_tool": "web_search_response",
    }
    prompt_name = prompt_by_tool.get(tool_name)
    if prompt_name is None:
        raise RuntimeError(f"No response prompt configured for tool: {tool_name}")
    return prompt_name
