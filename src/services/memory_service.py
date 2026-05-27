from uuid import UUID

from src.db.repository import SupabaseRepository


class MemoryService:
    def __init__(self, repository: SupabaseRepository) -> None:
        self.repository = repository

    async def load_context(self, customer_id: UUID) -> tuple[list[dict], list[dict]]:
        memory = await self.repository.get_memory(customer_id)
        chats = await self.repository.get_recent_chat_messages(customer_id)
        return memory, chats

    async def remember_user_message(self, customer_id: UUID, message: str, intent: str) -> None:
        lowered = message.lower()
        if intent == "calorie_estimation" and any(word in lowered for word in ("ate", "had", "meal", "rice", "eba", "egusi")):
            await self.repository.save_memory(customer_id, "recent_meal", f"User mentioned meal: {message}", 2)
        if intent == "profile_update":
            await self.repository.save_memory(customer_id, "profile_note", f"Profile update from user: {message}", 3)

    @staticmethod
    def format_context(memory: list[dict], food_logs: list[dict] | None = None) -> str:
        lines = [item.get("summary", "") for item in memory if item.get("summary")]
        if food_logs:
            for log in food_logs[:5]:
                raw_meal = log.get("raw_meal_text")
                calories = log.get("total_calories_estimate")
                if raw_meal:
                    lines.append(f"Recent meal: {raw_meal}, about {calories or 'unknown'} calories.")
        return "\n".join(lines)
