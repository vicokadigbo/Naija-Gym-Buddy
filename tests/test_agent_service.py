from uuid import uuid4

from src.dataclasses.customer import CustomerContext
from src.services.agent_service import AgentService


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
