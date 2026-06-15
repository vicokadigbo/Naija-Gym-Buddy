import asyncio
from uuid import uuid4

from src.tools.web_search_tool import WebSearchTool, _normalize_provider_result


class FakeRepository:
    def __init__(self) -> None:
        self.tool_calls: list[dict] = []

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)


class FakeSearchProvider:
    async def search(self, query: str, max_results: int, preferred_sources: list[str] | None = None) -> list[dict]:
        return [
            {
                "title": "Creatine safety overview",
                "url": "https://example.org/creatine",
                "content": "Creatine is widely studied for strength training.",
                "published_date": "2025-01-02",
            }
        ]


class FailingSearchProvider:
    async def search(self, query: str, max_results: int, preferred_sources: list[str] | None = None) -> list[dict]:
        raise RuntimeError("provider unavailable")


def test_web_search_tool_returns_normalized_success_result() -> None:
    repository = FakeRepository()
    tool = WebSearchTool(repository, FakeSearchProvider())  # type: ignore[arg-type]

    result = asyncio.run(
        tool.run(
            customer_id=uuid4(),
            query="creatine safety muscle gain",
            reason="supplement question",
            freshness_required=True,
            runtime_context="User is bulking.",
        )
    )

    assert result["status"] == "success"
    assert result["query"] == "creatine safety muscle gain"
    assert result["results"] == [
        {
            "title": "Creatine safety overview",
            "url": "https://example.org/creatine",
            "snippet": "Creatine is widely studied for strength training.",
            "source": "example.org",
            "published_date": "2025-01-02",
        }
    ]
    assert repository.tool_calls[0]["status"] == "success"
    assert repository.tool_calls[0]["input_json"]["runtime_context"] == "User is bulking."


def test_web_search_tool_returns_failed_result_without_raising() -> None:
    repository = FakeRepository()
    tool = WebSearchTool(repository, FailingSearchProvider())  # type: ignore[arg-type]

    result = asyncio.run(
        tool.run(
            customer_id=uuid4(),
            query="gyms near lekki",
            reason="location-specific search",
            freshness_required=True,
        )
    )

    assert result["status"] == "failed"
    assert result["results"] == []
    assert "provider unavailable" in result["error"]
    assert repository.tool_calls[0]["status"] == "failed"


def test_provider_result_normalization_handles_missing_optional_fields() -> None:
    result = _normalize_provider_result({"url": "https://www.example.com/page", "snippet": "Short result"})

    assert result == {
        "title": "https://www.example.com/page",
        "url": "https://www.example.com/page",
        "snippet": "Short result",
        "source": "example.com",
        "published_date": None,
    }
