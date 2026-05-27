from dataclasses import dataclass
from uuid import UUID


@dataclass
class FoodItem:
    name: str
    quantity: str
    estimated_calories: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None


@dataclass
class CalorieEstimationInput:
    customer_id: UUID
    raw_meal_text: str
    items: list[FoodItem]


@dataclass
class CalorieEstimationResult:
    total_calories_estimate: float
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    confidence: str
    notes: str
    items: list[FoodItem]
