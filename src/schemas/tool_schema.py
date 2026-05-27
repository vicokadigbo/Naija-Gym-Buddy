from typing import Any

from pydantic import BaseModel


class ToolResult(BaseModel):
    tool_name: str
    output: dict[str, Any]
    status: str = "success"
