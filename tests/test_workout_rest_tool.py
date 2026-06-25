import asyncio
from uuid import uuid4

from src.dataclasses.customer import CustomerContext
from src.tools.workout_rest_tool import WorkoutRestTool


class FakeRepository:
    def __init__(self) -> None:
        self.tool_calls: list[dict] = []
        self.workout_plans: list[dict] = []

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)

    async def save_workout_plan(self, payload: dict) -> None:
        self.workout_plans.append(payload)


def test_workout_rest_tool_returns_context_not_hardcoded_plan() -> None:
    repository = FakeRepository()
    tool = WorkoutRestTool(repository)  # type: ignore[arg-type]
    customer_id = uuid4()
    context = CustomerContext(
        customer_id=customer_id,
        fitness_goal="build muscle",
        experience_level="beginner",
        workout_days_per_week=3,
    )

    result = asyncio.run(
        tool.run(
            customer_id=customer_id,
            context=context,
            request_text="Give me a beginner chest workout at home. Energy 4.",
            workout_history=[{"workout_type": "upper"}],
            runtime_context="Recent conversation: user wants home workouts.",
        )
    )

    assert result.recommendation_type == "llm_generated"
    assert result.exercises == []
    assert result.request_text == "Give me a beginner chest workout at home. Energy 4."
    assert result.goal == "build muscle"
    assert result.energy_level == 4
    assert result.recent_workout_count == 1
    assert repository.workout_plans == []
    assert repository.tool_calls[0]["output_json"]["recommendation_type"] == "llm_generated"
