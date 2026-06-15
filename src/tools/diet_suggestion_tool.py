from __future__ import annotations

from typing import Any
from uuid import UUID

from src.core.logger import preview
from src.dataclasses.customer import CustomerContext
from src.db.repository import SupabaseRepository


class DietSuggestionTool:
    name = "diet_suggestion_tool"

    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def run(
        self,
        customer_id: UUID,
        context: CustomerContext,
        request_text: str,
        memory: list[dict[str, Any]],
        food_logs: list[dict[str, Any]],
        runtime_context: str = "",
    ) -> dict[str, Any]:
        heavy_recent_meal = any(float(log.get("total_calories_estimate") or 0) >= 700 for log in food_logs)
        goal = context.fitness_goal or "general fitness"
        suggestion = {
            "goal": goal,
            "suggested_meals": self._meal_options(goal, heavy_recent_meal),
            "notes": [
                "Keep portions moderate and include protein plus vegetables.",
                "Avoid extreme dieting; adjust portions gradually.",
            ],
        }
        reasoning = "Used profile goal and last 7 days of food logs." if food_logs else "Used profile goal; no recent food logs found."

        await self.repository.save_diet_suggestion(
            {
                "customer_id": str(customer_id),
                "request_text": request_text,
                "suggestion": suggestion,
                "reasoning_summary": reasoning,
            }
        )
        await self.repository.save_tool_call(
            {
                "customer_id": str(customer_id),
                "tool_name": self.name,
                "input_json": {
                    "request_text": request_text,
                    "memory_count": len(memory),
                    "food_log_count": len(food_logs),
                    "runtime_context": preview(runtime_context, 500),
                },
                "output_json": suggestion,
                "status": "success",
            }
        )
        return {"suggestion": suggestion, "reasoning_summary": reasoning}

    @staticmethod
    def _meal_options(goal: str, heavy_recent_meal: bool) -> list[str]:
        if heavy_recent_meal:
            return [
                "Grilled fish or chicken with a large vegetable salad.",
                "Moi moi with cucumber and a small portion of fruit.",
                "Pepper soup with lean protein and vegetables.",
            ]
        if "muscle" in goal:
            return [
                "Jollof rice in a controlled portion with grilled chicken and vegetables.",
                "Beans with boiled plantain and egg.",
                "Yam with egg sauce, keeping oil moderate.",
            ]
        return [
            "Beans with vegetables and a small boiled plantain.",
            "Moi moi with salad or steamed vegetables.",
            "Ofada rice in a small portion with lean protein and less oil.",
        ]
