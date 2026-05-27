from uuid import UUID

from pydantic import BaseModel


class CustomerResponse(BaseModel):
    customer_id: UUID
    display_name: str | None = None
    fitness_goal: str | None = None
    experience_level: str | None = None
    workout_days_per_week: int | None = None
    preferred_workout_location: str | None = None
    diet_preference: str | None = None
