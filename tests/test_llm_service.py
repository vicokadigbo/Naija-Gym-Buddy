from types import SimpleNamespace

from src.core.config import Settings
from src.services.llm_service import (
    LLMService,
    _parse_huggingface_stream_chunk,
    _parse_google_ai_studio_stream_line,
    _parse_google_ai_studio_response,
    _tool_response_prompt_name,
)


def test_build_general_chat_messages_include_general_chat_prompt() -> None:
    messages = LLMService._build_messages(
        user_message="How do I improve my squat?",
        context="Recent conversation: user trains at a gym.",
        system_prompt="You are Naija Gym Buddy.",
        task_prompt="You are handling a fast conversational reply.",
    )

    assert messages[0]["role"] == "system"
    assert "You are Naija Gym Buddy." in messages[0]["content"]
    assert "You are handling a fast conversational reply." in messages[0]["content"]
    assert "Recent conversation: user trains at a gym." in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert "How do I improve my squat?" in messages[1]["content"]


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


def test_tool_response_prompt_name_matches_each_internal_tool() -> None:
    assert _tool_response_prompt_name("profile_update") == "profile_update_response"
    assert _tool_response_prompt_name("calorie_estimation_tool") == "calorie_estimation_response"
    assert _tool_response_prompt_name("diet_suggestion_tool") == "diet_suggestion_response"
    assert _tool_response_prompt_name("workout_rest_tool") == "workout_rest_response"
    assert _tool_response_prompt_name("multi_tool") == "multi_tool_response"
    assert _tool_response_prompt_name("web_search_tool") == "web_search_response"


def test_tool_response_prompt_name_rejects_unknown_tool() -> None:
    try:
        _tool_response_prompt_name("unknown_tool")
    except RuntimeError as exc:
        assert "No response prompt configured" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError for unknown tool prompt")


def test_llm_service_reuses_hugging_face_client_for_same_token() -> None:
    service = LLMService(Settings())

    first = service._get_client("token-one")
    second = service._get_client("token-one")
    third = service._get_client("token-two")

    assert first is second
    assert third is not first


def test_require_llm_defaults_to_hugging_face_when_token_exists() -> None:
    settings = Settings(
        llm_provider="auto",
        hf_api_token="hf-token",
        google_ai_studio_api_key="google-key",
    )

    assert settings.require_llm() == ("huggingface", "hf-token", "Qwen/Qwen2.5-7B-Instruct")


def test_require_llm_uses_google_ai_studio_when_selected() -> None:
    settings = Settings(
        llm_provider="google_ai_studio",
        google_ai_studio_api_key="google-key",
        google_ai_studio_model_id="gemini-test-model",
    )

    assert settings.require_llm() == ("google_ai_studio", "google-key", "gemini-test-model")


def test_require_llm_accepts_gemini_aliases() -> None:
    settings = Settings(
        llm_provider="gemini",
        GEMINI_API_KEY="gemini-key",
        GEMINI_MODEL_ID="gemini-alias-model",
    )

    assert settings.require_llm() == ("google_ai_studio", "gemini-key", "gemini-alias-model")


def test_google_ai_studio_payload_preserves_system_and_user_parts() -> None:
    payload = LLMService._build_google_ai_studio_payload(
        messages=[
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "User question"},
        ],
        model_id="gemini-test-model",
        max_tokens=123,
        temperature=0.25,
    )

    assert payload == {
        "model": "gemini-test-model",
        "input": "User question",
        "generation_config": {
            "temperature": 0.25,
            "max_output_tokens": 123,
        },
        "system_instruction": "System prompt",
    }


def test_google_ai_studio_response_parser_reads_output_text() -> None:
    assert _parse_google_ai_studio_response({"output_text": "  Hello from Gemini  "}) == "Hello from Gemini"


def test_google_ai_studio_response_parser_reads_interaction_steps() -> None:
    payload = {
        "id": "v1_example",
        "status": "completed",
        "steps": [
            {"type": "thought", "signature": "hidden"},
            {
                "type": "model_output",
                "content": [
                    {"type": "text", "text": "Hello"},
                    {"type": "text", "text": "from Interactions"},
                ],
            },
        ],
        "object": "interaction",
        "model": "gemini-3.1-flash-lite",
    }

    assert _parse_google_ai_studio_response(payload) == "Hello\nfrom Interactions"


def test_google_ai_studio_response_parser_keeps_generate_content_compatibility() -> None:
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Hello from generateContent"},
                    ]
                }
            }
        ]
    }

    assert _parse_google_ai_studio_response(payload) == "Hello from generateContent"


def test_google_ai_studio_stream_parser_reads_text_delta() -> None:
    line = 'data: {"event_type":"step.delta","delta":{"type":"text","text":"Hello"}}'

    assert _parse_google_ai_studio_stream_line(line) == "Hello"


def test_google_ai_studio_stream_parser_ignores_non_text_events() -> None:
    assert _parse_google_ai_studio_stream_line("") is None
    assert _parse_google_ai_studio_stream_line(": keep-alive") is None
    assert _parse_google_ai_studio_stream_line('data: {"event_type":"step.start"}') is None


def test_huggingface_stream_parser_reads_delta_content() -> None:
    payload = SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(content="Hello"),
            )
        ]
    )

    assert _parse_huggingface_stream_chunk(payload) == "Hello"
