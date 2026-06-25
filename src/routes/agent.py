import json

from fastapi import APIRouter, Depends, HTTPException, status
from httpx import RequestError
from postgrest.exceptions import APIError
from starlette.responses import StreamingResponse

from src.core.config import Settings, get_settings
from src.core.logger import get_logger, preview
from src.db.dependencies import get_repository
from src.db.repository import SupabaseRepository
from src.schemas.agent_schema import AgentChatRequest, AgentChatResponse
from src.services.agent_service import AgentService


router = APIRouter(prefix="/agent", tags=["agent"])
logger = get_logger(__name__)


@router.post("/chat", response_model=AgentChatResponse)
async def chat_with_agent(
    request: AgentChatRequest,
    repository: SupabaseRepository = Depends(get_repository),
    settings: Settings = Depends(get_settings),
) -> AgentChatResponse:
    service = AgentService(repository, settings)
    logger.info(
        "route.agent.chat.start customer_id=%s message=%s",
        request.customer_id or "new_customer",
        preview(request.message),
    )
    try:
        response = await service.chat(request.customer_id, request.message)
    except ValueError as exc:
        logger.warning("route.agent.chat.not_found customer_id=%s error=%s", request.customer_id, exc)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        logger.warning("route.agent.chat.runtime_error customer_id=%s error=%s", request.customer_id, exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except APIError as exc:
        logger.warning("route.agent.chat.supabase_error customer_id=%s error=%s", request.customer_id, exc.message)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Supabase request failed: {exc.message}",
        ) from exc
    except RequestError as exc:
        logger.warning("route.agent.chat.supabase_network_error customer_id=%s error=%s", request.customer_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase network request failed. Check SUPABASE_URL and your internet connection.",
        ) from exc

    logger.info(
        "route.agent.chat.done customer_id=%s intent=%s tool_used=%s needs_more_info=%s",
        response.customer_id,
        response.intent,
        response.tool_used,
        response.needs_more_info,
    )
    return AgentChatResponse(
        customer_id=response.customer_id,
        reply=response.reply,
        intent=response.intent,
        tool_used=response.tool_used,
        needs_more_info=response.needs_more_info,
        missing_fields=response.missing_fields or [],
    )


@router.post("/chat/stream")
async def stream_chat_with_agent(
    request: AgentChatRequest,
    repository: SupabaseRepository = Depends(get_repository),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    service = AgentService(repository, settings)
    logger.info(
        "route.agent.chat_stream.start customer_id=%s message=%s",
        request.customer_id or "new_customer",
        preview(request.message),
    )

    async def event_stream():
        try:
            async for event in service.chat_stream(request.customer_id, request.message):
                yield json.dumps(event, ensure_ascii=False, default=str) + "\n"
        except ValueError as exc:
            logger.warning("route.agent.chat_stream.not_found customer_id=%s error=%s", request.customer_id, exc)
            yield _stream_error_event(str(exc), status.HTTP_404_NOT_FOUND)
        except APIError as exc:
            logger.warning("route.agent.chat_stream.supabase_error customer_id=%s error=%s", request.customer_id, exc.message)
            yield _stream_error_event(f"Supabase request failed: {exc.message}", status.HTTP_503_SERVICE_UNAVAILABLE)
        except RequestError as exc:
            logger.warning("route.agent.chat_stream.network_error customer_id=%s error=%s", request.customer_id, exc)
            yield _stream_error_event(
                "Network request failed. Check SUPABASE_URL, API keys, and your internet connection.",
                status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except RuntimeError as exc:
            logger.warning("route.agent.chat_stream.runtime_error customer_id=%s error=%s", request.customer_id, exc)
            yield _stream_error_event(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE)

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


def _stream_error_event(detail: str, status_code: int) -> str:
    return json.dumps(
        {
            "event": "error",
            "detail": detail,
            "status_code": status_code,
        },
        ensure_ascii=False,
    ) + "\n"
