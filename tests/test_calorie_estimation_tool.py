import asyncio

from src.tools.calorie_estimation_tool import extract_quantity, parse_food_items
from src.tools.calorie_estimation_tool import CalorieEstimationTool


DB_FOOD_REFERENCE_ROWS = [
    {
        "normalized_food_name": "eba",
        "aliases": ["garri swallow"],
        "calories_estimate": 200,
        "protein_g": 1,
        "carbs_g": 48,
        "fat_g": 0,
    },
    {
        "normalized_food_name": "egusi soup",
        "aliases": ["egusi"],
        "calories_estimate": 350,
        "protein_g": 15,
        "carbs_g": 12,
        "fat_g": 25,
    },
    {
        "normalized_food_name": "beef",
        "aliases": ["meat"],
        "calories_estimate": 90,
        "protein_g": 10,
        "carbs_g": 0,
        "fat_g": 5,
    },
]


class FakeRepository:
    def __init__(self) -> None:
        self.tool_calls: list[dict] = []
        self.food_logs: list[dict] = []

    async def get_food_references(self) -> list[dict]:
        return DB_FOOD_REFERENCE_ROWS

    async def save_food_log(self, payload: dict) -> None:
        self.food_logs.append(payload)

    async def save_memory(self, *args: object, **kwargs: object) -> None:
        pass

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)


def test_parse_complete_nigerian_meal_items() -> None:
    items = parse_food_items(
        "I ate 2 wraps of eba, 1 medium bowl of egusi, and 2 pieces of beef.",
        DB_FOOD_REFERENCE_ROWS,
    )
    names = {item.name for item in items}

    assert "eba" in names
    assert "egusi soup" in names
    assert "beef" in names


def test_extract_quantity_from_digits_and_words() -> None:
    assert extract_quantity("2 wraps") == 2
    assert extract_quantity("one medium bowl") == 1
    assert extract_quantity("large serving") == 1.5


def test_calorie_tool_persists_runtime_context_snapshot() -> None:
    repository = FakeRepository()
    tool = CalorieEstimationTool(repository)  # type: ignore[arg-type]

    asyncio.run(
        tool.run(
            customer_id="00000000-0000-0000-0000-000000000001",  # type: ignore[arg-type]
            raw_meal_text="2 wraps of eba and egusi soup with beef",
            runtime_context="Saved profile: user is bulking. Recent conversation: user trains at gym.",
        )
    )

    assert repository.tool_calls
    assert "user is bulking" in repository.tool_calls[0]["input_json"]["runtime_context"]
    assert repository.food_logs
    assert repository.food_logs[0]["total_calories_estimate"] == 840


def test_calorie_tool_does_not_persist_empty_low_confidence_food_log() -> None:
    repository = FakeRepository()
    tool = CalorieEstimationTool(repository)  # type: ignore[arg-type]

    result = asyncio.run(
        tool.run(
            customer_id="00000000-0000-0000-0000-000000000001",  # type: ignore[arg-type]
            raw_meal_text="1 pack of Golden Penny Jollof noodles",
            runtime_context="",
        )
    )

    assert result.confidence == "low"
    assert result.total_calories_estimate == 0
    assert result.items == []
    assert repository.food_logs == []
    assert repository.tool_calls
