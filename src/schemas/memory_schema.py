from pydantic import BaseModel


class MemorySummary(BaseModel):
    memory_type: str
    summary: str
    importance: int = 1
