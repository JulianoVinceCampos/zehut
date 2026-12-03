"""Rotas de governanca: catalogo, pedidos, aprovacoes, campanhas, SoD e contas."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..models import Assignment
from ..services import NotFound, iga, pam
from ..services.guard import Guard, Principal
from .deps import current, get_db, get_guard, get_rt

router = APIRouter(prefix="/api")


class RequestIn(BaseModel):
    tipo: Literal["papel", "direito"]
    id: str = Field(max_length=130)
    justificativa: str = Field(max_length=1000)
    duracao_dias: int | None = None


class DecisionIn(BaseModel):
    aprovar: bool
    comentario: str = Field(default="", max_length=500)


class CampaignIn(BaseModel):
    nome: str = Field(max_length=160)
    escopo: Literal["privilegiados", "departamento", "aplicacao", "todos"]
    valor: str | None = Field(default=None, max_length=64)
    prazo_dias: int = 14


class ReviewIn(BaseModel):
    decisao: Literal["manter", "revogar"]
    comentario: str = Field(default="", max_length=500)


class ReasonIn(BaseModel):
    motivo: str = Field(default="", max_length=300)


@router.get("/catalog")
def get_catalog(
    db: Session = Depends(get_db), p: Principal = Depends(current), guard: Guard = Depends(get_guard)
) -> list[dict[str, Any]]:
    guard.require(db, p, "ver_catalogo", quiet=True)
    access = guard.access(db, p)
    items = iga.catalog(db)
    for item in items:
        held = {d["id"] for d in item["direitos"]}
        item["ja_possui"] = (item["tipo"] == "papel" and item["id"] in access.roles) or (
            bool(held) and held <= set(access.entitlements)
        )
    return items


@router.get("/requests/preview")
def preview(
    tipo: str, id: str, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, Any]:
    return iga.preview(db, p, tipo, id)


@router.post("/requests")
def create_request(
    body: RequestIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    created = iga.create_request(
        get_rt(request), db, guard, p, body.tipo, body.id, body.justificativa, body.duracao_dias
    )
    return iga.request_dict(db, created)


@router.get("/requests")
def my_requests(db: Session = Depends(get_db), p: Principal = Depends(current)) -> list[dict[str, Any]]:
    return iga.my_requests(db, p.id)


@router.post("/requests/{request_id}/cancel")
def cancel_request(
    request_id: int, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, Any]:
    return iga.request_dict(db, iga.cancel(get_rt(request), db, p, request_id))


@router.get("/approvals")
def approvals(db: Session = Depends(get_db), p: Principal = Depends(current)) -> dict[str, Any]:
    return {"acessos": iga.pending_for(db, p.id), "elevacoes": pam.pending_elevations_for(db, p.id)}


@router.post("/approvals/{approval_id}")
def decide(
    approval_id: int,
    body: DecisionIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    result = iga.decide(get_rt(request), db, guard, p, approval_id, body.aprovar, body.comentario)
    return iga.request_dict(db, result)


@router.get("/campaigns")
def campaigns(db: Session = Depends(get_db), p: Principal = Depends(current)) -> list[dict[str, Any]]:
    return iga.campaigns(db)


@router.post("/campaigns")
def create_campaign(
    body: CampaignIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    campaign = iga.create_campaign(
        get_rt(request), db, guard, p, body.nome, body.escopo, body.valor, body.prazo_dias
    )
    return {"id": campaign.id}


@router.get("/campaigns/{campaign_id}/items")
def campaign_items(
    campaign_id: int,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> list[dict[str, Any]]:
    items = iga.campaign_items(db, campaign_id=campaign_id)
    if guard.can(db, p, "gerenciar_campanhas") or guard.can(db, p, "ver_auditoria"):
        return items
    return [i for i in items if i["revisor"] == p.id]


@router.post("/campaigns/{campaign_id}/close")
def close_campaign(
    campaign_id: int,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    campaign = iga.close_campaign(get_rt(request), db, guard, p, campaign_id)
    return {"id": campaign.id, "situacao": campaign.status}


@router.get("/reviews")
def my_reviews(db: Session = Depends(get_db), p: Principal = Depends(current)) -> list[dict[str, Any]]:
    return iga.campaign_items(db, reviewer=p.id, only_pending=True)


@router.post("/reviews/{item_id}")
def review(
    item_id: int,
    body: ReviewIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    item = iga.review(get_rt(request), db, guard, p, item_id, body.decisao, body.comentario)
    return {"id": item.id, "decisao": item.decision}


@router.get("/sod")
def sod(
    db: Session = Depends(get_db), p: Principal = Depends(current), guard: Guard = Depends(get_guard)
) -> dict[str, Any]:
    guard.require(db, p, "ver_identidades", quiet=True)
    return iga.sod_report(db)


@router.post("/assignments/{assignment_id}/revoke")
def revoke(
    assignment_id: int,
    body: ReasonIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "gerenciar_campanhas")
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise NotFound("atribuição inexistente")
    disabled = iga.revoke_assignment(
        get_rt(request), db, p.id, assignment, body.motivo or "remediação de SoD"
    )
    return {"ok": True, "contas_desativadas": disabled}


@router.get("/accounts/reconciliation")
def reconciliation(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "ver_identidades", quiet=True)
    return iga.reconciliation(db, get_rt(request).org.dormancy_days)


@router.post("/accounts/{account_id}/disable")
def disable_account(
    account_id: int,
    body: ReasonIn,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "reconciliar_contas")
    account = iga.disable_account(get_rt(request), db, p, account_id, body.motivo or "reconciliação")
    return {"id": account.id, "situacao": account.status}
