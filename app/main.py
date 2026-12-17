"""CoDesk — web system for booking coworking spaces with workplace management."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app import models  # noqa: F401 - register models
from app.api import router
from app.db import Base, engine

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="CoDesk API", version="0.1.0", lifespan=lifespan)
app.include_router(router)


@app.get("/health", tags=["service"])
def health():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")
