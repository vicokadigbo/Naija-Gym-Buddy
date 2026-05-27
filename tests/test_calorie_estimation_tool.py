from src.tools.calorie_estimation_tool import extract_quantity, parse_food_items


def test_parse_complete_nigerian_meal_items() -> None:
    items = parse_food_items("I ate 2 wraps of eba, 1 medium bowl of egusi, and 2 pieces of beef.")
    names = {item.name for item in items}

    assert "eba" in names
    assert "egusi soup" in names
    assert "beef" in names


def test_extract_quantity_from_digits_and_words() -> None:
    assert extract_quantity("2 wraps") == 2
    assert extract_quantity("one medium bowl") == 1
    assert extract_quantity("large serving") == 1.5
