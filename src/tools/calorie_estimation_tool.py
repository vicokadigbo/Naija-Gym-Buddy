from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.logger import preview
from src.dataclasses.food import CalorieEstimationInput, CalorieEstimationResult, FoodItem
from src.db.repository import SupabaseRepository


NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


class CalorieEstimationTool:
    name = "calorie_estimation_tool"

    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def run(self, customer_id: UUID, raw_meal_text: str, runtime_context: str = "") -> CalorieEstimationResult:
        references = await self.repository.get_food_references()
        items = parse_food_items(raw_meal_text, references)
        input_data = CalorieEstimationInput(customer_id=customer_id, raw_meal_text=raw_meal_text, items=items)
        result = self._estimate(input_data, references)
        output_json = _result_to_json(result)

        if result.items:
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

    def _estimate(self, input_data: CalorieEstimationInput, references: list[dict[str, Any]]) -> CalorieEstimationResult:
        total_calories = 0.0
        total_protein = 0.0
        total_carbs = 0.0
        total_fat = 0.0
        estimated_items: list[FoodItem] = []
        reference_by_name = _references_by_name(references)

        for item in input_data.items:
            food_name = item.name.lower().strip()
            reference = reference_by_name.get(food_name)
            if not reference:
                continue
            quantity = extract_quantity(item.quantity)
            estimated = FoodItem(
                name=food_name,
                quantity=item.quantity,
                estimated_calories=float(reference["calories_estimate"] or 0) * quantity,
                protein_g=float(reference["protein_g"] or 0) * quantity,
                carbs_g=float(reference["carbs_g"] or 0) * quantity,
                fat_g=float(reference["fat_g"] or 0) * quantity,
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

def parse_food_items(raw_meal_text: str, references: list[dict[str, Any]]) -> list[FoodItem]:
    lowered = raw_meal_text.lower()
    items: list[FoodItem] = []
    matched_names: set[str] = set()
    for reference in references:
        canonical = str(reference.get("normalized_food_name") or "").lower().strip()
        if not canonical:
            continue
        search_terms = [canonical, *_aliases(reference)]
        for term in sorted(set(search_terms), key=len, reverse=True):
            if term and re.search(rf"\b{re.escape(term)}\b", lowered) and canonical not in matched_names:
                items.append(FoodItem(name=canonical, quantity=_quantity_phrase_for(lowered, term)))
                matched_names.add(canonical)
                break
    return items


def _aliases(reference: dict[str, Any]) -> list[str]:
    aliases = reference.get("aliases")
    if not isinstance(aliases, list):
        return []
    return [str(alias).lower().strip() for alias in aliases if str(alias).strip()]


def _references_by_name(references: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(reference.get("normalized_food_name") or "").lower().strip(): reference
        for reference in references
        if str(reference.get("normalized_food_name") or "").strip()
    }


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
