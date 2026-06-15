from src.services.llm_service import LLMService


def test_build_tool_messages_include_context_question_and_tool_result() -> None:
    messages = LLMService._build_tool_messages(
        user_message="Did I pass 500 calories?",
        context="Recent conversation: user ate breakfast.",
        tool_name="calorie_estimation_tool",
        tool_result={"total_calories_estimate": 900, "confidence": "medium"},
        system_prompt="You are Naija Gym Buddy.",
        tool_response_prompt="Use the tool result as the source of truth.",
    )

    assert messages[0]["role"] == "system"
    assert "You are Naija Gym Buddy." in messages[0]["content"]
    assert "Use the tool result as the source of truth." in messages[0]["content"]
    assert "Recent conversation: user ate breakfast." in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert "Did I pass 500 calories?" in messages[1]["content"]
    assert "calorie_estimation_tool" in messages[1]["content"]
    assert "900" in messages[1]["content"]


def test_build_profile_update_messages_include_context_and_yaml_prompt() -> None:
    messages = LLMService._build_profile_update_messages(
        user_message="I think I would bulk for 2 months",
        context="Recent conversation: user wants more muscle.",
        profile_update_prompt="You extract normalized profile updates.",
    )

    assert messages[0]["role"] == "system"
    assert "You extract normalized profile updates." in messages[0]["content"]
    assert "Recent conversation: user wants more muscle." in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert "I think I would bulk for 2 months" in messages[1]["content"]
