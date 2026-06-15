from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

import httpx

from src.core.logger import get_logger, preview
from src.db.repository import SupabaseRepository


logger = get_logger(__name__)

_CACHE_TTL = timedelta(hours=1)
_SEARCH_CACHE: dict[str, tuple[datetime, dict[str, Any]]] = {}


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
            normalized_results = [
                _normalize_provider_result(result) for result in provider_results if isinstance(result, dict)
            ]
            output = {
                "status": "success",
                "query": clean_query,
                "results": normalized_results[:result_limit],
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
            output = {"status": "failed", "query": clean_query, "results": [], "error": error}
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


def _normalize_provider_result(result: dict[str, Any]) -> dict[str, str | None]:
    url = _clean_text(result.get("url"))
    title = _clean_text(result.get("title")) or url
    snippet = _clean_text(result.get("content") or result.get("snippet"))
    return {
        "title": title,
        "url": url,
        "snippet": snippet,
        "source": _source_from_url(url),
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
    sources = [source.strip() for source in preferred_sources or [] if source.strip()]
    if not sources:
        return query
    source_query = " OR ".join(f"site:{source}" for source in sources)
    return f"{query} {source_query}"
