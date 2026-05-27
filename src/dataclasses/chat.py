from dataclasses import dataclass
from uuid import UUID


@dataclass
class ChatMessage:
    customer_id: UUID
    role: str
    content: str
    intent: str | None = None
