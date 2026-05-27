from src.services.tool_router import ToolRouter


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
