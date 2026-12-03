"""Rotas de acesso privilegiado."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..services import pam
from ..services.guard import Guard, Principal
from .deps import current, get_db, get_guard, get_rt

router = APIRouter(prefix="/api/pam")


class ElevationIn(BaseModel):
    alvo: str = Field(max_length=64)
    nivel: Literal["leitura", "admin"]
    minutos: int
    justificativa: str = Field(max_length=1000)
    chamado: str | None = Field(default=None, max_length=40)


class DecisionIn(BaseModel):
    aprovar: bool
    observacao: str = Field(default="", max_length=500)


class BreakGlassIn(BaseModel):
    alvo: str = Field(max_length=64)
    justificativa: str = Field(max_length=1000)


class InputIn(BaseModel):
    entrada: str = Field(max_length=2000)


class ReasonIn(BaseModel):
    motivo: str = Field(default="", max_length=300)


class NoteIn(BaseModel):
    observacao: str = Field(default="", max_length=400)


def _privileged(db: Session, guard: Guard, p: Principal) -> bool:
    return guard.can(db, p, "monitorar_sessoes")


@router.get("/targets")
def targets(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> list[dict[str, Any]]:
    return pam.targets(get_rt(request), db, guard, p)


@router.get("/elevations")
def elevations(
    db: Session = Depends(get_db), p: Principal = Depends(current), guard: Guard = Depends(get_guard)
) -> list[dict[str, Any]]:
    return pam.elevations(db, p, _privileged(db, guard, p))


@router.post("/elevations")
def request_elevation(
    body: ElevationIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    el = pam.request_elevation(
        get_rt(request), db, guard, p, body.alvo, body.nivel, body.minutos, body.justificativa, body.chamado
    )
    return {"id": el.id, "situacao": el.status, "autoaprovada": el.auto_approved}


@router.post("/elevations/{elevation_id}/decision")
def decide(
    elevation_id: int,
    body: DecisionIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    el = pam.decide_elevation(get_rt(request), db, guard, p, elevation_id, body.aprovar, body.observacao)
    return {"id": el.id, "situacao": el.status}


@router.post("/elevations/{elevation_id}/end")
def end(
    elevation_id: int,
    body: ReasonIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    el = pam.end_elevation(get_rt(request), db, guard, p, elevation_id, body.motivo)
    return {"id": el.id, "situacao": el.status}


@router.post("/break-glass")
def break_glass(
    body: BreakGlassIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    el = pam.break_glass(get_rt(request), db, guard, p, body.alvo, body.justificativa)
    return {"id": el.id, "situacao": el.status}


@router.post("/break-glass/{elevation_id}/review")
def review_break_glass(
    elevation_id: int,
    body: NoteIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    el = pam.acknowledge_break_glass(get_rt(request), db, guard, p, elevation_id, body.observacao)
    return {"id": el.id, "observacao": el.decision_note}


@router.get("/sessions")
def sessions(
    db: Session = Depends(get_db), p: Principal = Depends(current), guard: Guard = Depends(get_guard)
) -> list[dict[str, Any]]:
    return pam.sessions(db, p, _privileged(db, guard, p))


@router.post("/elevations/{elevation_id}/connect")
def connect(
    elevation_id: int,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return pam.start_session(get_rt(request), db, guard, p, elevation_id)


@router.post("/sessions/{session_id}/input")
def send_input(
    session_id: str,
    body: InputIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
) -> dict[str, Any]:
    return pam.session_input(get_rt(request), db, p, session_id, body.entrada)


@router.post("/sessions/{session_id}/close")
def close(
    session_id: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, bool]:
    pam.close_session(get_rt(request), db, p, session_id)
    return {"ok": True}


@router.post("/sessions/{session_id}/terminate")
def terminate(
    session_id: str,
    body: ReasonIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, bool]:
    pam.terminate_session(get_rt(request), db, guard, p, session_id, body.motivo)
    return {"ok": True}


@router.get("/sessions/{session_id}/recording")
def recording(
    session_id: str,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return pam.recording(db, p, _privileged(db, guard, p), session_id)


@router.get("/vault")
def vault(db: Session = Depends(get_db), p: Principal = Depends(current)) -> list[dict[str, Any]]:
    return pam.vault(db)


@router.post("/vault/{secret_id}/checkout")
def checkout(
    secret_id: str,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return pam.checkout(get_rt(request), db, guard, p, secret_id)


@router.post("/vault/{secret_id}/checkin")
def checkin(
    secret_id: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, bool]:
    pam.checkin(get_rt(request), db, p, secret_id)
    return {"ok": True}


@router.post("/vault/{secret_id}/rotate")
def rotate(
    secret_id: str,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, bool]:
    pam.rotate_now(get_rt(request), db, guard, p, secret_id)
    return {"ok": True}
