from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import engine
from app.auth import router as auth_router
from app.auth import account_router
from app.workflows import router as workflow_router


settings = get_settings()

app = FastAPI(
    title="WorkspaceAgent API",
    description="Secure agentic workspace automation",
    version="0.1.0",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
    openapi_url=(
        "/openapi.json"
        if settings.environment != "production"
        else None
    ),
)
app.include_router(auth_router)
app.include_router(account_router)
app.include_router(workflow_router)

@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/ready")
def readiness():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        )

    return {"status": "ready"}

# Serve the compiled frontend in production.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if settings.environment == "production":
    if not (FRONTEND_DIR / "index.html").is_file():
        raise RuntimeError("Production frontend build is missing")

    app.mount(
        "/assets",
        StaticFiles(directory=FRONTEND_DIR / "assets"),
        name="frontend-assets",
    )

    @app.get("/", include_in_schema=False)
    def frontend_home():
        return FileResponse(
            FRONTEND_DIR / "index.html",
            headers={"Cache-Control": "no-cache"},
        )
