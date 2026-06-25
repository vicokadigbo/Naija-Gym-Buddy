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


class FakeMemoryQuery:
    def __init__(self, client):
        self.client = client
        self.eq_calls = []

    def delete(self):
        self.client.operations.append({"op": "delete"})
        return self

    def insert(self, payload):
        self.client.operations.append({"op": "insert", "payload": payload})
        return self

    def eq(self, column, value):
        self.eq_calls.append({"column": column, "value": value})
        self.client.operations.append({"op": "eq", "column": column, "value": value})
        return self

    def execute(self):
        self.client.operations.append({"op": "execute"})
        return FakeResponse([])


class FakeMemoryClient:
    def __init__(self):
        self.operations = []

    def table(self, name):
        assert name == "user_memory"
        return FakeMemoryQuery(self)


class FakeFoodReferenceQuery:
    def __init__(self, data):
        self.data = data
        self.eq_calls = []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, column, value):
        self.eq_calls.append({"column": column, "value": value})
        return self

    def execute(self):
        return FakeResponse(self.data)


class FakeFoodReferenceClient:
    def __init__(self, data):
        self.query = FakeFoodReferenceQuery(data)

    def table(self, name):
        assert name == "food_reference_cache"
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


def test_replace_memory_deletes_existing_type_before_insert() -> None:
    client = FakeMemoryClient()
    repository = SupabaseRepository(client, memory_window_days=7)
    customer_id = uuid4()

    asyncio.run(repository.replace_memory(customer_id, "profile_note", "Updated profile: fitness_goal=build muscle", 5, ttl_days=3))

    assert client.operations[:4] == [
        {"op": "delete"},
        {"op": "eq", "column": "customer_id", "value": str(customer_id)},
        {"op": "eq", "column": "memory_type", "value": "profile_note"},
        {"op": "execute"},
    ]
    assert client.operations[4]["op"] == "insert"
    assert client.operations[4]["payload"]["memory_type"] == "profile_note"
    assert client.operations[4]["payload"]["importance"] == 5
    assert client.operations[4]["payload"]["summary"] == "Updated profile: fitness_goal=build muscle"


def test_get_food_references_fetches_nigerian_food_cache() -> None:
    data = [{"normalized_food_name": "eba", "calories_estimate": 200}]
    client = FakeFoodReferenceClient(data)
    repository = SupabaseRepository(client, memory_window_days=7)

    rows = asyncio.run(repository.get_food_references())

    assert rows == data
    assert client.query.eq_calls == [{"column": "country_context", "value": "Nigeria"}]
