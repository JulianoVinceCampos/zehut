"""Fabrica da aplicacao: API + console web na mesma origem."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..authz import PolicyError
from ..config import PACKAGE_DIR, Settings, load_settings
from ..runtime import Runtime
from ..seed import SeedError
from ..services import ServiceError, maintenance
from ..services.guard import Denied, Guard
from . import routes_admin, routes_core, routes_iga, routes_pam
from .middleware import SecurityMiddleware

log = logging.getLogger("zehut")
WEB_DIR = PACKAGE_DIR / "web"
TICK_SECONDS = 5


def _asset_version(web_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(web_dir.rglob("*")):
        if path.is_file() and path.suffix in {".js", ".css", ".html", ".svg", ".webmanifest"}:
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


async def _ticker(rt: Runtime) -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            await asyncio.to_thread(maintenance.run, rt)
        except Exception:  # a manutencao nunca derruba o servidor
            log.exception("falha na manutencao periodica")


def create_app(settings: Settings | None = None, *, start_ticker: bool = True) -> FastAPI:
    settings = settings or load_settings()
    rt = Runtime(settings)
    version = _asset_version(WEB_DIR)
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8").replace("{{v}}", version)
    sw_js = (WEB_DIR / "sw.js").read_text(encoding="utf-8").replace("{{v}}", version)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        result = await asyncio.to_thread(rt.bootstrap)
        log.info("zehut %s no ar (%s)", __version__, result)
        task = asyncio.create_task(_ticker(rt)) if start_ticker else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            rt.sandbox.close_all()

    app = FastAPI(
        title="zehut",
        version=__version__,
        description="IAM, IGA e PAM de ponta a ponta, com políticas Cedar e feed ao vivo.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.rt = rt
    app.state.guard = Guard(rt)
    app.add_middleware(SecurityMiddleware, secure=settings.secure_cookies)

    @app.exception_handler(Denied)
    async def _denied(_request: Request, exc: Denied) -> JSONResponse:
        return JSONResponse(
            {"erro": exc.message, "mfa_necessario": exc.mfa_required, "decisao": exc.decision.as_dict()},
            status_code=403,
        )

    @app.exception_handler(ServiceError)
    async def _service(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse({"erro": str(exc)}, status_code=exc.status)

    @app.exception_handler(PolicyError)
    async def _policy(_request: Request, exc: PolicyError) -> JSONResponse:
        return JSONResponse({"erro": "política inválida", "erros": exc.errors}, status_code=400)

    @app.exception_handler(SeedError)
    async def _seed(_request: Request, exc: SeedError) -> JSONResponse:
        return JSONResponse({"erro": "dados padrão inválidos", "erros": exc.errors}, status_code=400)

    @app.exception_handler(HTTPException)
    async def _http(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"erro": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
        return JSONResponse({"erro": "dados inválidos", "erros": problems}, status_code=422)

    for router in (routes_core.router, routes_iga.router, routes_pam.router, routes_admin.router):
        app.include_router(router)

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(index_html, headers={"Cache-Control": "no-cache"})

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        return Response(sw_js, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(WEB_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(WEB_DIR / "static" / "icone.svg", media_type="image/svg+xml")

    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
    return app
