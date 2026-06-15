from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.logger import preview
from src.dataclasses.food import CalorieEstimationInput, CalorieEstimationResult, FoodItem
from src.db.repository import SupabaseRepository


FOOD_REFERENCES: dict[str, dict[str, Any]] = {
    "eba": {"calories": 200, "protein_g": 1, "carbs_g": 48, "fat_g": 0, "unit": "wrap"},
    "egusi soup": {"calories": 350, "protein_g": 15, "carbs_g": 12, "fat_g": 25, "unit": "serving"},
    "jollof rice": {"calories": 300, "protein_g": 6, "carbs_g": 50, "fat_g": 8, "unit": "cup"},
    "fried rice": {"calories": 330, "protein_g": 7, "carbs_g": 48, "fat_g": 11, "unit": "cup"},
    "moi moi": {"calories": 250, "protein_g": 14, "carbs_g": 25, "fat_g": 10, "unit": "wrap"},
    "akara": {"calories": 90, "protein_g": 4, "carbs_g": 8, "fat_g": 5, "unit": "ball"},
    "suya": {"calories": 300, "protein_g": 28, "carbs_g": 5, "fat_g": 18, "unit": "serving"},
    "boiled plantain": {"calories": 220, "protein_g": 2, "carbs_g": 57, "fat_g": 0, "unit": "plantain"},
    "beans": {"calories": 300, "protein_g": 15, "carbs_g": 45, "fat_g": 6, "unit": "plate"},
    "yam": {"calories": 230, "protein_g": 3, "carbs_g": 54, "fat_g": 0, "unit": "serving"},
    "beef": {"calories": 90, "protein_g": 10, "carbs_g": 0, "fat_g": 5, "unit": "piece"},
    "chicken": {"calories": 180, "protein_g": 22, "carbs_g": 0, "fat_g": 10, "unit": "piece"},
    "fish": {"calories": 120, "protein_g": 20, "carbs_g": 0, "fat_g": 4, "unit": "piece"},
    "egg": {"calories": 75, "protein_g": 6, "carbs_g": 1, "fat_g": 5, "unit": "egg"},
}
ALIASES = {"egusi": "egusi soup", "rice": "jollof rice", "plantain": "boiled plantain", "moin moin": "moi moi"}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


class CalorieEstimationTool:
    name = "calorie_estimation_tool"

    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def run(self, customer_id: UUID, raw_meal_text: str, runtime_context: str = "") -> CalorieEstimationResult:
        items = parse_food_items(raw_meal_text)
        input_data = CalorieEstimationInput(customer_id=customer_id, raw_meal_text=raw_meal_text, items=items)
        result = await self._estimate(input_data)
        output_json = _result_to_json(result)

        await self.repository.save_food_log(
            {
                "customer_id": str(customer_id),
                "raw_meal_text": raw_meal_text,
                "parsed_items": [asdict(item) for item in result.items],
                "total_calories_estimate": result.total_calories_estimate,
                "protein_g": result.protein_g,
                "carbs_g": result.carbs_g,
                "fat_g": result.fat_g,
                "confidence": result.confidence,
                "estimate_notes": result.notes,
            }
        )
        await self.repository.save_memory(
            customer_id,
            "recent_calorie_estimate",
            f"{raw_meal_text}: about {round(result.total_calories_estimate)} calories.",
            3,
        )
        await self.repository.save_tool_call(
            {
                "customer_id": str(customer_id),
                "tool_name": self.name,
                "input_json": {
                    "raw_meal_text": raw_meal_text,
                    "items": [asdict(item) for item in items],
                    "runtime_context": preview(runtime_context, 500),
                },
                "output_json": output_json,
                "status": "success",
            }
        )
        return result

    async def _estimate(self, input_data: CalorieEstimationInput) -> CalorieEstimationResult:
        total_calories = 0.0
        total_protein = 0.0
        total_carbs = 0.0
        total_fat = 0.0
        estimated_items: list[FoodItem] = []

        for item in input_data.items:
            food_name = normalize_food_name(item.name)
            reference = await self._get_reference(food_name)
            quantity = extract_quantity(item.quantity)
            estimated = FoodItem(
                name=food_name,
                quantity=item.quantity,
                estimated_calories=float(reference["calories"]) * quantity,
                protein_g=float(reference["protein_g"]) * quantity,
                carbs_g=float(reference["carbs_g"]) * quantity,
                fat_g=float(reference["fat_g"]) * quantity,
            )
            estimated_items.append(estimated)
            total_calories += estimated.estimated_calories or 0
            total_protein += estimated.protein_g or 0
            total_carbs += estimated.carbs_g or 0
            total_fat += estimated.fat_g or 0

        confidence = "medium" if estimated_items else "low"
        notes = "Nigerian meal calories are approximate because portion size, oil, meat size, and cooking method can vary."
        return CalorieEstimationResult(
            total_calories_estimate=round(total_calories, 1),
            protein_g=round(total_protein, 1),
            carbs_g=round(total_carbs, 1),
            fat_g=round(total_fat, 1),
            confidence=confidence,
            notes=notes,
            items=estimated_items,
        )

    async def _get_reference(self, food_name: str) -> dict[str, Any]:
        db_reference = await self.repository.find_food_reference(food_name)
        if db_reference:
            return {
                "calories": db_reference["calories_estimate"],
                "protein_g": db_reference["protein_g"],
                "carbs_g": db_reference["carbs_g"],
                "fat_g": db_reference["fat_g"],
            }
        return FOOD_REFERENCES.get(food_name, {"calories": 200, "protein_g": 5, "carbs_g": 25, "fat_g": 7})


