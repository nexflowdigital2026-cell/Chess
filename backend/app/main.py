"""FastAPI εφαρμογή. Το PWA μιλάει μόνο με αυτό το API."""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .engine import api_engine
from .routers import account, games, play, train

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    yield
    api_engine().close()


app = FastAPI(title="Chess Coach", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.include_router(account.router)
app.include_router(games.router)
app.include_router(train.router)
app.include_router(play.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# Προαιρετικά: σερβίρισμα του build του frontend απευθείας από το API (χωρίς nginx)
STATIC_DIR = os.environ.get("STATIC_DIR")
if STATIC_DIR and os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        full = os.path.join(STATIC_DIR, path)
        if path and os.path.isfile(full):
            return FileResponse(full)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))
