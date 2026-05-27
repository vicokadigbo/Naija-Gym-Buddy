from uuid import UUID

from src.dataclasses.customer import CustomerContext
from src.db.repository import SupabaseRepository


class CustomerService:
    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def get_or_create_customer(self, customer_id: UUID | None) -> CustomerContext:
        if customer_id is None:
            new_customer_id = await self.repository.create_customer()
            return CustomerContext(customer_id=new_customer_id)

        context = await self.repository.get_customer_context(customer_id)
        if context is None:
            raise ValueError("Customer not found. Send customer_id as null to create a new customer.")
        return context

    async def update_profile_from_message(self, context: CustomerContext, message: str) -> dict[str, object]:
        updates: dict[str, object] = {}
        lowered = message.lower()

        goal_map = {
            "lose fat": "lose fat",
            "lose weight": "lose weight",
            "build muscle": "build muscle",
            "gain muscle": "build muscle",
            "maintain": "maintain fitness",
        }
        for phrase, goal in goal_map.items():
            if phrase in lowered:
                updates["fitness_goal"] = goal
                break

        for level in ("beginner", "intermediate", "advanced"):
            if level in lowered:
                updates["experience_level"] = level
                break

        for location in ("home", "gym"):
            if f"{location} workout" in lowered or f"train at {location}" in lowered or f"{location} workouts" in lowered:
                updates["preferred_workout_location"] = location
                break

        if "nigerian meal" in lowered or "nigerian food" in lowered:
            updates["diet_preference"] = "Nigerian meals"
        elif "low carb" in lowered:
            updates["diet_preference"] = "low carb"
        elif "high protein" in lowered:
            updates["diet_preference"] = "high protein"

        days = _extract_workout_days(lowered)
        if days is not None:
            updates["workout_days_per_week"] = days

        if updates:
            await self.repository.upsert_profile(context.customer_id, updates)
        return updates


def _extract_workout_days(message: str) -> int | None:
    words_to_numbers = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
    }
    for digit in range(0, 8):
        if f"{digit} days" in message or f"{digit} day" in message:
            return digit
    for word, value in words_to_numbers.items():
        if f"{word} days" in message or f"{word} day" in message:
            return value
    return None
