"""Rotas de administracao: politicas, simulador, trilha, ciclo de vida e
restauracao da demonstracao."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..audit import to_dict
from ..models import AuditEvent, Department, Identity
from ..services import jml, policies
from ..services.guard import Guard, Principal
from .deps import current, get_db, get_guard, get_rt

router = APIRouter(prefix="/api")


class PolicyIn(BaseModel):
    texto: str = Field(max_length=60_000)
    nota: str = Field(default="", max_length=300)


class EvaluateIn(BaseModel):
    principal: str = Field(max_length=64)
    acao: str = Field(max_length=64)
    recurso_tipo: Literal["Console", "Aplicacao", "AlvoPrivilegiado"]
    recurso_id: str = Field(default="zehut", max_length=64)
    contexto: dict[str, Any] = Field(default_factory=dict)


class JoinerIn(BaseModel):
    nome: str = Field(max_length=120)
    departamento: str = Field(max_length=64)
    cargo: str = Field(max_length=120)
    gestor: str | None = Field(default=None, max_length=64)
    vinculo: Literal["empregado", "prestador"] = "empregado"
    fim_contrato: date | None = None
    nivel_acesso: int = 2
    local: str = Field(default="", max_length=80)
    criar_login: bool = True


class MoverIn(BaseModel):
    departamento: str = Field(max_length=64)
    cargo: str = Field(default="", max_length=120)
    gestor: str | None = Field(default=None, max_length=64)


class LeaverIn(BaseModel):
    motivo: str = Field(default="desligamento", max_length=300)


# ---- politicas ---------------------------------------------------------------


@router.get("/policies")
def list_policies(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    rt = get_rt(request)
    return {
        "modulos": policies.modules(rt, db),
        "esquema": rt.engine.schema_text,
        "pode_editar": guard.can(db, p, "gerenciar_politicas"),
    }


@router.post("/policies/{module_id}/validate")
def validate_policy(
    module_id: str,
    body: PolicyIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
) -> dict[str, Any]:
    errors = policies.validate(get_rt(request), db, module_id, body.texto)
    return {"valida": not errors, "erros": errors}


@router.put("/policies/{module_id}")
def save_policy(
    module_id: str,
    body: PolicyIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return policies.save(get_rt(request), db, guard, p, module_id, body.texto, body.nota)


@router.get("/policies/{module_id}/history")
def policy_history(
    module_id: str, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> list[dict[str, Any]]:
    return policies.history(db, module_id)


@router.post("/policies/restore")
def restore_policies(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, int]:
    return {"modulos_restaurados": policies.restore_defaults(get_rt(request), db, guard, p)}


@router.get("/authz/options")
def authz_options(db: Session = Depends(get_db), p: Principal = Depends(current)) -> dict[str, Any]:
    return policies.options(db)


@router.post("/authz/evaluate")
def evaluate(
    body: EvaluateIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return policies.evaluate(
        get_rt(request),
        db,
        guard,
        p,
        body.principal,
        body.acao,
        body.recurso_tipo,
        body.recurso_id,
        body.contexto,
    )


@router.get("/authz/matrix")
def matrix(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "ver_identidades", quiet=True)
    return policies.matrix(get_rt(request), db)


# ---- trilha de auditoria ------------------------------------------------------


@router.get("/audit")
def audit(
    categoria: str = "",
    q: str = "",
    antes: int | None = None,
    limite: int = 100,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    full = guard.can(db, p, "ver_auditoria")
    query = select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(max(1, min(limite, 500)))
    if not full:
        query = query.where(AuditEvent.actor == p.id)
    if categoria:
        query = query.where(AuditEvent.category == categoria)
    if antes:
        query = query.where(AuditEvent.seq < antes)
    if q.strip():
        term = f"%{q.strip()}%"
        query = query.where(
            or_(AuditEvent.message.like(term), AuditEvent.actor.like(term), AuditEvent.target.like(term))
        )
    return {
        "escopo": "completa" if full else "somente seus eventos",
        "eventos": [to_dict(e) for e in db.scalars(query)],
    }


@router.get("/audit/verify")
def verify(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "ver_auditoria")
    return get_rt(request).audit.verify(db)


@router.get("/audit/export")
def export(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> StreamingResponse:
    guard.require(db, p, "ver_auditoria")
    rows = [to_dict(e) for e in db.scalars(select(AuditEvent).order_by(AuditEvent.seq))]
    get_rt(request).record(
        db,
        actor=p.id,
        action="auditoria.exportada",
        category="auditoria",
        message=f"{p.identity.name} exportou a trilha ({len(rows)} eventos)",
    )

    def lines() -> Iterator[str]:
        for row in rows:
            yield json.dumps(row, ensure_ascii=False) + "\n"

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="zehut-auditoria.jsonl"'},
    )


# ---- ciclo de vida -------------------------------------------------------------


@router.get("/jml/options")
def jml_options(db: Session = Depends(get_db), p: Principal = Depends(current)) -> dict[str, Any]:
    return {
        "departamentos": [
            {"id": d.id, "nome": d.name} for d in db.scalars(select(Department).order_by(Department.name))
        ],
        "gestores": [
            {"id": i.id, "nome": i.name, "departamento": i.department_id}
            for i in db.scalars(select(Identity).where(Identity.status == "ativo").order_by(Identity.name))
        ],
    }


@router.post("/jml/joiner")
def joiner(
    body: JoinerIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return jml.joiner(
        get_rt(request),
        db,
        guard,
        p,
        name=body.nome,
        department=body.departamento,
        title=body.cargo,
        manager=body.gestor,
        employment=body.vinculo,
        contract_end=body.fim_contrato,
        clearance=body.nivel_acesso,
        location=body.local,
        create_login=body.criar_login,
    )


@router.post("/jml/{identity_id}/mover")
def mover(
    identity_id: str,
    body: MoverIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return jml.mover(
        get_rt(request),
        db,
        guard,
        p,
        identity_id,
        department=body.departamento,
        title=body.cargo,
        manager=body.gestor,
    )


@router.post("/jml/{identity_id}/leaver")
def leaver(
    identity_id: str,
    body: LeaverIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    return jml.leaver(get_rt(request), db, guard, p, identity_id, body.motivo)


@router.post("/admin/reset")
def reset(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "restaurar_demo")
    db.close()
    return get_rt(request).reset(p.id, f"restaurada por {p.identity.name}")
