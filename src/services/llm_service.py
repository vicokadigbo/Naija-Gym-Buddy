from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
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
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.general_chat.start provider=%s model=%s message_chars=%s context_chars=%s",
            provider,
            model_id,
            len(user_message),
            len(context),
        )
        messages = self._build_messages(
            user_message=user_message,
            context=context,
            system_prompt=self.settings.get_prompt("system"),
            task_prompt=self.settings.get_prompt("general_chat"),
        )

        try:
            response = await self._chat_completion(
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=350,
                temperature=0.65,
            )
        except InferenceTimeoutError as exc:
            logger.warning("%s request timed out.", provider_label)
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model service returned an error: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s request timed out.", provider_label)
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model service returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("%s request failed: %s", provider_label, exc)
            raise RuntimeError(f"The language model request failed: {exc}") from exc

        reply = self._parse_response(response)
        logger.info("llm.general_chat.done reply_chars=%s", len(reply))
        return reply

    async def generate_reply_stream(self, user_message: str, context: str = "") -> AsyncIterator[str]:
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.general_chat_stream.start provider=%s model=%s message_chars=%s context_chars=%s",
            provider,
            model_id,
            len(user_message),
            len(context),
        )
        messages = self._build_messages(
            user_message=user_message,
            context=context,
            system_prompt=self.settings.get_prompt("system"),
            task_prompt=self.settings.get_prompt("general_chat"),
        )

        try:
            async for chunk in self._chat_completion_stream(
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=350,
                temperature=0.65,
            ):
                yield chunk
        except InferenceTimeoutError as exc:
            logger.warning("%s stream request timed out.", provider_label)
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s stream returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model service returned an error: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s stream request timed out.", provider_label)
            raise RuntimeError("The language model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s stream returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model service returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("%s stream request failed: %s", provider_label, exc)
            raise RuntimeError(f"The language model request failed: {exc}") from exc

    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.router.start provider=%s model=%s message_chars=%s context_chars=%s",
            provider,
            model_id,
            len(user_message),
            len(context),
        )
        tool_router_prompt = self.settings.get_prompt("tool_router")
        messages = [
            {"role": "system", "content": f"{tool_router_prompt}\n\nContext:\n{context or 'No saved context yet.'}"},
            {"role": "user", "content": user_message},
        ]

        try:
            response = await self._chat_completion(
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=300,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("%s router request timed out.", provider_label)
            raise RuntimeError("The routing model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s router returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The routing model returned an error: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s router request timed out.", provider_label)
            raise RuntimeError("The routing model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s router returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The routing model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("%s router request failed: %s", provider_label, exc)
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
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.router_repair.start provider=%s model=%s message_chars=%s context_chars=%s",
            provider,
            model_id,
            len(user_message),
            len(context),
        )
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
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=300,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("%s router repair request timed out.", provider_label)
            raise RuntimeError("The routing repair model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s router repair returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The routing repair model returned an error: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s router repair request timed out.", provider_label)
            raise RuntimeError("The routing repair model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s router repair returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The routing repair model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("%s router repair request failed: %s", provider_label, exc)
            raise RuntimeError(f"The routing repair model request failed: {exc}") from exc

        reply = self._parse_response(response)
        logger.info("llm.router_repair.done response_chars=%s", len(reply))
        return reply

    async def generate_profile_update(self, user_message: str, context: str = "") -> dict[str, Any]:
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.profile_update.start provider=%s model=%s message_chars=%s context_chars=%s",
            provider,
            model_id,
            len(user_message),
            len(context),
        )
        messages = self._build_profile_update_messages(
            user_message=user_message,
            context=context,
            profile_update_prompt=self.settings.get_prompt("profile_update"),
        )

        try:
            response = await self._chat_completion(
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=240,
                temperature=0.0,
            )
        except InferenceTimeoutError as exc:
            logger.warning("%s profile update request timed out.", provider_label)
            raise RuntimeError("The profile update model timed out. Please try again.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s profile update returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The profile update model returned an error: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s profile update request timed out.", provider_label)
            raise RuntimeError("The profile update model timed out. Please try again.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s profile update returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The profile update model returned an error: {detail}") from exc
        except Exception as exc:
            logger.warning("%s profile update request failed: %s", provider_label, exc)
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
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.tool_response.start provider=%s model=%s tool_name=%s result_keys=%s",
            provider,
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
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=500,
                temperature=0.65,
            )
        except InferenceTimeoutError as exc:
            logger.warning("%s tool response request timed out.", provider_label)
            raise RuntimeError("The language model timed out while writing the tool response.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s tool response returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model returned an error while writing the tool response: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s tool response request timed out.", provider_label)
            raise RuntimeError("The language model timed out while writing the tool response.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s tool response returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model returned an error while writing the tool response: {detail}") from exc
        except Exception as exc:
            logger.warning("%s tool response request failed: %s", provider_label, exc)
            raise RuntimeError(f"The language model request failed while writing the tool response: {exc}") from exc

        reply = self._parse_response(response)
        logger.info("llm.tool_response.done tool_name=%s reply_chars=%s", tool_name, len(reply))
        return reply

    async def generate_tool_response_stream(
        self,
        user_message: str,
        context: str,
        tool_name: str,
        tool_result: dict[str, Any],
    ) -> AsyncIterator[str]:
        provider, api_key, model_id = self.settings.require_llm()
        provider_label = _provider_label(provider)
        logger.info(
            "llm.tool_response_stream.start provider=%s model=%s tool_name=%s result_keys=%s",
            provider,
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
            async for chunk in self._chat_completion_stream(
                provider,
                api_key,
                model_id,
                messages,
                max_tokens=500,
                temperature=0.65,
            ):
                yield chunk
        except InferenceTimeoutError as exc:
            logger.warning("%s tool response stream request timed out.", provider_label)
            raise RuntimeError("The language model timed out while writing the tool response.") from exc
        except HfHubHTTPError as exc:
            detail = str(exc)[:300]
            logger.warning("%s tool response stream returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model returned an error while writing the tool response: {detail}") from exc
        except httpx.TimeoutException as exc:
            logger.warning("%s tool response stream request timed out.", provider_label)
            raise RuntimeError("The language model timed out while writing the tool response.") from exc
        except httpx.HTTPStatusError as exc:
            detail = _http_error_detail(exc)
            logger.warning("%s tool response stream returned an HTTP error: %s", provider_label, detail)
            raise RuntimeError(f"The language model returned an error while writing the tool response: {detail}") from exc
        except Exception as exc:
            logger.warning("%s tool response stream request failed: %s", provider_label, exc)
            raise RuntimeError(f"The language model request failed while writing the tool response: {exc}") from exc

    async def _chat_completion(
        self,
        provider: str,
        api_key: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
        temperature: float = 0.7,
    ) -> object:
        if provider == "huggingface":
            client = self._get_client(api_key)
            return await client.chat_completion(
                model=model_id,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        if provider == "google_ai_studio":
            return await self._google_ai_studio_completion(
                api_key,
                model_id,
                messages,
                max_tokens,
                temperature,
            )
        raise RuntimeError(f"Unsupported LLM provider: {provider}")

    async def _chat_completion_stream(
        self,
        provider: str,
        api_key: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int = 500,
        temperature: float = 0.7,
    ) -> AsyncIterator[str]:
        if provider == "google_ai_studio":
            async for chunk in self._google_ai_studio_completion_stream(
                api_key,
                model_id,
                messages,
                max_tokens,
                temperature,
            ):
                yield chunk
            return
        if provider == "huggingface":
            async for chunk in self._huggingface_completion_stream(
                api_key,
                model_id,
                messages,
                max_tokens,
                temperature,
            ):
                yield chunk
            return

        response = await self._chat_completion(
            provider,
            api_key,
            model_id,
            messages,
            max_tokens,
            temperature,
        )
        yield self._parse_response(response)

    def _get_client(self, token: str) -> AsyncInferenceClient:
        if self._client is None or self._client_token != token:
            self._client = AsyncInferenceClient(provider="auto", api_key=token, timeout=30)
            self._client_token = token
        return self._client

    async def _huggingface_completion_stream(
        self,
        api_key: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        client = self._get_client(api_key)
        stream = await client.chat_completion(
            model=model_id,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=True,
        )
        async for chunk in stream:
            text = _parse_huggingface_stream_chunk(chunk)
            if text:
                yield text

    async def _google_ai_studio_completion(
        self,
        api_key: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> str:
        request_body = self._build_google_ai_studio_payload(
            messages,
            model_id,
            max_tokens,
            temperature,
        )
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=request_body,
            )
            response.raise_for_status()
        return _parse_google_ai_studio_response(response.json())

    async def _google_ai_studio_completion_stream(
        self,
        api_key: str,
        model_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        request_body = self._build_google_ai_studio_payload(
            messages,
            model_id,
            max_tokens,
            temperature,
        )
        request_body["stream"] = True
        async with httpx.AsyncClient(timeout=30) as client:
            async with client.stream(
                "POST",
                "https://generativelanguage.googleapis.com/v1beta/interactions?alt=sse",
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=request_body,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    chunk = _parse_google_ai_studio_stream_line(line)
                    if chunk:
                        yield chunk

    @staticmethod
    def _build_google_ai_studio_payload(
        messages: list[dict[str, str]],
        model_id: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        system_parts: list[str] = []
        input_parts: list[str] = []

        for message in messages:
            role = message.get("role", "")
            content = message.get("content", "")
            if not content:
                continue
            if role == "system":
                system_parts.append(content)
            elif role == "user":
                input_parts.append(content)
            else:
                input_parts.append(f"{role}:\n{content}")

        payload: dict[str, Any] = {
            "model": model_id,
            "input": "\n\n".join(input_parts),
            "generation_config": {
                "temperature": temperature,
                "max_output_tokens": max_tokens,
            },
        }
        if system_parts:
            payload["system_instruction"] = "\n\n".join(system_parts)
        return payload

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
        if isinstance(payload, str) and payload.strip():
            return payload.strip()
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


def _parse_huggingface_stream_chunk(payload: object) -> str | None:
    choices = getattr(payload, "choices", None)
    if not choices:
        return None

    delta = getattr(choices[0], "delta", None)
    content = getattr(delta, "content", None)
    return content if isinstance(content, str) else None


def _parse_google_ai_studio_response(payload: dict[str, Any]) -> str:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    steps = payload.get("steps")
    if isinstance(steps, list):
        for step in reversed(steps):
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            text = _join_google_text_parts(step.get("content"))
            if text:
                return text

    candidates = payload.get("candidates")
    if isinstance(candidates, list) and candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        text = _join_google_text_parts(parts)
        if text:
            return text

    status = payload.get("status")
    keys = ", ".join(sorted(str(key) for key in payload.keys()))
    detail = f"status={status}, keys={keys}" if keys else f"status={status}"
    raise RuntimeError(f"Google AI Studio returned no text output ({detail}).")


def _parse_google_ai_studio_stream_line(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith(":") or not stripped.startswith("data:"):
        return None

    data = stripped.removeprefix("data:").strip()
    if data == "[DONE]":
        return None

    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return None

    if payload.get("event_type") == "step.delta":
        delta = payload.get("delta")
        if isinstance(delta, dict) and delta.get("type") == "text":
            text = delta.get("text")
            return text if isinstance(text, str) else None

    text = payload.get("text")
    if isinstance(text, str):
        return text

    return None


def _join_google_text_parts(parts: object) -> str:
    if isinstance(parts, str):
        return parts.strip()
    if not isinstance(parts, list):
        return ""

    text_parts: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        text = part.get("text")
        if isinstance(text, str) and text.strip():
            text_parts.append(text.strip())
    return "\n".join(text_parts).strip()


def _provider_label(provider: str) -> str:
    if provider == "google_ai_studio":
        return "Google AI Studio"
    if provider == "huggingface":
        return "Hugging Face"
    return provider


def _http_error_detail(exc: httpx.HTTPStatusError) -> str:
    try:
        payload = exc.response.json()
    except ValueError:
        return exc.response.text[:300]

    message = payload.get("error", {}).get("message")
    if isinstance(message, str) and message:
        return message[:300]
    return str(payload)[:300]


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
