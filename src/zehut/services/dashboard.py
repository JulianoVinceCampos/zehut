"""Numeros do painel, calculados do estado real a cada chamada."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AccessRequest,
    Campaign,
    Credential,
    Elevation,
    Identity,
    PrivSession,
    ReviewItem,
    VaultSecret,
    iso,
    utcnow,
)
from .auth import online
from .guard import Guard, Principal
from .iga import pending_for, reconciliation, sod_report
from .pam import pending_elevations_for

if TYPE_CHECKING:
    from ..runtime import Runtime


def _count(db: Session, query: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)


def decision_series(rt: Runtime, minutes: int = 30) -> list[dict[str, Any]]:
    now = utcnow().replace(second=0, microsecond=0)
    buckets = {now - timedelta(minutes=i): {"permitido": 0, "negado": 0} for i in range(minutes)}
    for event in rt.bus.recent(400):
        if event["tipo"] != "authz.decisao":
            continue
        moment = datetime.fromisoformat(event["em"].rstrip("Z")).replace(second=0, microsecond=0)
        if moment in buckets:
            buckets[moment]["permitido" if event["resultado"] == "permitido" else "negado"] += 1
    return [{"minuto": iso(k), **v} for k, v in sorted(buckets.items())]


def dashboard(rt: Runtime, db: Session, guard: Guard, p: Principal) -> dict[str, Any]:
    recon = reconciliation(db, rt.org.dormancy_days)
    sod = sod_report(db)
    online_sessions = online(db)
    my_approvals = pending_for(db, p.id)
    my_elevations = pending_elevations_for(db, p.id)
    my_reviews = _count(
        db,
        select(ReviewItem.id)
        .join(Campaign, Campaign.id == ReviewItem.campaign_id)
        .where(
            ReviewItem.reviewer_id == p.id, ReviewItem.decision == "pendente", Campaign.status == "aberta"
        ),
    )
    score, factors = guard.risk(db, p)
    credential = db.get(Credential, p.id)
    return {
        "kpis": {
            "identidades_ativas": _count(db, select(Identity.id).where(Identity.status == "ativo")),
            "online": len({s.identity_id for s in online_sessions}),
            "sessoes_web": len(online_sessions),
            "pedidos_pendentes": _count(
                db, select(AccessRequest.id).where(AccessRequest.status == "pendente")
            ),
            "elevacoes_ativas": _count(db, select(Elevation.id).where(Elevation.status == "ativa")),
            "elevacoes_pendentes": _count(db, select(Elevation.id).where(Elevation.status == "pendente")),
            "sessoes_privilegiadas": _count(db, select(PrivSession.id).where(PrivSession.status == "ativa")),
            "violacoes_sod": len(sod["violacoes"]),
            "contas_orfas": len(recon["orfas"]),
            "contas_dormentes": len(recon["dormentes"]),
            "contas_excedentes": len(recon["excedentes"]),
            "campanhas_abertas": _count(db, select(Campaign.id).where(Campaign.status == "aberta")),
            "segredos_retirados": _count(
                db, select(VaultSecret.id).where(VaultSecret.checked_out_by.is_not(None))
            ),
            "eventos_auditoria": rt.audit.count(db),
            "assinantes_ao_vivo": rt.bus.subscriber_count,
        },
        "minhas_tarefas": {
            "aprovacoes": len(my_approvals),
            "elevacoes": len(my_elevations),
            "revisoes": my_reviews,
        },
        "meu_risco": {"pontos": score, "fatores": factors},
        "roteiro": credential.tour if credential else None,
        "decisoes": decision_series(rt),
        "online_agora": sorted({(s.identity_id, s.device) for s in online_sessions}),
    }
