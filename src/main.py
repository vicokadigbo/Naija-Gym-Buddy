from fastapi import FastAPI

from src.core.logger import configure_logging, get_logger
from src.routes.agent import router as agent_router
from src.routes.health import router as health_router


logger = get_logger(__name__)


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Naija Gym Buddy API",
        description="Backend MVP for a Nigerian-aware AI fitness assistant.",
        version="0.1.0",
    )
    app.include_router(health_router)
    app.include_router(agent_router)
    logger.info("app.created title=%s version=%s", app.title, app.version)
    return app


app = create_app()
