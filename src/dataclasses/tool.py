from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass
class ToolCallRecord:
    customer_id: UUID
    tool_name: str
    input_json: dict[str, Any]
    output_json: dict[str, Any] | None
    status: str = "success"
    error_message: str | None = None
