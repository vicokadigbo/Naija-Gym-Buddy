from src.core.config import Settings


def test_settings_loads_prompt_by_name() -> None:
    settings = Settings()

    system_prompt = settings.get_prompt("system")
    router_prompt = settings.get_prompt("tool_router")
    profile_update_prompt = settings.get_prompt("profile_update")
    tool_response_prompt = settings.get_prompt("tool_response")

    assert "Naija Gym Buddy" in system_prompt
    assert "routing brain" in router_prompt
    assert "normalized profile updates" in profile_update_prompt
    assert "final answer after an internal tool" in tool_response_prompt


def test_system_prompt_prioritizes_brief_contextual_recall_answers() -> None:
    settings = Settings()

    system_prompt = settings.get_prompt("system")

    assert "Long answers are not always better" in system_prompt
    assert "fitness, nutrition, body-wellness" in system_prompt
    assert "first look for the answer in recent conversation and saved memory" in system_prompt
    assert "give the answer directly and briefly" in system_prompt


def test_router_prompt_reasons_about_goal_statements_without_exact_keywords() -> None:
    settings = Settings()

    router_prompt = settings.get_prompt("tool_router")

    assert "body wellness" in router_prompt
    assert "do not depend on exact keywords" in router_prompt
    assert "body-composition goal decisions or goal statements" in router_prompt
    assert "time-boxed goal" in router_prompt
    assert '"Give me a workout for my bulk" -> workout_rest_suggestion' in router_prompt


def test_profile_update_prompt_returns_normalized_updates_schema() -> None:
    settings = Settings()

    profile_update_prompt = settings.get_prompt("profile_update")

    assert "Reason about the user's message as fitness, nutrition, body-wellness" in profile_update_prompt
    assert "fitness_goal" in profile_update_prompt
    assert "workout_days_per_week" in profile_update_prompt
    assert '"updates"' in profile_update_prompt
