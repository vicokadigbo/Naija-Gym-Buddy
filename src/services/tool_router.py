import json
from typing import Any

from src.core.logger import get_logger
from src.dataclasses.agent import AgentDecision
from src.services.llm_service import LLMService


logger = get_logger(__name__)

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
VALID_TOOL_NAMES = set(TOOL_BY_INTENT.values()) | {"web_search_tool"}


class ToolRouter:
    def __init__(self, llm_service: LLMService) -> None:
        self.llm_service = llm_service

    async def adecide(self, message: str, context: str = "") -> AgentDecision:
        try:
            logger.info("router.start message_chars=%s context_chars=%s", len(message), len(context))
            raw_decision = await self.llm_service.generate_router_decision(message, context)
            payload = _loads_json_object(raw_decision)
            decision = self._decision_from_payload(payload, message)
            if decision.needs_more_info:
                repaired = await self._try_repair_decision(message, context, payload)
                if repaired is not None:
                    decision = repaired
            logger.info(
                "router.decision intent=%s needs_more_info=%s tool_name=%s tool_calls=%s missing_fields=%s",
                decision.intent,
                decision.needs_more_info,
                decision.tool_name,
                len(decision.tool_calls or []),
                decision.missing_fields or [],
            )
            return decision
        except (RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("LLM tool routing failed; falling back to general_chat: %s", exc)
            return _general_chat_fallback_decision()

    async def _try_repair_decision(
        self,
        message: str,
        context: str,
        first_payload: dict[str, Any],
    ) -> AgentDecision | None:
        repair = getattr(self.llm_service, "generate_router_repair_decision", None)
        if repair is None:
            return None

        try:
            raw_repair = await repair(message, context, first_payload)
            repaired_payload = _loads_json_object(raw_repair)
            repaired_decision = self._decision_from_payload(repaired_payload, message)
        except (RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("LLM tool routing repair failed: %s", exc)
            return None

        if repaired_payload != first_payload:
            logger.info(
                "router.repair.applied intent=%s needs_more_info=%s tool_name=%s",
                repaired_decision.intent,
                repaired_decision.needs_more_info,
                repaired_decision.tool_name,
            )
        return repaired_decision

    def _decision_from_payload(self, payload: dict[str, Any], message: str) -> AgentDecision:
        intent = payload.get("intent")
        if not isinstance(intent, str) or intent not in VALID_INTENTS:
            raise ValueError(f"Router model returned unsupported intent: {intent}")

        needs_more_info = bool(payload.get("needs_more_info"))
        missing_fields = _string_list(payload.get("missing_fields"))
        follow_up_question = payload.get("follow_up_question")
        if not isinstance(follow_up_question, str) or not follow_up_question.strip():
            follow_up_question = None

        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = None

        payload_tool_name = payload.get("tool_name")
        tool_name = TOOL_BY_INTENT.get(intent)
        if tool_name is None and payload_tool_name in VALID_TOOL_NAMES:
            tool_name = str(payload_tool_name)
        if needs_more_info:
            tool_name = None

        tool_calls = _tool_calls(payload.get("tool_calls"), message)
        if needs_more_info:
            tool_calls = []

        if tool_name is None:
            tool_input = None
        elif tool_input is None:
            tool_input = {"request_text": message}

        if not tool_calls and tool_name:
            tool_calls = [{"tool_name": tool_name, "tool_input": tool_input or {"request_text": message}}]

        return AgentDecision(
            intent=intent,
            needs_more_info=needs_more_info,
            follow_up_question=follow_up_question,
            tool_name=tool_name,
            tool_input=tool_input,
            missing_fields=missing_fields,
            tool_calls=tool_calls,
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


def _general_chat_fallback_decision() -> AgentDecision:
    return AgentDecision(
        intent="general_chat",
        needs_more_info=False,
        follow_up_question=None,
        tool_name=None,
        tool_input=None,
        missing_fields=[],
        tool_calls=[],
    )


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def _tool_calls(value: object, message: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []

    calls: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue

        tool_name = item.get("tool_name")
        if tool_name not in VALID_TOOL_NAMES:
            intent = item.get("intent")
            tool_name = TOOL_BY_INTENT.get(intent) if isinstance(intent, str) else None

        if tool_name not in VALID_TOOL_NAMES:
            continue

        tool_input = item.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {"request_text": message}

        calls.append({"tool_name": tool_name, "tool_input": tool_input})

    return calls
