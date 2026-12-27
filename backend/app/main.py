from contextlib import asynccontextmanager
import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.agent import router as agent_router
from backend.app.api.auth import router as auth_router
from backend.app.api.commerce import router as commerce_router
from backend.app.config import BASE_DIR
from backend.app.db.database import Base, engine
from backend.app.simulator.lifecycle import run_lifecycle_loop
from mcp_server.server import mcp_router

FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    task = asyncio.create_task(run_lifecycle_loop(poll_interval_s=4.0))
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Twiggy Genie API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(agent_router)
app.include_router(mcp_router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    def serve_frontend():
        index_file = FRONTEND_DIR / "app" / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"message": "Twiggy Genie API is running. Frontend index.html not found."}
