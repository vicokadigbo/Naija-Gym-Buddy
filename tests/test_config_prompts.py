from src.core.config import Settings


def test_settings_loads_prompt_by_name() -> None:
    settings = Settings()

    system_prompt = settings.get_prompt("system")
    router_prompt = settings.get_prompt("tool_router")
    profile_update_prompt = settings.get_prompt("profile_update")
    profile_update_response_prompt = settings.get_prompt("profile_update_response")
    route_repair_prompt = settings.get_prompt("route_repair")
    general_chat_prompt = settings.get_prompt("general_chat")
    calorie_prompt = settings.get_prompt("calorie_estimation_response")
    diet_prompt = settings.get_prompt("diet_suggestion_response")
    workout_prompt = settings.get_prompt("workout_rest_response")
    multi_tool_prompt = settings.get_prompt("multi_tool_response")
    web_search_prompt = settings.get_prompt("web_search_response")

    assert "Naija Gym Buddy" in system_prompt
    assert "routing brain" in router_prompt
    assert "normalized profile updates" in profile_update_prompt
    assert "fitness profile was updated" in profile_update_response_prompt
    assert "audit and repair" in route_repair_prompt
    assert "fast conversational reply" in general_chat_prompt
    assert "calorie estimation tool" in calorie_prompt
    assert "diet suggestion tool" in diet_prompt
    assert "workout/rest tool" in workout_prompt
    assert "multiple internal fitness tools" in multi_tool_prompt
    assert "web search results" in web_search_prompt


def test_development_settings_reload_prompt_file_changes(tmp_path) -> None:
    prompt_file = tmp_path / "prompt.yaml"
    prompt_file.write_text("example:\n  content: |\n    first\n", encoding="utf-8")
    settings = Settings(prompt_yaml_path=str(prompt_file), app_env="development")

    assert settings.get_prompt("example") == "first"

    prompt_file.write_text("example:\n  content: |\n    second\n", encoding="utf-8")

    assert settings.get_prompt("example") == "second"


def test_supabase_url_requires_full_project_url() -> None:
    settings = Settings(
        supabase_url="PROJECT_REF.supabase.co",
        supabase_service_role_key="service-role-key",
    )

    try:
        settings.require_supabase()
    except RuntimeError as exc:
        assert "SUPABASE_URL must be a full project URL" in str(exc)
    else:
        raise AssertionError("Expected malformed SUPABASE_URL to raise RuntimeError")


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


def test_router_prompt_uses_web_search_only_as_fallback() -> None:
    settings = Settings()

    router_prompt = settings.get_prompt("tool_router")

    assert "Use web_search_tool only when" in router_prompt
    assert "Do not use web_search_tool for normal common-meal calorie estimates" in router_prompt
    assert "specific packaged foods" in router_prompt
    assert "supplements" in router_prompt
    assert "Golden Penny noodles chicken flavor" in router_prompt
    assert "one pack of Golden Penny Jollof noodles" in router_prompt
    assert "one pack of Indomitables noodles" in router_prompt
    assert 'Never ask "What is the portion size of one pack?"' in router_prompt
    assert "3 packs" in router_prompt
    assert "immediately previous packaged food/product question" in router_prompt
    assert "not an older meal from context" in router_prompt
    assert "Is creatine safe for muscle gain?" in router_prompt
    assert "Find gyms near Lekki Phase 1" in router_prompt
    assert '"Give me a beginner chest workout" -> workout_rest_suggestion, no web_search_tool' in router_prompt
    assert '"I ate 1 plate of jollof rice with chicken" -> calorie_estimation, no web_search_tool' in router_prompt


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
    web_search_prompt = settings.get_prompt("web_search_response")

    assert "total calories first" in calorie_prompt
    assert "Always respect the tool confidence field" in calorie_prompt
    assert "Nigerian-friendly food advice" in diet_prompt
    assert "weekly_plan" in diet_prompt
    assert "Do not repeat the same 2-3 meals every day" in diet_prompt
    assert "workout, rest, or how to train today" in workout_prompt
    assert "tool result is context, not a prewritten plan" in workout_prompt
    assert "Generate the recommendation yourself" in workout_prompt
    assert "Include source names and links" in web_search_prompt
    assert "Tavily-derived provider_score, source_quality, and source_quality_reason" in web_search_prompt
    assert "not a hardcoded source whitelist" in web_search_prompt
    assert "marketplace or retailer pages" in web_search_prompt
