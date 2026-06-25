import asyncio
from uuid import uuid4

from fastapi import HTTPException
from httpx import ConnectError

from src.core.config import Settings
from src.routes.agent import chat_with_agent, stream_chat_with_agent
from src.schemas.agent_schema import AgentChatRequest


class FailingRepository:
    async def get_customer_context(self, _customer_id):
        raise ConnectError("[Errno 8] nodename nor servname provided, or not known")


def test_chat_route_returns_503_for_supabase_network_failure() -> None:
    request = AgentChatRequest(customer_id=uuid4(), message="hello")

    try:
        asyncio.run(
            chat_with_agent(
                request=request,
                repository=FailingRepository(),  # type: ignore[arg-type]
                settings=Settings(),
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 503
        assert exc.detail == "Supabase network request failed. Check SUPABASE_URL and your internet connection."
    else:
        raise AssertionError("Expected HTTPException for Supabase network failure")


def test_stream_chat_route_yields_error_event_for_supabase_network_failure() -> None:
    request = AgentChatRequest(customer_id=uuid4(), message="hello")

    async def run_stream() -> str:
        response = await stream_chat_with_agent(
            request=request,
            repository=FailingRepository(),  # type: ignore[arg-type]
            settings=Settings(),
        )
        chunks = []
        async for chunk in response.body_iterator:
            chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)
        return "".join(chunks)

    body = asyncio.run(run_stream())

    assert '"event": "error"' in body
    assert "Network request failed" in body
