from __future__ import annotations

from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.config import Settings
from src.dataclasses.agent import AgentFinalResponse
from src.dataclasses.customer import CustomerContext
from src.db.repository import SupabaseRepository
from src.services.customer_service import CustomerService
from src.services.llm_service import LLMService
from src.services.memory_service import MemoryService
from src.services.tool_router import ToolRouter
from src.tools.calorie_estimation_tool import CalorieEstimationTool
from src.tools.diet_suggestion_tool import DietSuggestionTool
from src.tools.workout_rest_tool import WorkoutRestTool


class AgentService:
    def __init__(self, repository: SupabaseRepository, settings: Settings) -> None:
        self.repository = repository
        self.settings = settings
        self.customer_service = CustomerService(repository)
        self.memory_service = MemoryService(repository)
        self.llm_service = LLMService(settings)
        self.router = ToolRouter(self.llm_service)
        self.calorie_tool = CalorieEstimationTool(repository)
        self.diet_tool = DietSuggestionTool(repository)
        self.workout_tool = WorkoutRestTool(repository)

    async def chat(self, customer_id: UUID | None, message: str) -> AgentFinalResponse:
        customer = await self.customer_service.get_or_create_customer(customer_id)
        memory, recent_chats = await self.memory_service.load_context(customer.customer_id)
        context = self._format_runtime_context(memory, recent_chats)
        decision = await self.router.adecide(message, context)

        await self.repository.save_chat_message(customer.customer_id, "user", message, decision.intent)

        if decision.needs_more_info:
            reply = decision.follow_up_question or "I am close, but I need one more detail from you. Can you share a little more?"
            await self.repository.save_chat_message(customer.customer_id, "assistant", reply, decision.intent)
            await self.memory_service.remember_user_message(customer.customer_id, message, decision.intent)
            return AgentFinalResponse(
                customer_id=customer.customer_id,
                reply=reply,
                intent=decision.intent,
                tool_used=None,
                needs_more_info=True,
                missing_fields=decision.missing_fields or [],
            )

        if decision.intent == "profile_update":
            return await self._handle_profile_update(customer, message, context)
        if decision.tool_name == "calorie_estimation_tool":
            raw_meal_text = self._tool_input_text(decision.tool_input, ("raw_meal_text", "request_text"), message)
            response = await self._handle_calorie_estimation(
                customer.customer_id,
                raw_meal_text,
                context,
                user_message=message,
            )
        elif decision.tool_name == "diet_suggestion_tool":
            request_text = self._tool_input_text(decision.tool_input, ("request_text",), message)
            response = await self._handle_diet_suggestion(
                customer,
                request_text,
                memory,
                context,
                user_message=message,
            )
        elif decision.tool_name == "workout_rest_tool":
            request_text = self._tool_input_text(decision.tool_input, ("request_text",), message)
            response = await self._handle_workout(customer, request_text, context, user_message=message)
        else:
            response = await self._handle_general_chat(customer.customer_id, message, context)

        await self.repository.save_chat_message(customer.customer_id, "assistant", response.reply, response.intent)
        await self.memory_service.remember_user_message(customer.customer_id, message, response.intent)
        return response

    async def _handle_profile_update(
        self,
        customer: CustomerContext,
        message: str,
        context: str,
    ) -> AgentFinalResponse:
        try:
            profile_updates = await self.llm_service.generate_profile_update(message, context)
        except RuntimeError:
            profile_updates = {}

        updates = await self.customer_service.update_profile(customer, profile_updates)
        if updates:
            labels = ", ".join(key.replace("_", " ") for key in updates)
            reply = f"Nice, I have updated your profile for: {labels}. I will use that when planning meals and training suggestions."
        else:
            reply = (
                "I can tune your profile so my suggestions fit you better. Tell me things like your goal, "
                "how many days you train, your experience level, diet preference, or whether you prefer home or gym workouts."
            )
        await self.repository.save_chat_message(customer.customer_id, "assistant", reply, "profile_update")
        await self.memory_service.remember_user_message(customer.customer_id, message, "profile_update")
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="profile_update",
            tool_used=None,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _handle_calorie_estimation(
        self,
        customer_id: UUID,
        raw_meal_text: str,
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        result = await self.calorie_tool.run(customer_id, raw_meal_text)
        fallback_reply = self._fallback_calorie_reply(result)
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.calorie_tool.name,
            tool_result=asdict(result),
            fallback_reply=fallback_reply,
        )
        return AgentFinalResponse(
            customer_id=customer_id,
            reply=reply,
            intent="calorie_estimation",
            tool_used=self.calorie_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    @staticmethod
    def _fallback_calorie_reply(result: Any) -> str:
        breakdown = "\n".join(
            f"- {item.quantity} {item.name}: about {round(item.estimated_calories or 0)} calories"
            for item in result.items
        )
        reply = (
            f"Nice, I can work with that. Your meal is roughly {round(result.total_calories_estimate)} calories.\n\n"
            f"Here is the quick breakdown:\n{breakdown}\n\n"
            f"Macro-wise, that is about {result.protein_g}g protein, {result.carbs_g}g carbs, and {result.fat_g}g fat.\n\n"
            f"Treat this as a {result.confidence}-confidence estimate because Nigerian meals can swing a lot with portion size, oil, and meat."
        )
        return reply

    async def _handle_diet_suggestion(
        self,
        customer: CustomerContext,
        request_text: str,
        memory: list[dict],
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        food_logs = await self.repository.get_food_logs(customer.customer_id)
        result = await self.diet_tool.run(customer.customer_id, customer, request_text, memory, food_logs)
        fallback_reply = self._fallback_diet_reply(result)
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.diet_tool.name,
            tool_result=result,
            fallback_reply=fallback_reply,
        )
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="diet_suggestion",
            tool_used=self.diet_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    @staticmethod
    def _fallback_diet_reply(result: dict[str, Any]) -> str:
        meals = "\n".join(f"- {meal}" for meal in result["suggestion"]["suggested_meals"])
        reply = (
            "Good question. Here are some Nigerian-friendly options that should feel realistic, not punishment food:\n"
            f"{meals}\n\n"
            f"Why this fits: {result['reasoning_summary']} Keep the portions sensible, add protein where you can, and do not go extreme."
        )
        return reply

    async def _handle_workout(
        self,
        customer: CustomerContext,
        request_text: str,
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        workout_history = await self.repository.get_workout_logs(customer.customer_id)
        result = await self.workout_tool.run(customer.customer_id, customer, request_text, workout_history)
        fallback_reply = self._fallback_workout_reply(result)
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.workout_tool.name,
            tool_result=asdict(result),
            fallback_reply=fallback_reply,
        )
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="workout_rest_suggestion",
            tool_used=self.workout_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    @staticmethod
    def _fallback_workout_reply(result: Any) -> str:
        exercises = "\n".join(
            f"- {exercise.name}: {exercise.sets or ''} sets {exercise.reps or ''}".strip()
            for exercise in result.exercises or []
        )
        if exercises:
            reply = f"{result.summary}\n\nHere is a simple way to run it:\n{exercises}"
        else:
            reply = result.summary
        return reply

    async def _handle_general_chat(
        self,
        customer_id: UUID,
        message: str,
        context: str,
    ) -> AgentFinalResponse:
        try:
            reply = await self.llm_service.generate_reply(message, context)
        except RuntimeError:
            reply = (
                "I am here with you. I can help with Nigerian meal calories, food choices, workouts, or rest planning. "
                "What are we working on today?"
            )
        return AgentFinalResponse(
            customer_id=customer_id,
            reply=reply,
            intent="general_chat",
            tool_used=None,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _generate_tool_reply(
        self,
        user_message: str,
        context: str,
        tool_name: str,
        tool_result: dict[str, Any],
        fallback_reply: str,
    ) -> str:
        try:
            return await self.llm_service.generate_tool_response(
                user_message=user_message,
                context=context,
                tool_name=tool_name,
                tool_result=tool_result,
            )
        except RuntimeError:
            return fallback_reply

    @staticmethod
    def _tool_input_text(tool_input: dict[str, Any] | None, keys: tuple[str, ...], default: str) -> str:
        if not isinstance(tool_input, dict):
            return default
        for key in keys:
            value = tool_input.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return default

    def _format_runtime_context(self, memory: list[dict], recent_chats: list[dict]) -> str:
        lines = []
        saved_context = self.memory_service.format_context(memory)
        if saved_context:
            lines.append(saved_context)

        recent_lines = []
        for chat in recent_chats[-8:]:
            role = chat.get("role")
            content = str(chat.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                recent_lines.append(f"{role}: {content}")

        if recent_lines:
            lines.append("Recent conversation:\n" + "\n".join(recent_lines))
        return "\n\n".join(lines)


def final_response_to_dict(response: AgentFinalResponse) -> dict:
    return asdict(response)
