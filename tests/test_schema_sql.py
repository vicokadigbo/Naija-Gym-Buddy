import re
from pathlib import Path


SCHEMA_PATH = Path("src/db/schemas.sql")


def test_food_reference_seed_is_valid_for_single_upsert_statement() -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    seed = sql.split("insert into public.food_reference_cache", 1)[1]
    values_section = seed.split("on conflict", 1)[0]
    names = re.findall(r"^\('([^']+)'", values_section, flags=re.MULTILINE)
    confidence_values = re.findall(
        r"^\('[^']+', array\[.*?\], 'Nigeria', '[^']+', [^,]+, [^,]+, [^,]+, [^,]+, 'manual_estimate', '([^']+)'",
        values_section,
        flags=re.MULTILINE,
    )

    assert "\n#" not in seed
    assert len(names) == len(set(names))
    assert len(names) >= 50
    assert set(confidence_values) <= {"low", "medium", "high"}
    assert "on conflict (normalized_food_name, country_context) do update set" in seed
