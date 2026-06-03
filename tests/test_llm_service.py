from src.services.llm_service import LLMService


def test_build_tool_messages_include_context_question_and_tool_result() -> None:
    messages = LLMService._build_tool_messages(
        user_message="Did I pass 500 calories?",
        context="Recent conversation: user ate breakfast.",
        tool_name="calorie_estimation_tool",
        tool_result={"total_calories_estimate": 900, "confidence": "medium"},
    )

    assert messages[0]["role"] == "system"
    assert "Recent conversation: user ate breakfast." in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert "Did I pass 500 calories?" in messages[1]["content"]
    assert "calorie_estimation_tool" in messages[1]["content"]
    assert "900" in messages[1]["content"]
