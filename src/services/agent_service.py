from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from typing import Any
from uuid import UUID

from src.core.config import Settings
from src.core.logger import get_logger, preview
from src.dataclasses.agent import AgentFinalResponse
from src.dataclasses.customer import CustomerContext
from src.db.repository import SupabaseRepository
from src.services.customer_service import CustomerService
from src.services.llm_service import LLMService
from src.services.memory_service import MemoryService
from src.services.tool_router import ToolRouter
from src.tools.calorie_estimation_tool import CalorieEstimationTool
from src.tools.diet_suggestion_tool import DietSuggestionTool
from src.tools.web_search_tool import TavilySearchProvider, WebSearchTool
from src.tools.workout_rest_tool import WorkoutRestTool


logger = get_logger(__name__)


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
        self.web_search_tool = WebSearchTool(repository, TavilySearchProvider(settings.tavily_api_key))

    async def chat(self, customer_id: UUID | None, message: str) -> AgentFinalResponse:
        logger.info(
            "agent.chat.start customer_id=%s message=%s",
            customer_id or "new_customer",
            preview(message),
        )
        customer = await self.customer_service.get_or_create_customer(customer_id)
        logger.info("agent.customer.loaded customer_id=%s existing=%s", customer.customer_id, customer_id is not None)
        memory, recent_chats = await self.memory_service.load_context(customer.customer_id)
        context = self._format_runtime_context(memory, recent_chats)
        logger.info(
            "agent.context.loaded customer_id=%s memory_count=%s recent_chat_count=%s context_chars=%s",
            customer.customer_id,
            len(memory),
            len(recent_chats),
            len(context),
        )
        decision = await self.router.adecide(message, context)

        await self.repository.save_chat_message(customer.customer_id, "user", message, decision.intent)
        logger.info("agent.chat.user_saved customer_id=%s intent=%s", customer.customer_id, decision.intent)

        if decision.needs_more_info:
            if not decision.follow_up_question:
                raise RuntimeError("Routing model requested more information without a follow-up question.")
            reply = decision.follow_up_question
            await asyncio.gather(
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, decision.intent),
                self.memory_service.remember_pending_clarification(
                    customer.customer_id,
                    decision.intent,
                    message,
                    reply,
                ),
            )
            logger.info(
                "agent.chat.needs_more_info customer_id=%s intent=%s missing_fields=%s follow_up=%s",
                customer.customer_id,
                decision.intent,
                decision.missing_fields or [],
                preview(reply),
            )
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
        tool_calls = decision.tool_calls or []
        if len(tool_calls) > 1:
            logger.info("agent.tools.multi.start customer_id=%s tool_calls=%s", customer.customer_id, len(tool_calls))
            response = await self._handle_multiple_tools(
                customer=customer,
                tool_calls=tool_calls,
                memory=memory,
                context=context,
                user_message=message,
                intent=decision.intent,
            )
        elif decision.tool_name == "calorie_estimation_tool":
            raw_meal_text = self._tool_input_text(decision.tool_input, ("raw_meal_text", "request_text"), message)
            response = await self._handle_calorie_estimation(
                customer,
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
        elif decision.tool_name == "web_search_tool":
            response = await self._handle_web_search(customer, decision.tool_input or {}, context, user_message=message)
        else:
            response = await self._handle_general_chat(customer.customer_id, message, context)

        await asyncio.gather(
            self.repository.save_chat_message(customer.customer_id, "assistant", response.reply, response.intent),
            self.memory_service.remember_clarification_resolution(customer.customer_id, message, memory),
        )
        logger.info(
            "agent.chat.done customer_id=%s intent=%s tool_used=%s reply_chars=%s",
            customer.customer_id,
            response.intent,
            response.tool_used,
            len(response.reply),
        )
        return response

    async def chat_stream(self, customer_id: UUID | None, message: str) -> AsyncIterator[dict[str, Any]]:
        logger.info(
            "agent.chat_stream.start customer_id=%s message=%s",
            customer_id or "new_customer",
            preview(message),
        )
        yield {"event": "status", "message": "Loading your profile..."}
        customer = await self.customer_service.get_or_create_customer(customer_id)
        logger.info("agent.customer.loaded customer_id=%s existing=%s", customer.customer_id, customer_id is not None)

        yield {"event": "status", "message": "Checking recent context..."}
        memory, recent_chats = await self.memory_service.load_context(customer.customer_id)
        context = self._format_runtime_context(memory, recent_chats)
        logger.info(
            "agent.context.loaded customer_id=%s memory_count=%s recent_chat_count=%s context_chars=%s",
            customer.customer_id,
            len(memory),
            len(recent_chats),
            len(context),
        )

        yield {"event": "status", "message": "Choosing the best response path..."}
        decision = await self.router.adecide(message, context)
        await self.repository.save_chat_message(customer.customer_id, "user", message, decision.intent)
        logger.info("agent.chat.user_saved customer_id=%s intent=%s", customer.customer_id, decision.intent)

        if decision.needs_more_info:
            if not decision.follow_up_question:
                raise RuntimeError("Routing model requested more information without a follow-up question.")
            response = AgentFinalResponse(
                customer_id=customer.customer_id,
                reply=decision.follow_up_question,
                intent=decision.intent,
                tool_used=None,
                needs_more_info=True,
                missing_fields=decision.missing_fields or [],
            )
            async for event in self._stream_static_response(
                response,
                after_reply=lambda reply: [
                    self.repository.save_chat_message(customer.customer_id, "assistant", reply, decision.intent),
                    self.memory_service.remember_pending_clarification(
                        customer.customer_id,
                        decision.intent,
                        message,
                        reply,
                    ),
                ],
            ):
                yield event
            return

        if decision.intent == "profile_update":
            async for event in self._stream_profile_update(customer, message, context, memory):
                yield event
            return

        tool_calls = decision.tool_calls or []
        if len(tool_calls) > 1:
            async for event in self._stream_multiple_tools(customer, tool_calls, memory, context, message, decision.intent):
                yield event
            return

        if decision.tool_name == "calorie_estimation_tool":
            raw_meal_text = self._tool_input_text(decision.tool_input, ("raw_meal_text", "request_text"), message)
            async for event in self._stream_calorie_estimation(customer, raw_meal_text, context, message, memory):
                yield event
            return

        if decision.tool_name == "diet_suggestion_tool":
            request_text = self._tool_input_text(decision.tool_input, ("request_text",), message)
            async for event in self._stream_diet_suggestion(customer, request_text, memory, context, message):
                yield event
            return

        if decision.tool_name == "workout_rest_tool":
            request_text = self._tool_input_text(decision.tool_input, ("request_text",), message)
            async for event in self._stream_workout(customer, request_text, context, message, memory):
                yield event
            return

        if decision.tool_name == "web_search_tool":
            async for event in self._stream_web_search(customer, decision.tool_input or {}, context, message, memory):
                yield event
            return

        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="general_chat",
            tool_used=None,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_reply_stream(message, context),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "general_chat"),
                self.memory_service.remember_clarification_resolution(customer.customer_id, message, memory),
            ],
        ):
            yield event

    async def _stream_profile_update(
        self,
        customer: CustomerContext,
        message: str,
        context: str,
        memory: list[dict],
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Updating your profile context..."}
        profile_updates = await self.llm_service.generate_profile_update(message, context)
        updates = await self.customer_service.update_profile(customer, profile_updates)
        remember_task = asyncio.create_task(
            self.memory_service.remember_profile_update(
                customer.customer_id,
                self._profile_memory_snapshot(customer, updates),
            )
        )
        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="profile_update",
            tool_used=None,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=message,
                context=context,
                tool_name="profile_update",
                tool_result={"updates": updates},
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "profile_update"),
                remember_task,
                self.memory_service.remember_clarification_resolution(customer.customer_id, message, memory),
            ],
        ):
            yield event

    async def _stream_calorie_estimation(
        self,
        customer: CustomerContext,
        raw_meal_text: str,
        context: str,
        user_message: str,
        memory: list[dict],
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Estimating calories..."}
        result = await self.calorie_tool.run(customer.customer_id, raw_meal_text, runtime_context=context)
        calorie_result = asdict(result)
        if _calorie_result_needs_web_fallback(calorie_result):
            async for event in self._stream_web_search(
                customer,
                _web_search_input_for_calorie_fallback(raw_meal_text, user_message),
                context,
                user_message,
                memory,
            ):
                yield event
            return

        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="calorie_estimation",
            tool_used=self.calorie_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=user_message,
                context=context,
                tool_name=self.calorie_tool.name,
                tool_result=calorie_result,
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "calorie_estimation"),
                self.memory_service.remember_calorie_estimate(customer.customer_id, raw_meal_text, result),
                self.memory_service.remember_clarification_resolution(customer.customer_id, user_message, memory),
            ],
        ):
            yield event

    async def _stream_diet_suggestion(
        self,
        customer: CustomerContext,
        request_text: str,
        memory: list[dict],
        context: str,
        user_message: str,
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Checking recent meals..."}
        food_logs = await self.repository.get_food_logs(customer.customer_id)
        result = await self.diet_tool.run(
            customer.customer_id,
            customer,
            request_text,
            memory,
            food_logs,
            runtime_context=context,
        )
        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="diet_suggestion",
            tool_used=self.diet_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=user_message,
                context=context,
                tool_name=self.diet_tool.name,
                tool_result=result,
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "diet_suggestion"),
                self.memory_service.remember_diet_suggestion(customer.customer_id, request_text, result),
                self.memory_service.remember_clarification_resolution(customer.customer_id, user_message, memory),
            ],
        ):
            yield event

    async def _stream_workout(
        self,
        customer: CustomerContext,
        request_text: str,
        context: str,
        user_message: str,
        memory: list[dict],
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Checking recent workouts..."}
        workout_history = await self.repository.get_workout_logs(customer.customer_id)
        result = await self.workout_tool.run(
            customer.customer_id,
            customer,
            request_text,
            workout_history,
            runtime_context=context,
        )
        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="workout_rest_suggestion",
            tool_used=self.workout_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=user_message,
                context=context,
                tool_name=self.workout_tool.name,
                tool_result=asdict(result),
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "workout_rest_suggestion"),
                self._save_generated_workout_plan(customer, result, reply),
                self.memory_service.remember_workout_suggestion(customer.customer_id, request_text, result, reply),
                self.memory_service.remember_clarification_resolution(customer.customer_id, user_message, memory),
            ],
        ):
            yield event

    async def _stream_web_search(
        self,
        customer: CustomerContext,
        tool_input: dict[str, Any],
        context: str,
        user_message: str,
        memory: list[dict],
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Searching for supporting info..."}
        result = await self._run_web_search(customer, tool_input, context, user_message)
        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent="general_chat",
            tool_used=self.web_search_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=user_message,
                context=context,
                tool_name=self.web_search_tool.name,
                tool_result=result,
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, "general_chat"),
                self._remember_web_search_answer(
                    customer.customer_id,
                    reply,
                    [{"tool_name": self.web_search_tool.name, "result": result}],
                ),
                self.memory_service.remember_clarification_resolution(customer.customer_id, user_message, memory),
            ],
        ):
            yield event

    async def _stream_multiple_tools(
        self,
        customer: CustomerContext,
        tool_calls: list[dict[str, Any]],
        memory: list[dict],
        context: str,
        user_message: str,
        intent: str,
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"event": "status", "message": "Running the requested tools..."}
        food_logs_task = None
        workout_history_task = None
        if any(call.get("tool_name") == "diet_suggestion_tool" for call in tool_calls):
            food_logs_task = asyncio.create_task(self.repository.get_food_logs(customer.customer_id))
        if any(call.get("tool_name") == "workout_rest_tool" for call in tool_calls):
            workout_history_task = asyncio.create_task(self.repository.get_workout_logs(customer.customer_id))

        results: list[dict[str, Any]] = []
        for call in tool_calls:
            tool_name = call.get("tool_name")
            tool_input = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}

            if tool_name == "calorie_estimation_tool":
                raw_meal_text = self._tool_input_text(tool_input, ("raw_meal_text", "request_text"), user_message)
                result = await self.calorie_tool.run(customer.customer_id, raw_meal_text, runtime_context=context)
                calorie_result = asdict(result)
                if _calorie_result_needs_web_fallback(calorie_result):
                    web_result = await self._run_web_search(
                        customer,
                        _web_search_input_for_calorie_fallback(raw_meal_text, user_message),
                        context,
                        user_message,
                    )
                    results.append({"tool_name": self.web_search_tool.name, "result": web_result})
                else:
                    results.append({"tool_name": tool_name, "result": calorie_result})
                    await self.memory_service.remember_calorie_estimate(customer.customer_id, raw_meal_text, result)
            elif tool_name == "diet_suggestion_tool":
                request_text = self._tool_input_text(tool_input, ("request_text",), user_message)
                food_logs = await food_logs_task if food_logs_task else []
                result = await self.diet_tool.run(
                    customer.customer_id,
                    customer,
                    request_text,
                    memory,
                    food_logs,
                    runtime_context=context,
                )
                results.append({"tool_name": tool_name, "result": result})
                await self.memory_service.remember_diet_suggestion(customer.customer_id, request_text, result)
            elif tool_name == "workout_rest_tool":
                request_text = self._tool_input_text(tool_input, ("request_text",), user_message)
                workout_history = await workout_history_task if workout_history_task else []
                result = await self.workout_tool.run(
                    customer.customer_id,
                    customer,
                    request_text,
                    workout_history,
                    runtime_context=context,
                )
                results.append({"tool_name": tool_name, "result": asdict(result)})
                await self.memory_service.remember_workout_suggestion(customer.customer_id, request_text, result)
            elif tool_name == "web_search_tool":
                result = await self._run_web_search(customer, tool_input, context, user_message)
                results.append({"tool_name": tool_name, "result": result})

        if not results:
            raise RuntimeError("Router returned multi-tool calls, but no supported tools could run.")

        response = AgentFinalResponse(
            customer_id=customer.customer_id,
            reply="",
            intent=intent,
            tool_used=", ".join(result["tool_name"] for result in results),
            needs_more_info=False,
            missing_fields=[],
        )
        async for event in self._stream_final_response(
            response,
            self.llm_service.generate_tool_response_stream(
                user_message=user_message,
                context=context,
                tool_name="multi_tool",
                tool_result={"tool_results": results},
            ),
            after_reply=lambda reply: [
                self.repository.save_chat_message(customer.customer_id, "assistant", reply, intent),
                self._save_multi_tool_workout_plans(customer, results, reply),
                self._remember_web_search_answer(customer.customer_id, reply, results),
                self.memory_service.remember_clarification_resolution(customer.customer_id, user_message, memory),
            ],
        ):
            yield event

    async def _stream_static_response(
        self,
        response: AgentFinalResponse,
        after_reply: Callable[[str], list[Awaitable[Any]]],
    ) -> AsyncIterator[dict[str, Any]]:
        yield _stream_metadata_event(response)
        if response.reply:
            yield {"event": "delta", "text": response.reply}
        await asyncio.gather(*after_reply(response.reply))
        yield {"event": "done", **final_response_to_dict(response)}

    async def _stream_final_response(
        self,
        response: AgentFinalResponse,
        chunks: AsyncIterator[str],
        after_reply: Callable[[str], list[Awaitable[Any]]],
    ) -> AsyncIterator[dict[str, Any]]:
        yield _stream_metadata_event(response)
        reply_parts: list[str] = []
        async for chunk in chunks:
            if not chunk:
                continue
            reply_parts.append(chunk)
            yield {"event": "delta", "text": chunk}
        response.reply = "".join(reply_parts).strip()
        await asyncio.gather(*after_reply(response.reply))
        logger.info(
            "agent.chat_stream.done customer_id=%s intent=%s tool_used=%s reply_chars=%s",
            response.customer_id,
            response.intent,
            response.tool_used,
            len(response.reply),
        )
        yield {"event": "done", **final_response_to_dict(response)}

    async def _handle_profile_update(
        self,
        customer: CustomerContext,
        message: str,
        context: str,
    ) -> AgentFinalResponse:
        profile_updates = await self.llm_service.generate_profile_update(message, context)
        updates = await self.customer_service.update_profile(customer, profile_updates)
        logger.info("agent.profile_update customer_id=%s update_keys=%s", customer.customer_id, list(updates.keys()))
        remember_task = asyncio.create_task(
            self.memory_service.remember_profile_update(
                customer.customer_id,
                self._profile_memory_snapshot(customer, updates),
            )
        )
        reply, _ = await asyncio.gather(
            self._generate_tool_reply(
                user_message=message,
                context=context,
                tool_name="profile_update",
                tool_result={"updates": updates},
            ),
            remember_task,
        )
        await self.repository.save_chat_message(customer.customer_id, "assistant", reply, "profile_update")
        logger.info("agent.profile_update.done customer_id=%s reply_chars=%s", customer.customer_id, len(reply))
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
        customer: CustomerContext,
        raw_meal_text: str,
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        customer_id = customer.customer_id
        logger.info("agent.tool.start tool=%s customer_id=%s meal=%s", self.calorie_tool.name, customer_id, preview(raw_meal_text))
        result = await self.calorie_tool.run(customer_id, raw_meal_text, runtime_context=context)
        logger.info(
            "agent.tool.done tool=%s customer_id=%s calories=%s confidence=%s",
            self.calorie_tool.name,
            customer_id,
            result.total_calories_estimate,
            result.confidence,
        )
        if _calorie_result_needs_web_fallback(asdict(result)):
            logger.info(
                "agent.tool.fallback_to_web_search customer_id=%s reason=low_confidence_calorie_result meal=%s",
                customer_id,
                preview(raw_meal_text),
            )
            return await self._handle_web_search(
                customer=customer,
                tool_input=_web_search_input_for_calorie_fallback(raw_meal_text, user_message),
                context=context,
                user_message=user_message,
            )

        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.calorie_tool.name,
            tool_result=asdict(result),
        )
        await self.memory_service.remember_calorie_estimate(customer_id, raw_meal_text, result)
        return AgentFinalResponse(
            customer_id=customer_id,
            reply=reply,
            intent="calorie_estimation",
            tool_used=self.calorie_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _handle_diet_suggestion(
        self,
        customer: CustomerContext,
        request_text: str,
        memory: list[dict],
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        logger.info("agent.tool.start tool=%s customer_id=%s request=%s", self.diet_tool.name, customer.customer_id, preview(request_text))
        food_logs = await self.repository.get_food_logs(customer.customer_id)
        result = await self.diet_tool.run(
            customer.customer_id,
            customer,
            request_text,
            memory,
            food_logs,
            runtime_context=context,
        )
        suggestion = result.get("suggestion", {})
        logger.info(
            "agent.tool.done tool=%s customer_id=%s suggested_meals=%s",
            self.diet_tool.name,
            customer.customer_id,
            len(suggestion.get("suggested_meals", [])) if isinstance(suggestion, dict) else 0,
        )
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.diet_tool.name,
            tool_result=result,
        )
        await self.memory_service.remember_diet_suggestion(customer.customer_id, request_text, result)
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="diet_suggestion",
            tool_used=self.diet_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _handle_workout(
        self,
        customer: CustomerContext,
        request_text: str,
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        logger.info("agent.tool.start tool=%s customer_id=%s request=%s", self.workout_tool.name, customer.customer_id, preview(request_text))
        workout_history = await self.repository.get_workout_logs(customer.customer_id)
        result = await self.workout_tool.run(
            customer.customer_id,
            customer,
            request_text,
            workout_history,
            runtime_context=context,
        )
        logger.info(
            "agent.tool.done tool=%s customer_id=%s recommendation=%s exercises=%s",
            self.workout_tool.name,
            customer.customer_id,
            result.recommendation_type,
            len(result.exercises or []),
        )
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.workout_tool.name,
            tool_result=asdict(result),
        )
        await self._save_generated_workout_plan(customer, result, reply)
        await self.memory_service.remember_workout_suggestion(customer.customer_id, request_text, result, reply)
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="workout_rest_suggestion",
            tool_used=self.workout_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _handle_multiple_tools(
        self,
        customer: CustomerContext,
        tool_calls: list[dict[str, Any]],
        memory: list[dict],
        context: str,
        user_message: str,
        intent: str,
    ) -> AgentFinalResponse:
        results: list[dict[str, Any]] = []
        food_logs_task = None
        workout_history_task = None
        if any(call.get("tool_name") == "diet_suggestion_tool" for call in tool_calls):
            food_logs_task = asyncio.create_task(self.repository.get_food_logs(customer.customer_id))
        if any(call.get("tool_name") == "workout_rest_tool" for call in tool_calls):
            workout_history_task = asyncio.create_task(self.repository.get_workout_logs(customer.customer_id))

        for call in tool_calls:
            tool_name = call.get("tool_name")
            tool_input = call.get("tool_input") if isinstance(call.get("tool_input"), dict) else {}
            logger.info("agent.tools.multi.call_start customer_id=%s tool=%s", customer.customer_id, tool_name)

            if tool_name == "calorie_estimation_tool":
                raw_meal_text = self._tool_input_text(tool_input, ("raw_meal_text", "request_text"), user_message)
                result = await self.calorie_tool.run(customer.customer_id, raw_meal_text, runtime_context=context)
                calorie_result = asdict(result)
                if _calorie_result_needs_web_fallback(calorie_result):
                    logger.info(
                        "agent.tools.multi.fallback_to_web_search customer_id=%s meal=%s",
                        customer.customer_id,
                        preview(raw_meal_text),
                    )
                    web_result = await self._run_web_search(
                        customer,
                        _web_search_input_for_calorie_fallback(raw_meal_text, user_message),
                        context,
                        user_message,
                    )
                    results.append({"tool_name": self.web_search_tool.name, "result": web_result})
                else:
                    results.append({"tool_name": tool_name, "result": calorie_result})
                    await self.memory_service.remember_calorie_estimate(customer.customer_id, raw_meal_text, result)
                logger.info("agent.tools.multi.call_done customer_id=%s tool=%s", customer.customer_id, tool_name)
            elif tool_name == "diet_suggestion_tool":
                request_text = self._tool_input_text(tool_input, ("request_text",), user_message)
                food_logs = await food_logs_task if food_logs_task else []
                result = await self.diet_tool.run(
                    customer.customer_id,
                    customer,
                    request_text,
                    memory,
                    food_logs,
                    runtime_context=context,
                )
                results.append({"tool_name": tool_name, "result": result})
                await self.memory_service.remember_diet_suggestion(customer.customer_id, request_text, result)
                logger.info("agent.tools.multi.call_done customer_id=%s tool=%s", customer.customer_id, tool_name)
            elif tool_name == "workout_rest_tool":
                request_text = self._tool_input_text(tool_input, ("request_text",), user_message)
                workout_history = await workout_history_task if workout_history_task else []
                result = await self.workout_tool.run(
                    customer.customer_id,
                    customer,
                    request_text,
                    workout_history,
                    runtime_context=context,
                )
                results.append({"tool_name": tool_name, "result": asdict(result)})
                await self.memory_service.remember_workout_suggestion(customer.customer_id, request_text, result)
                logger.info("agent.tools.multi.call_done customer_id=%s tool=%s", customer.customer_id, tool_name)
            elif tool_name == "web_search_tool":
                result = await self._run_web_search(customer, tool_input, context, user_message)
                results.append({"tool_name": tool_name, "result": result})
                logger.info("agent.tools.multi.call_done customer_id=%s tool=%s", customer.customer_id, tool_name)

        if not results:
            logger.info("agent.tools.multi.empty customer_id=%s", customer.customer_id)
            raise RuntimeError("Router returned multi-tool calls, but no supported tools could run.")

        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name="multi_tool",
            tool_result={"tool_results": results},
        )
        await self._save_multi_tool_workout_plans(customer, results, reply)
        await self._remember_web_search_answer(customer.customer_id, reply, results)
        tool_used = ", ".join(result["tool_name"] for result in results)
        logger.info("agent.tools.multi.done customer_id=%s tools=%s", customer.customer_id, tool_used)
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent=intent,
            tool_used=tool_used,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _save_generated_workout_plan(
        self,
        customer: CustomerContext,
        result: object,
        reply: str,
    ) -> None:
        payload = asdict(result) if hasattr(result, "__dataclass_fields__") else {}
        await self.repository.save_workout_plan(
            {
                "customer_id": str(customer.customer_id),
                "goal": payload.get("goal") or customer.fitness_goal,
                "days_per_week": payload.get("days_per_week") or customer.workout_days_per_week or 3,
                "experience_level": payload.get("experience_level") or customer.experience_level,
                "plan": {
                    "source": "llm_generated",
                    "reply": reply,
                    "tool_context": payload,
                },
            }
        )

    async def _save_multi_tool_workout_plans(
        self,
        customer: CustomerContext,
        results: list[dict[str, Any]],
        reply: str,
    ) -> None:
        for result in results:
            if result.get("tool_name") != self.workout_tool.name:
                continue
            tool_result = result.get("result")
            if not isinstance(tool_result, dict):
                continue
            await self.repository.save_workout_plan(
                {
                    "customer_id": str(customer.customer_id),
                    "goal": tool_result.get("goal") or customer.fitness_goal,
                    "days_per_week": tool_result.get("days_per_week") or customer.workout_days_per_week or 3,
                    "experience_level": tool_result.get("experience_level") or customer.experience_level,
                    "plan": {
                        "source": "llm_generated_multi_tool",
                        "reply": reply,
                        "tool_context": tool_result,
                    },
                }
            )

    async def _handle_web_search(
        self,
        customer: CustomerContext,
        tool_input: dict[str, Any],
        context: str,
        user_message: str,
    ) -> AgentFinalResponse:
        result = await self._run_web_search(customer, tool_input, context, user_message)
        reply = await self._generate_tool_reply(
            user_message=user_message,
            context=context,
            tool_name=self.web_search_tool.name,
            tool_result=result,
        )
        await self._remember_web_search_answer(
            customer.customer_id,
            reply,
            [{"tool_name": self.web_search_tool.name, "result": result}],
        )
        return AgentFinalResponse(
            customer_id=customer.customer_id,
            reply=reply,
            intent="general_chat",
            tool_used=self.web_search_tool.name,
            needs_more_info=False,
            missing_fields=[],
        )

    async def _run_web_search(
        self,
        customer: CustomerContext,
        tool_input: dict[str, Any],
        context: str,
        user_message: str,
    ) -> dict[str, Any]:
        query = self._tool_input_text(tool_input, ("query", "request_text"), user_message)
        reason = self._tool_input_text(tool_input, ("reason",), "External information may be needed.")
        freshness_required = bool(tool_input.get("freshness_required"))
        max_results = tool_input.get("max_results")
        preferred_sources = tool_input.get("preferred_sources")
        if not isinstance(preferred_sources, list):
            preferred_sources = None

        logger.info("agent.tool.start tool=%s customer_id=%s query=%s", self.web_search_tool.name, customer.customer_id, preview(query))
        result = await self.web_search_tool.run(
            customer_id=customer.customer_id,
            query=query,
            reason=reason,
            freshness_required=freshness_required,
            max_results=max_results if isinstance(max_results, int) else None,
            preferred_sources=[item for item in preferred_sources if isinstance(item, str)] if preferred_sources else None,
            runtime_context=context,
        )
        logger.info(
            "agent.tool.done tool=%s customer_id=%s status=%s results=%s",
            self.web_search_tool.name,
            customer.customer_id,
            result.get("status"),
            len(result.get("results", [])),
        )
        return result

    async def _handle_general_chat(
        self,
        customer_id: UUID,
        message: str,
        context: str,
    ) -> AgentFinalResponse:
        logger.info("agent.general_chat.start customer_id=%s", customer_id)
        reply = await self.llm_service.generate_reply(message, context)
        logger.info("agent.general_chat.done customer_id=%s reply_chars=%s", customer_id, len(reply))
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
    ) -> str:
        return await self.llm_service.generate_tool_response(
            user_message=user_message,
            context=context,
            tool_name=tool_name,
            tool_result=tool_result,
        )

    async def _remember_web_search_answer(
        self,
        customer_id: UUID,
        final_answer: str,
        tool_results: list[dict[str, Any]],
    ) -> None:
        source_urls: list[str] = []
        for item in tool_results:
            if item.get("tool_name") != self.web_search_tool.name:
                continue
            result = item.get("result")
            if not isinstance(result, dict):
                continue
            for search_result in result.get("results", []):
                if isinstance(search_result, dict) and search_result.get("url"):
                    source_urls.append(str(search_result["url"]))

        if not source_urls:
            return

        await self.memory_service.remember_web_search_answer(customer_id, final_answer, source_urls)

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

    @staticmethod
    def _profile_memory_snapshot(customer: CustomerContext, updates: dict[str, object]) -> dict[str, object]:
        snapshot: dict[str, object] = {
            "fitness_goal": customer.fitness_goal,
            "experience_level": customer.experience_level,
            "workout_days_per_week": customer.workout_days_per_week,
            "preferred_workout_location": customer.preferred_workout_location,
            "diet_preference": customer.diet_preference,
            "allergies_or_restrictions": customer.allergies_or_restrictions,
            "notes": customer.notes,
        }
        snapshot.update(updates)
        return {key: value for key, value in snapshot.items() if value not in (None, "", [])}


def final_response_to_dict(response: AgentFinalResponse) -> dict:
    return asdict(response)


def _stream_metadata_event(response: AgentFinalResponse) -> dict[str, Any]:
    return {
        "event": "metadata",
        "customer_id": response.customer_id,
        "intent": response.intent,
        "tool_used": response.tool_used,
        "needs_more_info": response.needs_more_info,
        "missing_fields": response.missing_fields or [],
    }


def _calorie_result_needs_web_fallback(result: dict[str, Any]) -> bool:
    return (
        str(result.get("confidence") or "").lower() == "low"
        and float(result.get("total_calories_estimate") or 0) <= 0
        and not result.get("items")
    )


def _web_search_input_for_calorie_fallback(raw_meal_text: str, user_message: str) -> dict[str, Any]:
    query_text = raw_meal_text if raw_meal_text.strip() else user_message
    return {
        "query": f"{query_text} calories nutrition facts",
        "reason": "Internal calorie estimation returned low confidence with no matched food items.",
        "freshness_required": False,
        "max_results": 5,
        "preferred_sources": ["official product page", "nutrition database", "reputable retailer"],
    }
