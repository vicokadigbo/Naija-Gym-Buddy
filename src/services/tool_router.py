import json
import logging
import re
from typing import Any

from src.dataclasses.agent import AgentDecision
from src.services.llm_service import LLMService


logger = logging.getLogger(__name__)

CALORIE_WORDS = (
    "ate",
    "eaten",
    "had",
    "meal",
    "calorie",
    "calories",
    "macros",
    "protein",
    "carbs",
    "fat",
    "eba",
    "egusi",
    "rice",
    "beans",
    "yam",
    "plantain",
    "akara",
    "suya",
    "moi moi",
)
DIET_WORDS = ("diet", "eat", "dinner", "breakfast", "lunch", "meal plan", "suggest food", "what should i eat")
WORKOUT_WORDS = ("workout", "train", "training", "exercise", "rest", "sore", "soreness", "gym", "leg day", "push day")
PROFILE_WORDS = ("my goal", "i can train", "i prefer", "beginner", "intermediate", "advanced", "days a week")
RECALL_WORDS = (
    "did i say",
    "did i tell",
    "what did i say",
    "what did i tell",
    "how many",
    "how much",
    "remember",
    "earlier",
    "before",
    "today",
)
FORM_CHECK_WORDS = (
    "avoid",
    "avoid this",
    "feel",
    "feeling",
    "felt",
    "form",
    "lower back",
    "pain",
    "pinch",
    "strain",
    "technique",
    "troubleshoot",
    "posture",
    "right",
    "correct",
    "doing this",
    "is that",
    "am i",
    "chest out",
    "sit upright",
    "chin level",
    "attachment",
)
EXERCISE_TROUBLESHOOTING_WORDS = (
    "avoid",
    "fix",
    "wrong",
    "feel",
    "feeling",
    "felt",
    "hurts",
    "pain",
    "pinch",
    "strain",
    "lower back",
)
PORTION_WORDS = (
    "wrap",
    "wraps",
    "cup",
    "cups",
    "plate",
    "plates",
    "bowl",
    "bowls",
    "piece",
    "pieces",
    "serving",
    "servings",
    "medium",
    "small",
    "large",
    "spoon",
    "spoons",
    "one",
    "two",
    "three",
    "four",
    "five",
)
SOUP_WORDS = ("egusi", "ogbono", "okra", "oha", "banga", "stew", "soup")
PROTEIN_WORDS = ("beef", "meat", "fish", "chicken", "turkey", "egg", "ponmo", "goat")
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
    def __init__(self, llm_service: LLMService | None = None) -> None:
        self.llm_service = llm_service

    async def adecide(self, message: str, context: str = "") -> AgentDecision:
        if self.llm_service is None:
            return self.decide(message)

        try:
            raw_decision = await self.llm_service.generate_router_decision(message, context)
            payload = _loads_json_object(raw_decision)
            return self._decision_from_payload(payload, message)
        except (RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Falling back to rule-based tool routing: %s", exc)
            return self.decide(message)

    def decide(self, message: str) -> AgentDecision:
        lowered = message.lower()
        intent = self._classify(lowered)

        if intent == "calorie_estimation":
            missing_fields = self._missing_calorie_fields(lowered)
            if missing_fields:
                return AgentDecision(
                    intent="calorie_estimation",
                    needs_more_info=True,
                    follow_up_question=self._calorie_follow_up(lowered),
                    tool_name=None,
                    tool_input=None,
                    missing_fields=missing_fields,
                )
            return AgentDecision(
                intent="calorie_estimation",
                needs_more_info=False,
                follow_up_question=None,
                tool_name="calorie_estimation_tool",
                tool_input={"raw_meal_text": message},
                missing_fields=[],
            )

        tool_name = {
            "diet_suggestion": "diet_suggestion_tool",
            "workout_rest_suggestion": "workout_rest_tool",
        }.get(intent)
        return AgentDecision(
            intent=intent,
            needs_more_info=False,
            follow_up_question=None,
            tool_name=tool_name,
            tool_input={"request_text": message} if tool_name else None,
            missing_fields=[],
        )

    def _decision_from_payload(self, payload: dict[str, Any], message: str) -> AgentDecision:
        intent = payload.get("intent")
        if not isinstance(intent, str) or intent not in VALID_INTENTS:
            intent = "general_chat"
        guarded_to_general_chat = False
        if intent == "calorie_estimation" and _is_recall_question(message):
            intent = "general_chat"
            guarded_to_general_chat = True
        if intent == "workout_rest_suggestion" and _is_exercise_troubleshooting_question(message):
            intent = "general_chat"
            guarded_to_general_chat = True

        needs_more_info = bool(payload.get("needs_more_info"))
        missing_fields = _string_list(payload.get("missing_fields"))
        follow_up_question = payload.get("follow_up_question")
        if not isinstance(follow_up_question, str) or not follow_up_question.strip():
            follow_up_question = None
        if guarded_to_general_chat:
            needs_more_info = False
            missing_fields = []
            follow_up_question = None

        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = None

        if intent == "calorie_estimation":
            calorie_text = _tool_input_text(tool_input, ("raw_meal_text", "request_text"), message)
            lowered_message = calorie_text.lower()
            missing_fields = self._missing_calorie_fields(lowered_message) or missing_fields
            if missing_fields:
                return AgentDecision(
                    intent="calorie_estimation",
                    needs_more_info=True,
                    follow_up_question=follow_up_question or self._calorie_follow_up(lowered_message),
                    tool_name=None,
                    tool_input=None,
                    missing_fields=missing_fields,
                )

        tool_name = TOOL_BY_INTENT.get(intent)
        if needs_more_info:
            tool_name = None

        if tool_input is None:
            tool_input = {"request_text": message} if tool_name else None

        return AgentDecision(
            intent=intent,
            needs_more_info=needs_more_info,
            follow_up_question=follow_up_question,
            tool_name=tool_name,
            tool_input=tool_input,
            missing_fields=missing_fields,
        )

    @staticmethod
    def _classify(message: str) -> str:
        if any(word in message for word in PROFILE_WORDS):
            return "profile_update"
        if _is_recall_question(message):
            return "general_chat"
        if _is_exercise_troubleshooting_question(message):
            return "general_chat"
        if any(word in message for word in CALORIE_WORDS):
            if "what should i eat" not in message:
                return "calorie_estimation"
        if any(word in message for word in WORKOUT_WORDS):
            return "workout_rest_suggestion"
        if any(word in message for word in DIET_WORDS):
            return "diet_suggestion"
        return "general_chat"

    @staticmethod
    def _missing_calorie_fields(message: str) -> list[str]:
        missing: list[str] = []
        has_food = any(word in message for word in CALORIE_WORDS)
        has_portion = any(word in message for word in PORTION_WORDS) or bool(re.search(r"\b\d+(\.\d+)?\b", message))
        mentions_soup = any(word in message for word in SOUP_WORDS)
        mentions_protein = any(word in message for word in PROTEIN_WORDS)

        if not has_food:
            missing.append("food_name")
        if not has_portion:
            if "eba" in message:
                missing.append("eba_quantity")
            if "egusi" in message:
                missing.append("egusi_quantity")
            if not missing:
                missing.append("portion_size")
        if mentions_soup and not mentions_protein:
            missing.append("protein_details")
        return missing

    @staticmethod
    def _calorie_follow_up(message: str) -> str:
        if "eba" in message and "egusi" in message:
            return (
                "Nice, I can estimate that. How many wraps of eba did you eat, how much egusi did you take, "
                "and did you add meat, fish, or another protein?"
            )
        if any(word in message for word in SOUP_WORDS):
            return "Got it. What portion size did you eat, and did you add meat, fish, egg, or another protein?"
        return "Got it. What quantity or portion size did you eat? Cups, wraps, plates, bowls, or pieces all work."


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


def _tool_input_text(tool_input: dict[str, Any] | None, keys: tuple[str, ...], default: str) -> str:
    if not isinstance(tool_input, dict):
        return default
    for key in keys:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return default


def _is_recall_question(message: str) -> bool:
    lowered = message.lower()
    has_recall_language = any(word in lowered for word in RECALL_WORDS)
    has_question_shape = "?" in lowered or any(phrase in lowered for phrase in ("did i", "what did", "how many", "how much"))
    asks_about_past_statement = any(
        phrase in lowered
        for phrase in (
            "did i say",
            "did i tell",
            "i say i had",
            "i said i had",
            "i had today",
            "i had earlier",
            "i told you",
            "earlier",
            "before",
        )
    )
    return has_recall_language and has_question_shape and asks_about_past_statement


def _is_exercise_troubleshooting_question(message: str) -> bool:
    lowered = message.lower()
    has_form_language = any(word in lowered for word in FORM_CHECK_WORDS)
    has_troubleshooting_language = any(word in lowered for word in EXERCISE_TROUBLESHOOTING_WORDS)
    has_question_shape = "?" in lowered or any(
        phrase in lowered for phrase in ("is that", "is this", "am i", "should i", "how do i", "how can i")
    )
    has_workout_context = any(
        word in lowered
        for word in (
            "pull",
            "row",
            "lat",
            "pulldown",
            "bench",
            "squat",
            "deadlift",
            "press",
            "curl",
            "rdl",
            "rdls",
            "romanian deadlift",
            "hinge",
            "hamstring",
            "glute",
            "attachment",
            "chest",
            "chin",
            "shoulder",
            "elbow",
            "back",
            "lower back",
        )
    )
    return has_workout_context and (has_question_shape or has_form_language or has_troubleshooting_language)
