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
        goal = _effective_goal(context.fitness_goal, request_text)
        suggestion = {
            "goal": goal,
            "suggested_meals": self._meal_options(goal, heavy_recent_meal),
            "weekly_plan": self._weekly_plan(goal, heavy_recent_meal) if _requests_weekly_plan(request_text) else [],
            "notes": [
                "Keep portions moderate and include protein plus vegetables.",
                "For muscle gain with fat loss, prioritize protein at each meal and keep carbs around training.",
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

    @classmethod
    def _meal_options(cls, goal: str, heavy_recent_meal: bool) -> list[str]:
        if heavy_recent_meal:
            return [
                "Grilled fish or chicken with a large vegetable salad.",
                "Moi moi with cucumber and a small portion of fruit.",
                "Pepper soup with lean protein and vegetables.",
                "Egg sauce with vegetables and a small portion of boiled yam.",
                "Turkey or chicken stir-fry with cabbage, carrots, and a small rice portion.",
            ]
        if _is_muscle_or_recomp_goal(goal):
            return [
                "Oats with milk or yoghurt, banana, and boiled eggs.",
                "Beans with boiled plantain and grilled fish.",
                "Rice and stew with chicken breast or turkey plus vegetables.",
                "Yam with egg sauce, keeping oil moderate.",
                "Moi moi with pap or oats plus fruit.",
                "Eba with okra soup and fish, keeping swallow moderate.",
                "Sweet potatoes with sardines or eggs and vegetables.",
                "Ofada rice with lean protein, vegetables, and less oil.",
            ]
        return [
            "Beans with vegetables and a small boiled plantain.",
            "Moi moi with salad or steamed vegetables.",
            "Ofada rice in a small portion with lean protein and less oil.",
            "Egg sauce with vegetables and a small portion of yam.",
            "Grilled fish with vegetables and a small rice portion.",
            "Chicken pepper soup with vegetables.",
        ]

    @classmethod
    def _weekly_plan(cls, goal: str, heavy_recent_meal: bool) -> list[dict[str, str]]:
        if heavy_recent_meal:
            return [
                {
                    "day": "Monday",
                    "breakfast": "Oats with yoghurt and boiled eggs.",
                    "lunch": "Grilled chicken salad with a small rice portion.",
                    "dinner": "Fish pepper soup with vegetables.",
                },
                {
                    "day": "Tuesday",
                    "breakfast": "Moi moi with cucumber and fruit.",
                    "lunch": "Beans with vegetables and a small boiled plantain.",
                    "dinner": "Turkey stir-fry with cabbage and carrots.",
                },
                {
                    "day": "Wednesday",
                    "breakfast": "Egg sauce with vegetables and a small yam portion.",
                    "lunch": "Ofada rice with grilled fish and less oil.",
                    "dinner": "Chicken pepper soup with vegetables.",
                },
                {
                    "day": "Thursday",
                    "breakfast": "Greek-style yoghurt or unsweetened yoghurt with oats and banana.",
                    "lunch": "Eba with okra soup and fish, keeping swallow moderate.",
                    "dinner": "Grilled chicken with steamed vegetables.",
                },
                {
                    "day": "Friday",
                    "breakfast": "Akara in a small portion with pap or oats.",
                    "lunch": "Jollof rice in a controlled portion with chicken and salad.",
                    "dinner": "Moi moi with vegetables.",
                },
                {
                    "day": "Saturday",
                    "breakfast": "Sweet potatoes with eggs and vegetables.",
                    "lunch": "Beans porridge with fish and vegetables.",
                    "dinner": "Grilled fish salad with avocado in a small portion.",
                },
                {
                    "day": "Sunday",
                    "breakfast": "Boiled plantain with egg sauce.",
                    "lunch": "Rice and stew with turkey plus vegetables.",
                    "dinner": "Light pepper soup with lean protein.",
                },
            ]

        return [
            {
                "day": "Monday",
                "breakfast": "Oats with milk or yoghurt, banana, and two boiled eggs.",
                "lunch": "Rice and stew with grilled chicken plus vegetables.",
                "dinner": "Beans with a small boiled plantain and fish.",
            },
            {
                "day": "Tuesday",
                "breakfast": "Moi moi with pap or oats and fruit.",
                "lunch": "Yam with egg sauce and vegetables.",
                "dinner": "Chicken pepper soup with a small sweet potato portion.",
            },
            {
                "day": "Wednesday",
                "breakfast": "Boiled plantain with egg sauce.",
                "lunch": "Ofada rice with turkey, vegetables, and less oil.",
                "dinner": "Eba with okra soup and fish, keeping swallow moderate.",
            },
            {
                "day": "Thursday",
                "breakfast": "Greek-style yoghurt or unsweetened yoghurt with oats and groundnuts in a small portion.",
                "lunch": "Beans porridge with grilled fish and vegetables.",
                "dinner": "Grilled chicken salad with avocado in a small portion.",
            },
            {
                "day": "Friday",
                "breakfast": "Akara in a controlled portion with pap and fruit.",
                "lunch": "Jollof rice with chicken and coleslaw or steamed vegetables.",
                "dinner": "Moi moi with cucumber and boiled egg.",
            },
            {
                "day": "Saturday",
                "breakfast": "Sweet potatoes with sardines or eggs and vegetables.",
                "lunch": "Eba with egusi soup, fish, and controlled oil.",
                "dinner": "Turkey stir-fry with cabbage, carrots, and a small rice portion.",
            },
            {
                "day": "Sunday",
                "breakfast": "Beans with vegetables and a small plantain portion.",
                "lunch": "Rice and stew with lean beef or chicken plus vegetables.",
                "dinner": "Fish pepper soup with vegetables.",
            },
        ]


def _effective_goal(profile_goal: str | None, request_text: str) -> str:
    lowered = request_text.lower()
    wants_muscle = any(term in lowered for term in ("muscle", "bulk", "grow", "strength"))
    wants_fat_loss = any(term in lowered for term in ("cut", "fat loss", "lose fat", "body fat"))
    if wants_muscle and wants_fat_loss:
        return "body recomposition"
    if wants_muscle:
        return "build muscle"
    if wants_fat_loss:
        return "lose fat"
    return profile_goal or "general fitness"


def _requests_weekly_plan(request_text: str) -> bool:
    lowered = request_text.lower()
    return any(term in lowered for term in ("week", "weekly", "7-day", "7 day", "seven day", "full plan"))


def _is_muscle_or_recomp_goal(goal: str) -> bool:
    lowered = goal.lower()
    return any(term in lowered for term in ("muscle", "bulk", "strength", "recomposition"))
