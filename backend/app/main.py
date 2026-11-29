"""RainPool API.

Hard rule: AI predicts and explains; objective policy rules decide payouts.
Demo only. Real deployment requires licensed insurer partners.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from .config import Settings, load_settings
from .db import init_db, make_engine
from .routers import demo, events, farms, ingest, payouts, policies, risk
from .seed import seed
from .services.chain import ChainClient
from .services.monitor import run_all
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
        scheduler = None
        if settings.run_scheduler:
            from apscheduler.schedulers.background import BackgroundScheduler

            scheduler = BackgroundScheduler()
            scheduler.add_job(
                run_all, "interval", seconds=5 if settings.demo_mode else 60,
                args=[engine, settings, lambda: app.state.demo, app.state.weather],
                max_instances=1, coalesce=True,
            )
            scheduler.start()
        yield
        if scheduler:
            scheduler.shutdown(wait=False)

    app = FastAPI(title="RainPool API", version="0.1.0", description=LEGAL_NOTICE, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.weather = WeatherService(fetch=weather_fetch)
    app.state.chain = ChainClient.from_settings(settings)  # None -> simulated payouts
    app.state.clock = time.time  # monitor clock; tests replace it to replay simulated time
    # Demo time compression: 60 = one simulated minute per real second.
    app.state.demo = {"name": "normal", "speed": 60.0}
    app.add_middleware(
        CORSMiddleware,
        # Vite dev/preview, and the Capacitor Android app's WebView origins.
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173",
                       "http://localhost", "https://localhost", "capacitor://localhost"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        chain = app.state.chain
        return {"status": "ok", "demo_mode": settings.demo_mode, "notice": LEGAL_NOTICE,
                "payouts": "onchain" if chain else "simulated"}

    @app.get("/chain", tags=["meta"])
    def chain_status() -> dict:
        chain = app.state.chain
        if chain is None:
            return {"mode": "simulated",
                    "detail": "Set ORACLE_PRIVATE_KEY and deploy the contract to pay on-chain."}
        return chain.status()

    app.include_router(ingest.router)
    app.include_router(farms.router)
    app.include_router(risk.router)
    app.include_router(events.router)
    app.include_router(payouts.router)
    app.include_router(policies.router)
    app.include_router(demo.router)
    return app


app = create_app()
