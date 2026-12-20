"""Loopback FastAPI app. Static UI is served only when frontend/dist exists."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT
from app.routers.demo import router as demo_router
from app.routers.guards import router as guards_router
from app.routers.infra import router as infra_router
from app.routers.openclaw import router as openclaw_router
from app.routers.automations import router as automations_router
from app.routers.studio import router as studio_router

DIST = PROJECT_ROOT / "frontend" / "dist"


def create_app() -> FastAPI:
    app = FastAPI(title="pi5-command-center", version="0.4.0", docs_url="/api/docs")
    app.include_router(infra_router, prefix="/api/v1/infra", tags=["infra"])
    app.include_router(openclaw_router, prefix="/api/v1/openclaw", tags=["openclaw"])
    app.include_router(studio_router, prefix="/api/v1/studio", tags=["studio"])
    app.include_router(automations_router, prefix="/api/v1/automations", tags=["automations"])
    app.include_router(demo_router, prefix="/api/v1", tags=["demo"])
    app.include_router(guards_router, prefix="/api/v1", tags=["guards"])

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"ok": True, "version": "0.4.0"}

    @app.api_route(
        "/api/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
        include_in_schema=False,
    )
    def unknown_api(full_path: str) -> None:
        del full_path
        raise HTTPException(status_code=404, detail="not found")

    assets = DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    if (DIST / "index.html").is_file():

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(DIST / "index.html")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            dist_root = DIST.resolve()
            candidate = (DIST / full_path).resolve()
            try:
                candidate.relative_to(dist_root)
            except ValueError:
                raise HTTPException(status_code=404, detail="not found") from None
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(DIST / "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8080)
