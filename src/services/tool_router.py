import json
import logging
from typing import Any

from src.dataclasses.agent import AgentDecision
from src.services.llm_service import LLMService


logger = logging.getLogger(__name__)

VALID_INTENTS = {
    "calorie_estimation",
    "diet_suggestion",
    "workout_rest_suggestion",
    "profile_update",
    "general_chat",
}
TOOL_BY_INTENT = {
    "calorie_estimation": "calorie_estimation_tool",
    "diet_suggestion": "diet_suggestion_tool",
    "workout_rest_suggestion": "workout_rest_tool",
}


class ToolRouter:
    def __init__(self, llm_service: LLMService) -> None:
        self.llm_service = llm_service

    async def adecide(self, message: str, context: str = "") -> AgentDecision:
        try:
            raw_decision = await self.llm_service.generate_router_decision(message, context)
            payload = _loads_json_object(raw_decision)
            return self._decision_from_payload(payload, message)
        except (RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("LLM tool routing failed: %s", exc)
            raise RuntimeError("The routing model could not produce a usable decision.") from exc

    def _decision_from_payload(self, payload: dict[str, Any], message: str) -> AgentDecision:
        intent = payload.get("intent")
        if not isinstance(intent, str) or intent not in VALID_INTENTS:
            intent = "general_chat"

        needs_more_info = bool(payload.get("needs_more_info"))
        missing_fields = _string_list(payload.get("missing_fields"))
        follow_up_question = payload.get("follow_up_question")
        if not isinstance(follow_up_question, str) or not follow_up_question.strip():
            follow_up_question = None

        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = None

        tool_name = TOOL_BY_INTENT.get(intent)
        if needs_more_info:
            tool_name = None

        if tool_name is None:
            tool_input = None
        elif tool_input is None:
            tool_input = {"request_text": message}

        return AgentDecision(
            intent=intent,
            needs_more_info=needs_more_info,
            follow_up_question=follow_up_question,
            tool_name=tool_name,
            tool_input=tool_input,
            missing_fields=missing_fields,
        )


def _loads_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("Router model did not return a JSON object.")

    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Router model returned JSON that is not an object.")
    return payload


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]
