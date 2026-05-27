from dataclasses import dataclass
from uuid import UUID


@dataclass
class WorkoutExercise:
    name: str
    sets: int | None = None
    reps: str | None = None
    notes: str | None = None


@dataclass
class WorkoutRestInput:
    customer_id: UUID
    goal: str | None
    days_per_week: int | None
    experience_level: str | None
    energy_level: int | None = None
    soreness_level: int | None = None
    request_text: str | None = None


@dataclass
class WorkoutRestResult:
    recommendation_type: str
    summary: str
    exercises: list[WorkoutExercise] | None = None
