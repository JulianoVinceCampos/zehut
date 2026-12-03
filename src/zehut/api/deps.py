"""Dependencias comuns das rotas: banco, runtime, sessao autenticada."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..runtime import Runtime
from ..services import auth
from ..services.guard import Guard, Principal

COOKIE = "zehut_sessao"


def get_rt(request: Request) -> Runtime:
    rt: Runtime = request.app.state.rt
    return rt


def get_guard(request: Request) -> Guard:
    guard: Guard = request.app.state.guard
    return guard


def get_db(request: Request) -> Iterator[Session]:
    db = get_rt(request).db.session()
    try:
        yield db
    finally:
        db.close()


def client_ip(request: Request) -> str:
    rt = get_rt(request)
    if rt.settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "0.0.0.0")[:64]  # noqa: S104


def current(request: Request, db: Session = Depends(get_db)) -> Principal:
    principal = auth.resolve(get_rt(request), db, request.cookies.get(COOKIE))
    if principal is None:
        raise HTTPException(status_code=401, detail="sessão inexistente ou expirada")
    return principal
