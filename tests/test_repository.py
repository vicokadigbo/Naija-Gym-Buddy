import asyncio
from uuid import uuid4

from src.db.repository import SupabaseRepository


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, data):
        self.data = data
        self.order_calls = []
        self.limit_value = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def gte(self, *_args, **_kwargs):
        return self

    def order(self, column, desc=False):
        self.order_calls.append({"column": column, "desc": desc})
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def execute(self):
        return FakeResponse(self.data)


class FakeClient:
    def __init__(self, data):
        self.query = FakeQuery(data)

    def table(self, name):
        assert name == "chat_messages"
        return self.query


def test_get_recent_chat_messages_fetches_latest_then_returns_chronological_order() -> None:
    newest_first_rows = [
        {"role": "assistant", "content": "latest", "created_at": "2026-01-03T00:00:00Z"},
        {"role": "user", "content": "middle", "created_at": "2026-01-02T00:00:00Z"},
        {"role": "assistant", "content": "oldest", "created_at": "2026-01-01T00:00:00Z"},
    ]
    client = FakeClient(newest_first_rows)
    repository = SupabaseRepository(client, memory_window_days=7)

    rows = asyncio.run(repository.get_recent_chat_messages(uuid4()))

    assert client.query.order_calls == [{"column": "created_at", "desc": True}]
    assert client.query.limit_value == 30
    assert [row["content"] for row in rows] == ["oldest", "middle", "latest"]
