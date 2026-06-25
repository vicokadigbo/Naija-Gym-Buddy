import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from src.dataclasses.food import CalorieEstimationResult, FoodItem
from src.dataclasses.workout import WorkoutRestResult
from src.services.memory_service import MemoryService


class FakeRepository:
    def __init__(self) -> None:
        self.memory_rows: list[dict[str, object]] = []

    async def save_memory(
        self,
        customer_id: object,
        memory_type: str,
        summary: str,
        importance: int = 1,
        ttl_days: int | None = None,
    ) -> None:
        self.memory_rows.append(
            {
                "customer_id": customer_id,
                "memory_type": memory_type,
                "summary": summary,
                "importance": importance,
                "ttl_days": ttl_days,
                "mode": "insert",
            }
        )

    async def replace_memory(
        self,
        customer_id: object,
        memory_type: str,
        summary: str,
        importance: int = 1,
        ttl_days: int | None = None,
    ) -> None:
        self.memory_rows = [
            row
            for row in self.memory_rows
            if not (row["customer_id"] == customer_id and row["memory_type"] == memory_type)
        ]
        self.memory_rows.append(
            {
                "customer_id": customer_id,
                "memory_type": memory_type,
                "summary": summary,
                "importance": importance,
                "ttl_days": ttl_days,
                "mode": "replace",
            }
        )

    async def get_memory(self, customer_id: object) -> list[dict]:
        await asyncio.sleep(0.01)
        return [{"memory_type": "profile_note", "summary": "goal=build muscle"}]

    async def get_recent_chat_messages(self, customer_id: object) -> list[dict]:
        await asyncio.sleep(0.01)
        return [{"role": "user", "content": "hello"}]


def test_memory_service_saves_structured_tool_and_profile_summaries() -> None:
    repository = FakeRepository()
    service = MemoryService(repository)  # type: ignore[arg-type]
    customer_id = uuid4()

    asyncio.run(service.remember_profile_update(customer_id, {"fitness_goal": "build muscle", "workout_days_per_week": 4}))
    asyncio.run(
        service.remember_calorie_estimate(
            customer_id,
            "2 wraps eba and egusi with beef",
            CalorieEstimationResult(
                total_calories_estimate=940,
                protein_g=32,
                carbs_g=108,
                fat_g=40,
                confidence="medium",
                notes="Estimate",
                items=[FoodItem(name="eba", quantity="2 wraps")],
            ),
        )
    )
    asyncio.run(
        service.remember_workout_suggestion(
            customer_id,
            "Should I train today?",
            WorkoutRestResult(recommendation_type="rest", summary="Take active recovery today."),
        )
    )

    memory_types = [row["memory_type"] for row in repository.memory_rows]

    assert memory_types == ["profile_note", "recent_calorie_estimate", "workout_rest_suggestion"]
    assert "fitness_goal=build muscle" in str(repository.memory_rows[0]["summary"])
    assert repository.memory_rows[0]["mode"] == "replace"
    assert "calories=940" in str(repository.memory_rows[1]["summary"])
    assert repository.memory_rows[1]["mode"] == "insert"
    assert "recommendation=rest" in str(repository.memory_rows[2]["summary"])


def test_load_context_fetches_memory_and_chats() -> None:
    repository = FakeRepository()
    service = MemoryService(repository)  # type: ignore[arg-type]

    memory, chats = asyncio.run(service.load_context(uuid4()))

    assert memory == [{"memory_type": "profile_note", "summary": "goal=build muscle"}]
    assert chats == [{"role": "user", "content": "hello"}]


def test_format_context_labels_and_limits_memory() -> None:
    now = datetime.now(UTC)
    memory = [
        {
            "memory_type": "web_search_answer",
            "summary": "Answer=old product price; sources=https://example.com",
            "importance": 5,
            "created_at": (now - timedelta(days=2)).isoformat(),
        },
        {
            "memory_type": "recent_calorie_estimate",
            "summary": "Meal=2 wraps eba and egusi with beef; calories=940; confidence=medium",
            "importance": 4,
            "created_at": (now - timedelta(days=1)).isoformat(),
        },
        {
            "memory_type": "profile_note",
            "summary": "Updated profile: fitness_goal=build muscle",
            "importance": 1,
            "created_at": (now - timedelta(days=3)).isoformat(),
        },
        {
            "memory_type": "pending_clarification",
            "summary": "Intent=calorie_estimation; user said: Golden Penny noodles; assistant asked: portion?",
            "importance": 2,
            "created_at": now.isoformat(),
        },
    ]

    context = MemoryService.format_context(memory)
    lines = context.splitlines()

    assert lines[0].startswith("Pending clarification (today):")
    assert lines[1].startswith("Profile (3 days ago):")
    assert lines[2].startswith("Calorie estimate (yesterday):")
    assert "Web answer (2 days ago):" in context
    assert "recent_calorie_estimate" not in context


def test_profile_and_pending_memory_are_replaced_and_pending_is_short_lived() -> None:
    repository = FakeRepository()
    service = MemoryService(repository)  # type: ignore[arg-type]
    customer_id = uuid4()

    asyncio.run(service.remember_profile_update(customer_id, {"fitness_goal": "cut"}))
    asyncio.run(service.remember_profile_update(customer_id, {"fitness_goal": "build muscle"}))
    asyncio.run(service.remember_pending_clarification(customer_id, "calorie_estimation", "I ate egusi", "How much?"))
    asyncio.run(service.remember_pending_clarification(customer_id, "calorie_estimation", "I ate noodles", "How many packs?"))

    profile_rows = [row for row in repository.memory_rows if row["memory_type"] == "profile_note"]
    pending_rows = [row for row in repository.memory_rows if row["memory_type"] == "pending_clarification"]

    assert len(profile_rows) == 1
    assert "build muscle" in str(profile_rows[0]["summary"])
    assert len(pending_rows) == 1
    assert "noodles" in str(pending_rows[0]["summary"])
    assert pending_rows[0]["ttl_days"] == 1


def test_clarification_resolution_compacts_pending_follow_up() -> None:
    repository = FakeRepository()
    service = MemoryService(repository)  # type: ignore[arg-type]
    customer_id = uuid4()
    memory = [
        {
            "memory_type": "pending_clarification",
            "summary": "Intent=general_chat; user said: Golden Penny noodles; assistant asked: portion?",
            "created_at": datetime.now(UTC).isoformat(),
        }
    ]

    asyncio.run(service.remember_clarification_resolution(customer_id, "3 packs", memory))

    assert repository.memory_rows[0]["memory_type"] == "clarification_resolution"
    assert "User clarified: 3 packs" in str(repository.memory_rows[0]["summary"])
