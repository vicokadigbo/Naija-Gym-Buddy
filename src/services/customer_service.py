from typing import Any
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

    async def update_profile(self, context: CustomerContext, profile_updates: dict[str, Any]) -> dict[str, object]:
        updates = _sanitize_profile_updates(profile_updates)
        if updates:
            await self.repository.upsert_profile(context.customer_id, updates)
        return updates


def _sanitize_profile_updates(profile_updates: dict[str, Any]) -> dict[str, object]:
    updates: dict[str, object] = {}
    string_fields = {
        "fitness_goal",
        "experience_level",
        "preferred_workout_location",
        "diet_preference",
        "notes",
    }

    for field in string_fields:
        value = profile_updates.get(field)
        if isinstance(value, str) and value.strip():
            updates[field] = value.strip()

    days = profile_updates.get("workout_days_per_week")
    if isinstance(days, int) and 0 <= days <= 7:
        updates["workout_days_per_week"] = days

    restrictions = profile_updates.get("allergies_or_restrictions")
    if isinstance(restrictions, list):
        clean_restrictions = [item.strip() for item in restrictions if isinstance(item, str) and item.strip()]
        if clean_restrictions:
            updates["allergies_or_restrictions"] = clean_restrictions

    return updates
