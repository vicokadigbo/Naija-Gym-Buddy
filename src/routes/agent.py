from fastapi import APIRouter, Depends, HTTPException, status
from postgrest.exceptions import APIError

from src.core.config import Settings, get_settings
from src.db.dependencies import get_repository
from src.db.repository import SupabaseRepository
from src.schemas.agent_schema import AgentChatRequest, AgentChatResponse
from src.services.agent_service import AgentService


router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/chat", response_model=AgentChatResponse)
async def chat_with_agent(
    request: AgentChatRequest,
    repository: SupabaseRepository = Depends(get_repository),
    settings: Settings = Depends(get_settings),
) -> AgentChatResponse:
    service = AgentService(repository, settings)
    try:
        response = await service.chat(request.customer_id, request.message)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except APIError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Supabase request failed: {exc.message}",
        ) from exc

    return AgentChatResponse(
        customer_id=response.customer_id,
        reply=response.reply,
        intent=response.intent,
        tool_used=response.tool_used,
        needs_more_info=response.needs_more_info,
        missing_fields=response.missing_fields or [],
    )
