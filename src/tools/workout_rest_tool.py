from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.logger import preview
from src.dataclasses.customer import CustomerContext
from src.dataclasses.workout import WorkoutRestInput, WorkoutRestResult
from src.db.repository import SupabaseRepository


class WorkoutRestTool:
    name = "workout_rest_tool"

    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def run(
        self,
        customer_id: UUID,
        context: CustomerContext,
        request_text: str,
        workout_history: list[dict[str, Any]],
        runtime_context: str = "",
    ) -> WorkoutRestResult:
        input_data = WorkoutRestInput(
            customer_id=customer_id,
            goal=context.fitness_goal,
            days_per_week=context.workout_days_per_week,
            experience_level=context.experience_level,
            energy_level=_extract_level(request_text, "energy"),
            soreness_level=_extract_level(request_text, "sore"),
            request_text=request_text,
        )
        result = WorkoutRestResult(
            recommendation_type="llm_generated",
            summary="Generate the workout or recovery recommendation dynamically from the request, profile, and recent workout context.",
            exercises=[],
            request_text=request_text,
            goal=input_data.goal,
            days_per_week=input_data.days_per_week,
            experience_level=input_data.experience_level,
            energy_level=input_data.energy_level,
            soreness_level=input_data.soreness_level,
            recent_workout_count=len(workout_history),
        )
        output = asdict(result)
        await self.repository.save_tool_call(
            {
                "customer_id": str(customer_id),
                "tool_name": self.name,
                "input_json": {
                    "request_text": request_text,
                    "goal": input_data.goal,
                    "days_per_week": input_data.days_per_week,
                    "energy_level": input_data.energy_level,
                    "soreness_level": input_data.soreness_level,
                    "runtime_context": preview(runtime_context, 500),
                },
                "output_json": output,
                "status": "success",
            }
        )
        return result


def _extract_level(message: str, keyword: str) -> int | None:
    lowered = message.lower()
    if keyword not in lowered:
        return None
    match = re.search(r"\b([1-5])\b", lowered)
    return int(match.group(1)) if match else None
