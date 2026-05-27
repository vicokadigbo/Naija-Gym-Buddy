TOOL_ROUTER_PROMPT = """Classify the user message into one intent:
calorie_estimation, diet_suggestion, workout_rest_suggestion, profile_update, or general_chat.

Return only compact JSON with:
intent, needs_more_info, missing_fields, follow_up_question, tool_name, tool_input.
"""
