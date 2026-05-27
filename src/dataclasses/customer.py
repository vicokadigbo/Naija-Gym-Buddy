from dataclasses import dataclass
from uuid import UUID


@dataclass
class CustomerContext:
    customer_id: UUID
    display_name: str | None = None
    email: str | None = None
    fitness_goal: str | None = None
    experience_level: str | None = None
    workout_days_per_week: int | None = None
    preferred_workout_location: str | None = None
    diet_preference: str | None = None
    allergies_or_restrictions: list[str] | None = None
    notes: str | None = None
