from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from anyio import to_thread
from supabase import Client

from src.dataclasses.customer import CustomerContext


class SupabaseRepository:
    def __init__(self, client: Client, memory_window_days: int) -> None:
        self.client = client
        self.memory_window_days = memory_window_days

    async def create_customer(self) -> UUID:
        def op() -> dict[str, Any]:
            return self.client.table("customers").insert({"timezone": "Africa/Lagos"}).execute().data[0]

        row = await to_thread.run_sync(op)
        return UUID(row["id"])

    async def get_customer_context(self, customer_id: UUID) -> CustomerContext | None:
        def op() -> dict[str, Any] | None:
            customer_rows = (
                self.client.table("customers")
                .select("*")
                .eq("id", str(customer_id))
                .limit(1)
                .execute()
                .data
            )
            if not customer_rows:
                return None
            profile_rows = (
                self.client.table("user_profiles")
                .select("*")
                .eq("customer_id", str(customer_id))
                .limit(1)
                .execute()
                .data
            )
            return {"customer": customer_rows[0], "profile": profile_rows[0] if profile_rows else {}}

        row = await to_thread.run_sync(op)
        if row is None:
            return None

        customer = row["customer"]
        profile = row["profile"]
        return CustomerContext(
            customer_id=customer_id,
            display_name=customer.get("display_name"),
            email=customer.get("email"),
            fitness_goal=profile.get("fitness_goal"),
            experience_level=profile.get("experience_level"),
            workout_days_per_week=profile.get("workout_days_per_week"),
            preferred_workout_location=profile.get("preferred_workout_location"),
            diet_preference=profile.get("diet_preference"),
            allergies_or_restrictions=profile.get("allergies_or_restrictions"),
            notes=profile.get("notes"),
        )

    async def upsert_profile(self, customer_id: UUID, updates: dict[str, Any]) -> None:
        payload = {"customer_id": str(customer_id), **updates, "updated_at": datetime.now(UTC).isoformat()}

        def op() -> None:
            self.client.table("user_profiles").upsert(payload, on_conflict="customer_id").execute()

        await to_thread.run_sync(op)

    async def save_chat_message(
        self,
        customer_id: UUID,
        role: str,
        content: str,
        intent: str | None = None,
    ) -> None:
        expires_at = datetime.now(UTC) + timedelta(days=self.memory_window_days)
        payload = {
            "customer_id": str(customer_id),
            "role": role,
            "content": content,
            "intent": intent,
            "expires_at": expires_at.isoformat(),
        }

        def op() -> None:
            self.client.table("chat_messages").insert(payload).execute()

        await to_thread.run_sync(op)

    async def get_recent_chat_messages(self, customer_id: UUID) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(days=self.memory_window_days)

        def op() -> list[dict[str, Any]]:
            rows = (
                self.client.table("chat_messages")
                .select("role, content, intent, created_at")
                .eq("customer_id", str(customer_id))
                .gte("created_at", cutoff.isoformat())
                .order("created_at", desc=True)
                .limit(30)
                .execute()
                .data
            )
            return list(reversed(rows))

        return await to_thread.run_sync(op)

    async def get_memory(self, customer_id: UUID) -> list[dict[str, Any]]:
        now = datetime.now(UTC).isoformat()

        def op() -> list[dict[str, Any]]:
            return (
                self.client.table("user_memory")
                .select("memory_type, summary, importance, created_at")
                .eq("customer_id", str(customer_id))
                .gte("expires_at", now)
                .order("importance", desc=True)
                .limit(20)
                .execute()
                .data
            )

        return await to_thread.run_sync(op)

    async def save_memory(
        self,
        customer_id: UUID,
        memory_type: str,
        summary: str,
        importance: int = 1,
        ttl_days: int | None = None,
    ) -> None:
        expires_at = datetime.now(UTC) + timedelta(days=ttl_days or self.memory_window_days)
        payload = {
            "customer_id": str(customer_id),
            "memory_type": memory_type,
            "summary": summary,
            "importance": importance,
            "expires_at": expires_at.isoformat(),
        }

        def op() -> None:
            self.client.table("user_memory").insert(payload).execute()

        await to_thread.run_sync(op)

    async def replace_memory(
        self,
        customer_id: UUID,
        memory_type: str,
        summary: str,
        importance: int = 1,
        ttl_days: int | None = None,
    ) -> None:
        expires_at = datetime.now(UTC) + timedelta(days=ttl_days or self.memory_window_days)
        payload = {
            "customer_id": str(customer_id),
            "memory_type": memory_type,
            "summary": summary,
            "importance": importance,
            "expires_at": expires_at.isoformat(),
        }

        def op() -> None:
            (
                self.client.table("user_memory")
                .delete()
                .eq("customer_id", str(customer_id))
                .eq("memory_type", memory_type)
                .execute()
            )
            self.client.table("user_memory").insert(payload).execute()

        await to_thread.run_sync(op)

    async def get_food_logs(self, customer_id: UUID) -> list[dict[str, Any]]:
        cutoff = datetime.now(UTC) - timedelta(days=self.memory_window_days)

        def op() -> list[dict[str, Any]]:
            return (
                self.client.table("food_logs")
                .select("*")
                .eq("customer_id", str(customer_id))
                .gte("meal_time", cutoff.isoformat())
                .order("meal_time", desc=True)
                .limit(20)
                .execute()
                .data
            )

        return await to_thread.run_sync(op)

    async def save_food_log(self, payload: dict[str, Any]) -> None:
        def op() -> None:
            self.client.table("food_logs").insert(payload).execute()

        await to_thread.run_sync(op)

    async def find_food_reference(self, normalized_food_name: str) -> dict[str, Any] | None:
        def op() -> dict[str, Any] | None:
            rows = (
                self.client.table("food_reference_cache")
                .select("*")
                .eq("country_context", "Nigeria")
                .or_(f"normalized_food_name.eq.{normalized_food_name},aliases.cs.{{{normalized_food_name}}}")
                .limit(1)
                .execute()
                .data
            )
            return rows[0] if rows else None

        return await to_thread.run_sync(op)

    async def get_food_references(self) -> list[dict[str, Any]]:
        def op() -> list[dict[str, Any]]:
            return (
                self.client.table("food_reference_cache")
                .select("*")
                .eq("country_context", "Nigeria")
                .execute()
                .data
            )

        return await to_thread.run_sync(op)

    async def save_diet_suggestion(self, payload: dict[str, Any]) -> None:
        def op() -> None:
            self.client.table("diet_suggestions").insert(payload).execute()

        await to_thread.run_sync(op)

    async def get_workout_logs(self, customer_id: UUID) -> list[dict[str, Any]]:
        def op() -> list[dict[str, Any]]:
            return (
                self.client.table("workout_logs")
                .select("*")
                .eq("customer_id", str(customer_id))
                .order("workout_date", desc=True)
                .limit(14)
                .execute()
                .data
            )

        return await to_thread.run_sync(op)

    async def save_workout_plan(self, payload: dict[str, Any]) -> None:
        def op() -> None:
            self.client.table("workout_plans").insert(payload).execute()

        await to_thread.run_sync(op)

    async def save_workout_log(self, payload: dict[str, Any]) -> None:
        def op() -> None:
            self.client.table("workout_logs").insert(payload).execute()

        await to_thread.run_sync(op)

    async def save_tool_call(self, payload: dict[str, Any]) -> None:
        def op() -> None:
            self.client.table("tool_calls").insert(payload).execute()

        await to_thread.run_sync(op)
