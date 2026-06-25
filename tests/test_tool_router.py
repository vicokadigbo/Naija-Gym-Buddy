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


class FakeInvalidIntentLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"unknown","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"unknown_tool","tool_input":{"request_text":"'
            + user_message
            + '"}}'
        )


class FakeInvalidJSONLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return "not json"


class FakeMultiToolLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"diet_suggestion","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"diet_suggestion_tool",'
            '"tool_input":{"request_text":"What should I eat after this meal?"},'
            '"tool_calls":['
            '{"tool_name":"calorie_estimation_tool","tool_input":{"raw_meal_text":"2 wraps eba and egusi with beef"}},'
            '{"tool_name":"diet_suggestion_tool","tool_input":{"request_text":"What should I eat after this meal?"}}'
            "]}"
        )


class FakeWebSearchLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"general_chat","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"web_search_tool",'
            '"tool_input":{"query":"creatine safety muscle gain reputable source",'
            '"reason":"Supplement question needs external evidence","freshness_required":true},'
            '"tool_calls":[{"tool_name":"web_search_tool","tool_input":{'
            '"query":"creatine safety muscle gain reputable source",'
            '"reason":"Supplement question needs external evidence","freshness_required":true}}]}'
        )


class FakeRepairPackagedFoodLLMService:
    async def generate_router_decision(self, user_message: str, context: str = "") -> str:
        return (
            '{"intent":"calorie_estimation","needs_more_info":true,'
            '"missing_fields":["portion_size"],'
            '"follow_up_question":"What is the portion size of the jollof rice and is the chicken skin-on or skinless?",'
            '"tool_name":null,"tool_input":null,"tool_calls":[]}'
        )

    async def generate_router_repair_decision(
        self,
        user_message: str,
        context: str,
        first_decision: dict,
    ) -> str:
        return (
            '{"intent":"general_chat","needs_more_info":false,'
            '"missing_fields":[],"follow_up_question":null,'
            '"tool_name":"web_search_tool",'
            '"tool_input":{"query":"Golden Penny Jollof noodles calories nutrition facts Nigeria 3 packs",'
            '"reason":"User is asking about a specific packaged food and provided a usable quantity in follow-up.",'
            '"freshness_required":false,"max_results":5},'
            '"tool_calls":[{"tool_name":"web_search_tool","tool_input":{'
            '"query":"Golden Penny Jollof noodles calories nutrition facts Nigeria 3 packs",'
            '"reason":"User is asking about a specific packaged food and provided a usable quantity in follow-up.",'
            '"freshness_required":false,"max_results":5}}]}'
        )


def test_async_router_uses_llm_decision() -> None:
    decision = asyncio.run(ToolRouter(FakeLLMService()).adecide("Should I train today?"))

    assert decision.intent == "workout_rest_suggestion"
    assert decision.needs_more_info is False
    assert decision.tool_name == "workout_rest_tool"


def test_llm_missing_info_decision_disables_tool() -> None:
    decision = asyncio.run(ToolRouter(FakeCalorieLLMService()).adecide("I ate eba and egusi."))

    assert decision.intent == "calorie_estimation"
    assert decision.needs_more_info is True
    assert decision.tool_name is None
    assert decision.tool_input is None
    assert decision.missing_fields == ["portion_size"]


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


def test_llm_router_can_return_multiple_tool_calls() -> None:
    decision = asyncio.run(
        ToolRouter(FakeMultiToolLLMService()).adecide(
            "I ate 2 wraps eba and egusi with beef. What should I eat later?"
        )
    )

    assert decision.intent == "diet_suggestion"
    assert decision.needs_more_info is False
    assert decision.tool_name == "diet_suggestion_tool"
    assert decision.tool_calls == [
        {
            "tool_name": "calorie_estimation_tool",
            "tool_input": {"raw_meal_text": "2 wraps eba and egusi with beef"},
        },
        {
            "tool_name": "diet_suggestion_tool",
            "tool_input": {"request_text": "What should I eat after this meal?"},
        },
    ]


def test_llm_router_can_return_web_search_tool_call() -> None:
    decision = asyncio.run(ToolRouter(FakeWebSearchLLMService()).adecide("Is creatine safe?"))

    assert decision.intent == "general_chat"
    assert decision.needs_more_info is False
    assert decision.tool_name == "web_search_tool"
    assert decision.tool_input == {
        "query": "creatine safety muscle gain reputable source",
        "reason": "Supplement question needs external evidence",
        "freshness_required": True,
    }
    assert decision.tool_calls == [
        {
            "tool_name": "web_search_tool",
            "tool_input": {
                "query": "creatine safety muscle gain reputable source",
                "reason": "Supplement question needs external evidence",
                "freshness_required": True,
            },
        }
    ]


def test_llm_router_repairs_stale_packaged_food_follow_up() -> None:
    context = (
        "Recent conversation:\n"
        "user: How many calories are in one pack of Golden Penny Jollof noodles, and is it okay for cutting?\n"
        "assistant: Could you please specify the portion size of the Golden Penny Jollof noodles?"
    )

    decision = asyncio.run(ToolRouter(FakeRepairPackagedFoodLLMService()).adecide("3 packs", context))

    assert decision.intent == "general_chat"
    assert decision.needs_more_info is False
    assert decision.tool_name == "web_search_tool"
    assert decision.tool_input == {
        "query": "Golden Penny Jollof noodles calories nutrition facts Nigeria 3 packs",
        "reason": "User is asking about a specific packaged food and provided a usable quantity in follow-up.",
        "freshness_required": False,
        "max_results": 5,
    }


def test_invalid_llm_intent_falls_back_to_general_chat() -> None:
    decision = asyncio.run(ToolRouter(FakeInvalidIntentLLMService()).adecide("hello"))

    assert decision.intent == "general_chat"
    assert decision.needs_more_info is False
    assert decision.tool_name is None
    assert decision.tool_calls == []


def test_invalid_llm_json_falls_back_to_general_chat() -> None:
    decision = asyncio.run(ToolRouter(FakeInvalidJSONLLMService()).adecide("where do I stay again?"))

    assert decision.intent == "general_chat"
    assert decision.needs_more_info is False
    assert decision.tool_name is None
    assert decision.tool_calls == []
