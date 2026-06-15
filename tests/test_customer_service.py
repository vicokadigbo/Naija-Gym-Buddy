import asyncio
from uuid import uuid4

from src.dataclasses.customer import CustomerContext
from src.services.customer_service import CustomerService


class FakeRepository:
    def __init__(self) -> None:
        self.profile_updates: list[tuple[object, dict[str, object]]] = []

    async def upsert_profile(self, customer_id: object, updates: dict[str, object]) -> None:
        self.profile_updates.append((customer_id, updates))


def test_update_profile_saves_normalized_llm_updates() -> None:
    repository = FakeRepository()
    customer_id = uuid4()
    service = CustomerService(repository)  # type: ignore[arg-type]
    context = CustomerContext(customer_id=customer_id)

    profile_updates = {
        "fitness_goal": "build muscle",
        "workout_days_per_week": 4,
        "unknown_field": "ignored",
    }
    updates = asyncio.run(service.update_profile(context, profile_updates))

    assert updates == {"fitness_goal": "build muscle", "workout_days_per_week": 4}
    assert repository.profile_updates == [(customer_id, {"fitness_goal": "build muscle", "workout_days_per_week": 4})]


def test_update_profile_ignores_empty_and_invalid_values() -> None:
    repository = FakeRepository()
    customer_id = uuid4()
    service = CustomerService(repository)  # type: ignore[arg-type]
    context = CustomerContext(customer_id=customer_id)

    profile_updates = {
        "fitness_goal": "",
        "workout_days_per_week": 9,
        "diet_preference": None,
        "allergies_or_restrictions": [" peanuts ", "", 44],
    }
    updates = asyncio.run(service.update_profile(context, profile_updates))

    assert updates == {"allergies_or_restrictions": ["peanuts"]}
    assert repository.profile_updates == [(customer_id, {"allergies_or_restrictions": ["peanuts"]})]
