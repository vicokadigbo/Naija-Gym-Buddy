from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.logger import preview
from src.dataclasses.customer import CustomerContext
from src.dataclasses.workout import WorkoutExercise, WorkoutRestInput, WorkoutRestResult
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
        result = _build_recommendation(input_data)
        plan = {
            "recommendation_type": result.recommendation_type,
            "summary": result.summary,
            "exercises": [asdict(exercise) for exercise in result.exercises or []],
            "history_count": len(workout_history),
        }
        await self.repository.save_workout_plan(
            {
                "customer_id": str(customer_id),
                "goal": input_data.goal,
                "days_per_week": input_data.days_per_week or 3,
                "experience_level": input_data.experience_level,
                "plan": plan,
            }
        )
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
                "output_json": plan,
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


def _build_recommendation(input_data: WorkoutRestInput) -> WorkoutRestResult:
    soreness = input_data.soreness_level or 0
    energy = input_data.energy_level or 3
    if soreness >= 4 or energy <= 2 or "rest" in (input_data.request_text or "").lower():
        return WorkoutRestResult(
            recommendation_type="rest",
            summary="Your body is probably asking for recovery today. Take the rest day without guilt: do light walking, easy mobility, hydrate well, and come back when the soreness drops.",
            exercises=[
                WorkoutExercise(name="Easy walk", reps="20-30 minutes"),
                WorkoutExercise(name="Mobility flow", reps="10 minutes"),
            ],
        )

    location = "home" if "home" in (input_data.request_text or "").lower() else "gym"
    if location == "home":
        exercises = [
            WorkoutExercise(name="Bodyweight squats", sets=3, reps="10-15"),
            WorkoutExercise(name="Push-ups", sets=3, reps="6-12"),
            WorkoutExercise(name="Reverse lunges", sets=3, reps="8-12 each leg"),
            WorkoutExercise(name="Plank", sets=3, reps="30-45 seconds"),
        ]
    else:
        exercises = [
            WorkoutExercise(name="Goblet squat or leg press", sets=3, reps="8-12"),
            WorkoutExercise(name="Dumbbell bench press", sets=3, reps="8-12"),
            WorkoutExercise(name="Lat pulldown", sets=3, reps="10-12"),
            WorkoutExercise(name="Romanian deadlift", sets=3, reps="8-10"),
        ]
    return WorkoutRestResult(
        recommendation_type="workout",
        summary="You look good for a moderate full-body session today. Keep 1-2 reps in reserve, move cleanly, and stop if anything feels sharp or unusual.",
        exercises=exercises,
    )
