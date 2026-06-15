import asyncio
from uuid import uuid4

from src.dataclasses.customer import CustomerContext
from src.tools.diet_suggestion_tool import DietSuggestionTool


class FakeRepository:
    def __init__(self) -> None:
        self.diet_suggestions: list[dict] = []
        self.tool_calls: list[dict] = []

    async def save_diet_suggestion(self, payload: dict) -> None:
        self.diet_suggestions.append(payload)

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)


def test_weekly_recomposition_plan_has_seven_varied_days() -> None:
    repository = FakeRepository()
    tool = DietSuggestionTool(repository)  # type: ignore[arg-type]

    result = asyncio.run(
        tool.run(
            customer_id=uuid4(),
            context=CustomerContext(customer_id=uuid4(), fitness_goal="general fitness"),
            request_text=(
                "I am 63.8 kg, I do not want intermittent fasting, "
                "but want to grow muscle and cut body fat. Make it a full week plan."
            ),
            memory=[],
            food_logs=[],
        )
    )

    suggestion = result["suggestion"]
    weekly_plan = suggestion["weekly_plan"]
    meals = [
        meal
        for day in weekly_plan
        for meal in (day["breakfast"], day["lunch"], day["dinner"])
    ]

    assert suggestion["goal"] == "body recomposition"
    assert len(weekly_plan) == 7
    assert len({day["day"] for day in weekly_plan}) == 7
    assert len(set(meals)) >= 18
    assert repository.diet_suggestions
    assert repository.tool_calls


def test_simple_diet_request_returns_varied_meal_options_without_weekly_plan() -> None:
    repository = FakeRepository()
    tool = DietSuggestionTool(repository)  # type: ignore[arg-type]

    result = asyncio.run(
        tool.run(
            customer_id=uuid4(),
            context=CustomerContext(customer_id=uuid4(), fitness_goal="build muscle"),
            request_text="What should I eat after training?",
            memory=[],
            food_logs=[],
        )
    )

    suggestion = result["suggestion"]

    assert suggestion["weekly_plan"] == []
    assert len(suggestion["suggested_meals"]) >= 6
