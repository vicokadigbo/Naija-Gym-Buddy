import asyncio
from uuid import uuid4

from src.tools.web_search_tool import WebSearchTool, _apply_preferred_sources, _normalize_provider_result


class FakeRepository:
    def __init__(self) -> None:
        self.tool_calls: list[dict] = []

    async def save_tool_call(self, payload: dict) -> None:
        self.tool_calls.append(payload)


class FakeSearchProvider:
    async def search(self, query: str, max_results: int, preferred_sources: list[str] | None = None) -> list[dict]:
        return [
            {
                "title": "Instagram supplement promo",
                "url": "https://www.instagram.com/p/example",
                "content": "Big claims from a social post.",
                "score": 0.32,
            },
            {
                "title": "Creatine safety overview",
                "url": "https://examine.com/supplements/creatine/",
                "content": "Creatine is widely studied for strength training.",
                "published_date": "2025-01-02",
                "score": 0.91,
            },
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
    assert result["source_quality"]["overall"] == "high"
    assert result["results"][0]["source"] == "examine.com"
    assert result["results"][0]["provider_score"] == 0.91
    assert result["results"][0]["source_quality"] == "high"
    assert result["results"][1]["source"] == "instagram.com"
    assert result["results"][1]["provider_score"] == 0.32
    assert result["results"][1]["source_quality"] == "low"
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
        "provider_score": None,
        "source_quality": "unknown",
        "source_quality_reason": "Tavily did not return a confidence score for this result.",
        "published_date": None,
    }


def test_preferred_sources_only_adds_valid_domain_filters() -> None:
    query = _apply_preferred_sources(
        "whey protein price Nigeria",
        ["official product page", "nutrition database", "optimumnutrition.com"],
    )

    assert query == "whey protein price Nigeria site:optimumnutrition.com"
