from fastapi import APIRouter, Depends, HTTPException, status
from httpx import RequestError
from postgrest.exceptions import APIError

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
