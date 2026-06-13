import asyncio

from src.services.tool_router import ToolRouter


class FakeLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"workout_rest_suggestion","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"workout_rest_tool","tool_input":{"request_text":"'
            + user_message
            + '"}}'
        )


class FakeWorkoutLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"workout_rest_suggestion","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"workout_rest_tool","tool_input":{"request_text":"'
            + user_message
            + '"}}'
        )


class FakeCalorieLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"calorie_estimation","needs_more_info":true,'
            '"missing_fields":["portion_size"],'
            '"follow_up_question":"What quantity did you eat?",'
            '"tool_name":null,"tool_input":null}'
        )


class FakeResolvedCalorieLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"calorie_estimation","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"calorie_estimation_tool",'
            '"tool_input":{"raw_meal_text":"I ate eba and egusi. Follow-up details: 2 wraps and beef"}}'
        )


def test_calorie_message_with_missing_portions_needs_more_info() -> None:
    decision = ToolRouter().decide("I ate eba and egusi.")

    assert decision.intent == "calorie_estimation"
    assert decision.needs_more_info is True
    assert decision.tool_name is None
    assert "eba_quantity" in (decision.missing_fields or [])
    assert "egusi_quantity" in (decision.missing_fields or [])
    assert "protein_details" in (decision.missing_fields or [])


def test_complete_calorie_message_routes_to_calorie_tool() -> None:
    decision = ToolRouter().decide("I ate 2 wraps of eba, 1 medium bowl of egusi, and 2 pieces of beef.")

    assert decision.intent == "calorie_estimation"
    assert decision.needs_more_info is False
    assert decision.tool_name == "calorie_estimation_tool"
    assert decision.missing_fields == []


def test_async_router_uses_llm_decision() -> None:
    decision = asyncio.run(ToolRouter(FakeLLMService()).adecide("Should I train today?"))

    assert decision.intent == "workout_rest_suggestion"
    assert decision.needs_more_info is False
    assert decision.tool_name == "workout_rest_tool"


def test_form_check_routes_to_general_chat_without_tool() -> None:
    decision = ToolRouter().decide(
        "I sit upright with my chest out and pull the attachment to chin level. Is that right?"
    )

    assert decision.intent == "general_chat"
    assert decision.tool_name is None


def test_llm_workout_decision_is_guarded_for_form_check() -> None:
    decision = asyncio.run(
        ToolRouter(FakeWorkoutLLMService()).adecide(
            "I sit upright with my chest out and pull the attachment to chin level. Is that right?"
        )
    )

    assert decision.intent == "general_chat"
    assert decision.tool_name is None


def test_rdl_lower_back_troubleshooting_routes_to_general_chat_without_tool() -> None:
    decision = ToolRouter().decide("I keep feeling RDLs in my lower back, how do I avoid this?")

    assert decision.intent == "general_chat"
    assert decision.tool_name is None


def test_llm_workout_decision_is_guarded_for_rdl_lower_back_troubleshooting() -> None:
    decision = asyncio.run(
        ToolRouter(FakeWorkoutLLMService()).adecide(
            "I keep feeling RDLs in my lower back, how do I avoid this?"
        )
    )

    assert decision.intent == "general_chat"
    assert decision.tool_name is None


def test_recall_question_routes_to_general_chat_without_calorie_follow_up() -> None:
    decision = ToolRouter().decide("How many sandwiches did I say I had today?")

    assert decision.intent == "general_chat"
    assert decision.tool_name is None
    assert decision.needs_more_info is False


def test_llm_calorie_decision_is_guarded_for_recall_question() -> None:
    decision = asyncio.run(
        ToolRouter(FakeCalorieLLMService()).adecide("How many sandwiches did I say I had today?")
    )

    assert decision.intent == "general_chat"
    assert decision.tool_name is None
    assert decision.needs_more_info is False


def test_llm_calorie_follow_up_can_resolve_tool_input_from_context() -> None:
    context = (
        "Recent conversation:\n"
        "user: I ate eba and egusi.\n"
        "assistant: How many wraps of eba did you eat, and did you add meat or fish?"
    )

    decision = asyncio.run(ToolRouter(FakeResolvedCalorieLLMService()).adecide("2 wraps and beef", context))

    assert decision.intent == "calorie_estimation"
    assert decision.needs_more_info is False
    assert decision.tool_name == "calorie_estimation_tool"
    assert decision.tool_input == {
        "raw_meal_text": "I ate eba and egusi. Follow-up details: 2 wraps and beef"
    }
