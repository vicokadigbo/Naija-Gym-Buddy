from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

import httpx

from src.core.logger import get_logger, preview
from src.db.repository import SupabaseRepository


logger = get_logger(__name__)

_CACHE_TTL = timedelta(hours=1)
_SEARCH_CACHE: dict[str, tuple[datetime, dict[str, Any]]] = {}
_HIGH_CONFIDENCE_SCORE = 0.75
_MEDIUM_CONFIDENCE_SCORE = 0.45


class SearchProvider(Protocol):
    async def search(
        self,
        query: str,
        max_results: int,
        preferred_sources: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        ...


class TavilySearchProvider:
    def __init__(self, api_key: str | None, timeout_seconds: float = 10.0) -> None:
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    async def search(
        self,
        query: str,
        max_results: int,
        preferred_sources: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured.")

        search_query = _apply_preferred_sources(query, preferred_sources)
        payload = {
            "api_key": self.api_key,
            "query": search_query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post("https://api.tavily.com/search", json=payload)
            response.raise_for_status()
            data = response.json()

        results = data.get("results", [])
        if not isinstance(results, list):
            return []
        return [_normalize_provider_result(result) for result in results if isinstance(result, dict)]


class WebSearchTool:
    name = "web_search_tool"

    def __init__(self, repository: SupabaseRepository, provider: SearchProvider) -> None:
        self.repository = repository
        self.provider = provider

    async def run(
        self,
        customer_id: UUID,
        query: str,
        reason: str,
        freshness_required: bool,
        max_results: int | None = None,
        preferred_sources: list[str] | None = None,
        runtime_context: str = "",
    ) -> dict[str, Any]:
        clean_query = _clean_text(query)
        clean_reason = _clean_text(reason)
        result_limit = _max_results(max_results)
        cache_key = _cache_key(clean_query, preferred_sources)

        cached = _cached_result(cache_key)
        if cached:
            logger.info("web_search.cache_hit query=%s", preview(clean_query))
            await self._save_tool_call(
                customer_id=customer_id,
                query=clean_query,
                reason=clean_reason,
                freshness_required=freshness_required,
                max_results=result_limit,
                preferred_sources=preferred_sources,
                runtime_context=runtime_context,
                output_json=cached,
                status="success",
            )
            return cached

        try:
            logger.info("web_search.start query=%s max_results=%s", preview(clean_query), result_limit)
            provider_results = await self.provider.search(clean_query, result_limit, preferred_sources)
            normalized_results = _rank_results(
                [_normalize_provider_result(result) for result in provider_results if isinstance(result, dict)]
            )
            output = {
                "status": "success",
                "query": clean_query,
                "results": normalized_results[:result_limit],
                "source_quality": _source_quality_summary(normalized_results[:result_limit]),
                "error": None,
            }
            _SEARCH_CACHE[cache_key] = (datetime.now(UTC), output)
            await self._save_tool_call(
                customer_id=customer_id,
                query=clean_query,
                reason=clean_reason,
                freshness_required=freshness_required,
                max_results=result_limit,
                preferred_sources=preferred_sources,
                runtime_context=runtime_context,
                output_json=output,
                status="success",
            )
            logger.info("web_search.done query=%s results=%s", preview(clean_query), len(output["results"]))
            return output
        except Exception as exc:
            error = str(exc)[:300]
            output = {
                "status": "failed",
                "query": clean_query,
                "results": [],
                "source_quality": {"overall": "low", "notes": "Search failed; no sources were verified."},
                "error": error,
            }
            await self._save_tool_call(
                customer_id=customer_id,
                query=clean_query,
                reason=clean_reason,
                freshness_required=freshness_required,
                max_results=result_limit,
                preferred_sources=preferred_sources,
                runtime_context=runtime_context,
                output_json=output,
                status="failed",
                error_message=error,
            )
            logger.warning("web_search.failed query=%s error=%s", preview(clean_query), error)
            return output

    async def _save_tool_call(
        self,
        customer_id: UUID,
        query: str,
        reason: str,
        freshness_required: bool,
        max_results: int,
        preferred_sources: list[str] | None,
        runtime_context: str,
        output_json: dict[str, Any],
        status: str,
        error_message: str | None = None,
    ) -> None:
        await self.repository.save_tool_call(
            {
                "customer_id": str(customer_id),
                "tool_name": self.name,
                "input_json": {
                    "query": query,
                    "reason": reason,
                    "freshness_required": freshness_required,
                    "max_results": max_results,
                    "preferred_sources": preferred_sources or [],
                    "runtime_context": preview(runtime_context, 500),
                },
                "output_json": output_json,
                "status": status,
                "error_message": error_message,
            }
        )


def _normalize_provider_result(result: dict[str, Any]) -> dict[str, Any]:
    url = _clean_text(result.get("url"))
    title = _clean_text(result.get("title")) or url
    snippet = _clean_text(result.get("content") or result.get("snippet"))
    source = _source_from_url(url)
    provider_score = _normalize_score(result.get("score", result.get("provider_score")))
    quality, quality_reason = _confidence_from_score(provider_score)
    return {
        "title": title,
        "url": url,
        "snippet": snippet,
        "source": source,
        "provider_score": provider_score,
        "source_quality": quality,
        "source_quality_reason": quality_reason,
        "published_date": _clean_text(result.get("published_date") or result.get("publishedDate")) or None,
    }


def _clean_text(value: object) -> str:
    return " ".join(str(value or "").split())


def _source_from_url(url: str) -> str | None:
    if not url:
        return None
    without_scheme = url.split("://", 1)[-1]
    host = without_scheme.split("/", 1)[0]
    return host.removeprefix("www.") or None


def _normalize_score(value: object) -> float | None:
    try:
        score = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if score < 0:
        return 0.0
    if score > 1:
        return 1.0
    return round(score, 4)


def _confidence_from_score(score: float | None) -> tuple[str, str]:
    if score is None:
        return "unknown", "Tavily did not return a confidence score for this result."
    if score >= _HIGH_CONFIDENCE_SCORE:
        return "high", f"Tavily returned a high relevance score ({score:.2f})."
    if score >= _MEDIUM_CONFIDENCE_SCORE:
        return "medium", f"Tavily returned a moderate relevance score ({score:.2f})."
    return "low", f"Tavily returned a low relevance score ({score:.2f})."


def _rank_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        results,
        key=lambda result: (
            result.get("provider_score") is None,
            -(result.get("provider_score") or 0.0),
        ),
    )


def _source_quality_summary(results: list[dict[str, Any]]) -> dict[str, str]:
    if not results:
        return {"overall": "low", "notes": "No search results were returned."}

    scores = [result.get("provider_score") for result in results if isinstance(result.get("provider_score"), float)]
    if not scores:
        return {"overall": "unknown", "notes": "Tavily did not return confidence scores for these results."}

    top_score = max(scores)
    average_score = sum(scores) / len(scores)
    if top_score >= _HIGH_CONFIDENCE_SCORE and average_score >= _MEDIUM_CONFIDENCE_SCORE:
        return {"overall": "high", "notes": "Tavily returned strong relevance scores for the top results."}
    if top_score >= _MEDIUM_CONFIDENCE_SCORE:
        return {"overall": "medium", "notes": "Tavily returned usable relevance scores, but the answer should stay cautious."}
    return {"overall": "low", "notes": "Tavily returned low relevance scores; avoid sounding certain."}


def _max_results(value: int | None) -> int:
    if not isinstance(value, int):
        return 5
    return min(max(value, 1), 8)


def _cache_key(query: str, preferred_sources: list[str] | None) -> str:
    sources = ",".join(sorted(source.strip().lower() for source in preferred_sources or [] if source.strip()))
    return f"{query.lower()}|{sources}"


def _cached_result(cache_key: str) -> dict[str, Any] | None:
    cached = _SEARCH_CACHE.get(cache_key)
    if not cached:
        return None
    cached_at, result = cached
    if datetime.now(UTC) - cached_at > _CACHE_TTL:
        _SEARCH_CACHE.pop(cache_key, None)
        return None
    return result


def _apply_preferred_sources(query: str, preferred_sources: list[str] | None) -> str:
    sources = [_clean_domain(source) for source in preferred_sources or [] if _clean_domain(source)]
    if not sources:
        return query
    source_query = " OR ".join(f"site:{source}" for source in sources)
    return f"{query} {source_query}"


def _clean_domain(value: str) -> str | None:
    text = value.strip().lower()
    text = text.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    text = text.split("/", 1)[0]
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", text):
        return None
    return text
