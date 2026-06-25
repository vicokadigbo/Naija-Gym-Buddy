import asyncio
from uuid import uuid4

from src.core.config import Settings
from src.dataclasses.customer import CustomerContext
from src.services.agent_service import AgentService, _calorie_result_needs_web_fallback
from src.tools.web_search_tool import WebSearchTool


def test_profile_memory_snapshot_merges_existing_profile_with_updates() -> None:
    customer = CustomerContext(
        customer_id=uuid4(),
        fitness_goal="build muscle",
        experience_level="beginner",
        workout_days_per_week=3,
    )

    snapshot = AgentService._profile_memory_snapshot(customer, {"workout_days_per_week": 4})

    assert snapshot == {
        "fitness_goal": "build muscle",
        "experience_level": "beginner",
        "workout_days_per_week": 4,
    }


def test_low_confidence_empty_calorie_result_needs_web_fallback() -> None:
    assert _calorie_result_needs_web_fallback(
        {"confidence": "low", "total_calories_estimate": 0, "items": []}
    )
    assert not _calorie_result_needs_web_fallback(
        {"confidence": "medium", "total_calories_estimate": 300, "items": [{"name": "jollof rice"}]}
    )


class FakeRepository:
    def __init__(self) -> None:
        self.food_logs: list[dict] = []
        self.tool_calls: list[dict] = []
        self.memory: list[tuple] = []

    async def find_food_reference(self, normalized_food_name: str) -> dict | None:
        return None

    async def get_food_references(self) -> list[dict]:
        return []

    async def save_food_log(self, payload: dict) -> None:
        self.food_logs.append(payload)

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)

    async def save_memory(self, *args: object, **kwargs: object) -> None:
        self.memory.append((args, kwargs))


class FakeSearchProvider:
    async def search(self, query: str, max_results: int, preferred_sources: list[str] | None = None) -> list[dict]:
        return [
            {
                "title": "Golden Penny Jollof Noodles",
                "url": "https://example.com/golden-penny-jollof-noodles",
                "content": "Nutrition facts for Golden Penny Jollof noodles.",
                "score": 0.84,
            }
        ]


class FakeLLMService:
    async def generate_tool_response(self, **kwargs: object) -> str:
        assert kwargs["tool_name"] == "web_search_tool"
        return "I found a web result for Golden Penny Jollof noodles."


def test_agent_falls_back_to_web_search_for_empty_low_confidence_calorie_result() -> None:
    repository = FakeRepository()
    service = AgentService(repository, Settings())  # type: ignore[arg-type]
    service.web_search_tool = WebSearchTool(repository, FakeSearchProvider())  # type: ignore[arg-type]
    service.llm_service = FakeLLMService()  # type: ignore[assignment]
    customer = CustomerContext(customer_id=uuid4())

    response = asyncio.run(
        service._handle_calorie_estimation(
            customer=customer,
            raw_meal_text="1 pack of Golden Penny Jollof noodles",
            context="",
            user_message="How many calories are in one pack of Golden Penny Jollof noodles?",
        )
    )

    assert response.intent == "general_chat"
    assert response.tool_used == "web_search_tool"
    assert "web result" in response.reply
    assert repository.food_logs == []
    assert [call["tool_name"] for call in repository.tool_calls] == [
        "calorie_estimation_tool",
        "web_search_tool",
    ]
