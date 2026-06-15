from src.core.config import Settings


def test_settings_loads_prompt_by_name() -> None:
    settings = Settings()

    system_prompt = settings.get_prompt("system")
    router_prompt = settings.get_prompt("tool_router")
    profile_update_prompt = settings.get_prompt("profile_update")
    profile_update_response_prompt = settings.get_prompt("profile_update_response")
    general_chat_prompt = settings.get_prompt("general_chat")
    calorie_prompt = settings.get_prompt("calorie_estimation_response")
    diet_prompt = settings.get_prompt("diet_suggestion_response")
    workout_prompt = settings.get_prompt("workout_rest_response")
    multi_tool_prompt = settings.get_prompt("multi_tool_response")

    assert "Naija Gym Buddy" in system_prompt
    assert "routing brain" in router_prompt
    assert "normalized profile updates" in profile_update_prompt
    assert "fitness profile was updated" in profile_update_response_prompt
    assert "fast conversational reply" in general_chat_prompt
    assert "calorie estimation tool" in calorie_prompt
    assert "diet suggestion tool" in diet_prompt
    assert "workout/rest tool" in workout_prompt
    assert "multiple internal fitness tools" in multi_tool_prompt


def test_system_prompt_prioritizes_brief_contextual_recall_answers() -> None:
    settings = Settings()

    system_prompt = settings.get_prompt("system")

    assert "Long answers are not always better" in system_prompt
    assert "fitness, nutrition, body-wellness" in system_prompt
    assert "first look for the answer in recent conversation and saved memory" in system_prompt
    assert "give the answer directly and briefly" in system_prompt


def test_general_chat_prompt_uses_context_without_forcing_it_into_greetings() -> None:
    settings = Settings()

    general_chat_prompt = settings.get_prompt("general_chat")

    assert "Use the user's context before answering" in general_chat_prompt
    assert "Use context only when it actually helps" in general_chat_prompt
    assert "For simple greetings" in general_chat_prompt


def test_router_prompt_reasons_about_goal_statements_without_exact_keywords() -> None:
    settings = Settings()

    router_prompt = settings.get_prompt("tool_router")

    assert "body wellness" in router_prompt
    assert "do not depend on exact keywords" in router_prompt
    assert "multiple internal tools" in router_prompt
    assert "tool_calls" in router_prompt
    assert "body-composition goal decisions or goal statements" in router_prompt
    assert "time-boxed goal" in router_prompt
    assert '"Give me a workout for my bulk" -> workout_rest_suggestion' in router_prompt


def test_router_prompt_accepts_common_meal_portions_and_combined_requests() -> None:
    settings = Settings()

    router_prompt = settings.get_prompt("tool_router")

    assert '"1 plate"' in router_prompt
    assert "Only mark portion_size missing when the food has no usable quantity at all" in router_prompt
    assert "do not ask again for the jollof rice portion" in router_prompt
    assert "with chicken" in router_prompt
    assert "Never ask whether chicken is skin-on or skinless" in router_prompt
    assert "the chicken had skin" in router_prompt
    assert "calorie_estimation_tool, then workout_rest_tool" in router_prompt
    assert '"needs_more_info": false' in router_prompt


def test_profile_update_prompt_returns_normalized_updates_schema() -> None:
    settings = Settings()

    profile_update_prompt = settings.get_prompt("profile_update")

    assert "Reason about the user's message as fitness, nutrition, body-wellness" in profile_update_prompt
    assert "fitness_goal" in profile_update_prompt
    assert "workout_days_per_week" in profile_update_prompt
    assert '"updates"' in profile_update_prompt


def test_tool_response_prompts_are_specific_to_each_tool() -> None:
    settings = Settings()

    calorie_prompt = settings.get_prompt("calorie_estimation_response")
    diet_prompt = settings.get_prompt("diet_suggestion_response")
    workout_prompt = settings.get_prompt("workout_rest_response")

    assert "total calories first" in calorie_prompt
    assert "Nigerian-friendly food advice" in diet_prompt
    assert "workout, rest, or how to train today" in workout_prompt