def parse_food_items(raw_meal_text: str) -> list[FoodItem]:
    lowered = raw_meal_text.lower()
    items: list[FoodItem] = []
    for name in FOOD_REFERENCES:
        if name in lowered:
            items.append(FoodItem(name=name, quantity=_quantity_phrase_for(lowered, name)))
    for alias, canonical in ALIASES.items():
        if alias in lowered and canonical not in [item.name for item in items]:
            items.append(FoodItem(name=canonical, quantity=_quantity_phrase_for(lowered, alias)))
    return items


def normalize_food_name(name: str) -> str:
    return ALIASES.get(name.lower().strip(), name.lower().strip())


def extract_quantity(quantity: str) -> float:
    lowered = quantity.lower()
    number_match = re.search(r"\b(\d+(?:\.\d+)?)\b", lowered)
    if number_match:
        return float(number_match.group(1))
    for word, value in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", lowered):
            return float(value)
    if "large" in lowered:
        return 1.5
    if "small" in lowered:
        return 0.75
    return 1.0


def _quantity_phrase_for(message: str, food_name: str) -> str:
    pattern = rf"((?:\d+(?:\.\d+)?|one|two|three|four|five)?\s*(?:small|medium|large)?\s*(?:wraps?|cups?|plates?|bowls?|pieces?|servings?|balls?|plantains?|eggs?)?)\s*(?:of\s+)?{re.escape(food_name)}"
    match = re.search(pattern, message)
    if match and match.group(1).strip():
        return match.group(1).strip()
    reverse_pattern = rf"{re.escape(food_name)}\s*(?:with|and)?\s*((?:\d+(?:\.\d+)?|one|two|three|four|five)?\s*(?:small|medium|large)?\s*(?:wraps?|cups?|plates?|bowls?|pieces?|servings?|balls?|plantains?|eggs?)?)"
    reverse_match = re.search(reverse_pattern, message)
    if reverse_match and reverse_match.group(1).strip():
        return reverse_match.group(1).strip()
    return "1 serving"


def _result_to_json(result: CalorieEstimationResult) -> dict[str, Any]:
    return {
        "total_calories_estimate": result.total_calories_estimate,
        "protein_g": result.protein_g,
        "carbs_g": result.carbs_g,
        "fat_g": result.fat_g,
        "confidence": result.confidence,
        "notes": result.notes,
        "items": [asdict(item) for item in result.items],
    }
