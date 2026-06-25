from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass
class AgentDecision:
    intent: str
    needs_more_info: bool
    follow_up_question: str | None
    tool_name: str | None
    tool_input: dict[str, Any] | None
    missing_fields: list[str] | None = None
    tool_calls: list[dict[str, Any]] | None = None


@dataclass
class AgentFinalResponse:
    customer_id: UUID
    reply: str
    intent: str
    tool_used: str | None
    needs_more_info: bool
    missing_fields: list[str] | None = None
