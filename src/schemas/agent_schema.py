from uuid import UUID

from pydantic import BaseModel, Field


class AgentChatRequest(BaseModel):
    customer_id: UUID | None = None
    message: str = Field(min_length=1, max_length=4000)


class AgentChatResponse(BaseModel):
    customer_id: UUID
    reply: str
    intent: str
    tool_used: str | None
    needs_more_info: bool
    missing_fields: list[str] = Field(default_factory=list)
