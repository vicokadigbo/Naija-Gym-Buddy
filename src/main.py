from fastapi import FastAPI

from src.routes.agent import router as agent_router
from src.routes.health import router as health_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Naija Gym Buddy API",
        description="Backend MVP for a Nigerian-aware AI fitness assistant.",
        version="0.1.0",
    )
    app.include_router(health_router)
    app.include_router(agent_router)
    return app


app = create_app()
