import asyncio
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from src.db.repository import SupabaseRepository


MEMORY_LABELS = {
    "recent_calorie_estimate": "Calorie estimate",
    "profile_note": "Profile",
    "diet_suggestion": "Diet suggestion",
    "workout_rest_suggestion": "Workout/rest",
    "web_search_answer": "Web answer",
    "pending_clarification": "Pending clarification",
    "clarification_resolution": "Clarification",
}
MEMORY_TYPE_PRIORITY = {
    "pending_clarification": 0,
    "profile_note": 1,
    "recent_calorie_estimate": 2,
    "clarification_resolution": 3,
    "workout_rest_suggestion": 4,
    "diet_suggestion": 5,
    "web_search_answer": 6,
}
MAX_MEMORY_LINE_CHARS = 260
MAX_FORMATTED_MEMORY_ITEMS = 12
MAX_FOOD_LOG_ITEMS = 5
PENDING_CLARIFICATION_TTL_DAYS = 1


class MemoryService:
    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def load_context(self, customer_id: UUID) -> tuple[list[dict], list[dict]]:
        memory, chats = await asyncio.gather(
            self.repository.get_memory(customer_id),
            self.repository.get_recent_chat_messages(customer_id),
        )
        return memory, chats

    async def remember_pending_clarification(
        self,
        customer_id: UUID,
        intent: str,
        user_message: str,
        follow_up_question: str,
    ) -> None:
        summary = (
            f"Intent={intent}; user said: {_clean_summary(user_message, 110)}; "
            f"assistant asked: {_clean_summary(follow_up_question, 110)}"
        )
        await self._replace_memory(
            customer_id,
            "pending_clarification",
            summary,
            3,
            ttl_days=PENDING_CLARIFICATION_TTL_DAYS,
        )

    async def remember_profile_update(self, customer_id: UUID, updates: dict[str, object]) -> None:
        if not updates:
            return
        fields = ", ".join(f"{key}={_clean_summary(value, 80)}" for key, value in updates.items())
        await self._replace_memory(customer_id, "profile_note", f"Updated profile: {fields}", 5)

    async def remember_clarification_resolution(
        self,
        customer_id: UUID,
        user_message: str,
        memory: list[dict],
    ) -> None:
        pending = _latest_memory_of_type(memory, "pending_clarification")
        if not pending:
            return

        pending_summary = _clean_summary(pending.get("summary"), 150)
        summary = f"User clarified: {_clean_summary(user_message, 100)}; resolved: {pending_summary}"
        await self._replace_memory(customer_id, "clarification_resolution", summary, 3)

    async def remember_calorie_estimate(
        self,
        customer_id: UUID,
        raw_meal_text: str,
        result: object,
    ) -> None:
        payload = _object_payload(result)
        calories = payload.get("total_calories_estimate")
        protein = payload.get("protein_g")
        carbs = payload.get("carbs_g")
        fat = payload.get("fat_g")
        confidence = payload.get("confidence")
        macro_parts = _compact_parts(
            [
                ("calories", calories),
                ("protein_g", protein),
                ("carbs_g", carbs),
                ("fat_g", fat),
                ("confidence", confidence),
            ]
        )
        summary = f"Meal={_clean_summary(raw_meal_text, 120)}; {macro_parts}"
        await self.repository.save_memory(customer_id, "recent_calorie_estimate", summary, 4)

    async def remember_diet_suggestion(
        self,
        customer_id: UUID,
        request_text: str,
        result: dict[str, Any],
    ) -> None:
        suggestion = result.get("suggestion") if isinstance(result, dict) else {}
        if not isinstance(suggestion, dict):
            return
        goal = suggestion.get("goal")
        meals = suggestion.get("suggested_meals") if isinstance(suggestion.get("suggested_meals"), list) else []
        summary = (
            f"Request={_clean_summary(request_text, 100)}; "
            f"goal={_clean_summary(goal, 60)}; suggestions={_clean_summary('; '.join(map(str, meals[:3])), 140)}"
        )
        await self.repository.save_memory(customer_id, "diet_suggestion", summary, 2)

    async def remember_workout_suggestion(
        self,
        customer_id: UUID,
        request_text: str,
        result: object,
        final_answer: str | None = None,
    ) -> None:
        payload = _object_payload(result)
        answer_summary = final_answer or payload.get("summary")
        summary = (
            f"Request={_clean_summary(request_text, 100)}; "
            f"recommendation={_clean_summary(payload.get('recommendation_type'), 40)}; "
            f"summary={_clean_summary(answer_summary, 140)}"
        )
        await self.repository.save_memory(customer_id, "workout_rest_suggestion", summary, 2)

    async def remember_web_search_answer(
        self,
        customer_id: UUID,
        final_answer: str,
        source_urls: list[str],
    ) -> None:
        if not source_urls:
            return
        sources = ", ".join(source_urls[:5])
        summary = f"Answer={_clean_summary(final_answer, 160)}; sources={_clean_summary(sources, 160)}"
        await self.repository.save_memory(customer_id, "web_search_answer", summary, 2)

    @staticmethod
    def format_context(memory: list[dict], food_logs: list[dict] | None = None) -> str:
        lines: list[str] = []
        for item in _prioritized_memory(memory)[:MAX_FORMATTED_MEMORY_ITEMS]:
            summary = item.get("summary")
            if not summary:
                continue
            memory_type = str(item.get("memory_type") or "memory")
            label = MEMORY_LABELS.get(memory_type, memory_type.replace("_", " ").title())
            recency = _recency_label(item.get("created_at"))
            prefix = f"{label} ({recency})" if recency else label
            lines.append(f"{prefix}: {_clean_summary(summary, MAX_MEMORY_LINE_CHARS)}")

        if food_logs:
            for log in food_logs[:MAX_FOOD_LOG_ITEMS]:
                raw_meal = log.get("raw_meal_text")
                calories = log.get("total_calories_estimate")
                if raw_meal:
                    lines.append(
                        f"Food log: meal={_clean_summary(raw_meal, 120)}; "
                        f"calories={_clean_summary(calories or 'unknown', 40)}"
                    )
        return "\n".join(lines)

    async def _replace_memory(
        self,
        customer_id: UUID,
        memory_type: str,
        summary: str,
        importance: int,
        ttl_days: int | None = None,
    ) -> None:
        replace_memory = getattr(self.repository, "replace_memory", None)
        if replace_memory is None:
            await self.repository.save_memory(customer_id, memory_type, summary, importance)
            return
        await replace_memory(customer_id, memory_type, summary, importance, ttl_days=ttl_days)


