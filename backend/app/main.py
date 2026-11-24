"""RainPool API.

Hard rule: AI predicts and explains; objective policy rules decide payouts.
Demo only. Real deployment requires licensed insurer partners.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from .config import Settings, load_settings
from .db import init_db, make_engine
from .routers import demo, farms, ingest, risk
from .seed import seed
from .services.weather import Fetcher, WeatherService

LEGAL_NOTICE = "Demo only. Real deployment requires licensed insurer partners."


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    weather_fetch: Fetcher | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    engine = engine or make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(engine)
        seed(engine, settings)
        yield

    app = FastAPI(title="RainPool API", version="0.1.0", description=LEGAL_NOTICE, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.weather = WeatherService(fetch=weather_fetch)
    app.state.demo = {"name": "normal", "speed": 1.0}
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok", "demo_mode": settings.demo_mode, "notice": LEGAL_NOTICE}

    app.include_router(ingest.router)
    app.include_router(farms.router)
    app.include_router(risk.router)
    app.include_router(demo.router)
    return app


app = create_app()