def _object_payload(value: object) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if is_dataclass(value):
        return asdict(value)
    return {}


def _compact_parts(parts: list[tuple[str, object]]) -> str:
    return "; ".join(f"{key}={_clean_summary(value, 60)}" for key, value in parts if value is not None)


def _clean_summary(value: object, max_chars: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def _prioritized_memory(memory: list[dict]) -> list[dict]:
    return sorted(
        memory,
        key=lambda item: (
            MEMORY_TYPE_PRIORITY.get(str(item.get("memory_type") or ""), 99),
            -_importance(item),
            -_created_at_timestamp(item.get("created_at")),
        ),
    )


def _latest_memory_of_type(memory: list[dict], memory_type: str) -> dict | None:
    matches = [item for item in memory if item.get("memory_type") == memory_type and item.get("summary")]
    if not matches:
        return None
    return max(matches, key=lambda item: _created_at_timestamp(item.get("created_at")))


def _importance(item: dict) -> int:
    value = item.get("importance")
    return value if isinstance(value, int) else 0


def _recency_label(value: object) -> str | None:
    created_at = _parse_datetime(value)
    if created_at is None:
        return None
    now = datetime.now(UTC)
    days = max((now.date() - created_at.date()).days, 0)
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days <= 6:
        return f"{days} days ago"
    return created_at.date().isoformat()


def _created_at_timestamp(value: object) -> float:
    parsed = _parse_datetime(value)
    return parsed.timestamp() if parsed else 0


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
