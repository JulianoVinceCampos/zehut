"""Cenario inicial (docker/seed/cenario.yaml): o trabalho em andamento quando a
demonstracao abre.

Roda depois do seed, com o banco carregado e os alvos do PAM preparados, e usa
as regras do proprio console: a cadeia de aprovacao, o conflito de SoD e o risco
de cada pedido vem de services.iga, e os comandos das sessoes gravadas passam
pelo filtro do PAM e rodam no alvo simulado. Nada disso entra na trilha nem no
feed: e o estado inicial, como as atribuicoes do seed.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    AccessRequest,
    Approval,
    Assignment,
    Campaign,
    Credential,
    Elevation,
    Identity,
    PamTarget,
    PrivSession,
    ReviewItem,
    SessionEvent,
    utcnow,
)
from .seed import parse_ago
from .services import iga
from .services.directory import app_catalog, effective_access, entitlement_catalog, provision_accounts
from .services.pam import BREAK_GLASS_MINUTES, MAX_OUTPUT

if TYPE_CHECKING:
    from .runtime import Runtime


class ScenarioError(ValueError):
    pass


def apply(rt: Runtime, db: Session, doc: dict[str, Any]) -> dict[str, int]:
    now = utcnow()
    stats = {"pedidos": 0, "elevacoes": 0, "sessoes_gravadas": 0, "campanhas": 0}
    campaigns = doc.get("campanhas") or []
    # A campanha encerrada e antiga: entra antes dos pedidos que concedem acesso.
    for item in campaigns:
        if item.get("situacao") == "encerrada":
            _campaign(rt, db, item, now)
            stats["campanhas"] += 1
    for item in doc.get("pedidos") or []:
        _request(db, item, now)
        stats["pedidos"] += 1
    for item in campaigns:
        if item.get("situacao") != "encerrada":
            _campaign(rt, db, item, now)
            stats["campanhas"] += 1
    for item in doc.get("elevacoes") or []:
        stats["sessoes_gravadas"] += _elevation(rt, db, item, now)
        stats["elevacoes"] += 1
    db.flush()
    return stats


def _ago(item: dict[str, Any], now: datetime) -> datetime:
    delta = parse_ago(item.get("ha"))
    assert delta is not None  # validado em seed.read_bundle
    return now - delta


# ---- pedidos de acesso --------------------------------------------------------


def _request(db: Session, item: dict[str, Any], now: datetime) -> AccessRequest:
    beneficiary = db.get(Identity, item["beneficiario"])
    assert beneficiary is not None
    kind = "papel" if item.get("papel") else "direito"
    role, ent, ent_ids = iga._target(db, kind, str(item.get("papel") or item.get("direito")))
    catalog = entitlement_catalog(db)
    ents = [catalog[e] for e in ent_ids if e in catalog]
    sod = iga.sod_conflicts(db, set(effective_access(db, beneficiary.id).entitlements), set(ent_ids))
    chain = iga.approval_chain(db, beneficiary, ents, sod)

    state = item.get("situacao", "pendente")
    approved = len(chain) if state == "aprovado" else int(item.get("aprovadas", 0))
    if approved > len(chain) or (state == "negado" and approved >= len(chain)):
        raise ScenarioError(
            f"cenario.yaml: o pedido de {beneficiary.id} tem {len(chain)} etapa(s): "
            f"{[k for k, _ in chain]}; nao da para ter {approved} aprovada(s) e situacao {state}"
        )
    created = _ago(item, now)
    decided = approved + (1 if state == "negado" else 0)
    gap = (now - created) / (decided + 1)
    comment = item.get("comentario")

    request = AccessRequest(
        requester_id=beneficiary.id,
        beneficiary_id=beneficiary.id,
        role_id=role.id if role else None,
        entitlement_id=ent.id if ent else None,
        justification=str(item["justificativa"])[:1000],
        duration_days=item.get("duracao_dias"),
        risk=iga.request_risk(ents, app_catalog(db), sod, beneficiary),
        sod=sod,
        status=state,
        current_step=min(approved + 1, len(chain)),
        created_at=created,
        decided_at=created + gap * decided if state != "pendente" else None,
    )
    db.add(request)
    db.flush()
    for step, (step_kind, approver) in enumerate(chain, start=1):
        if step <= approved:
            status = "aprovado"
        elif state == "negado":
            status = "negado" if step == approved + 1 else "pulado"
        else:
            status = "aguardando"
        db.add(
            Approval(
                request_id=request.id,
                step=step,
                kind=step_kind,
                approver_id=approver,
                status=status,
                decided_at=created + gap * step if status in ("aprovado", "negado") else None,
                comment=comment if status in ("aprovado", "negado") and step == decided else None,
            )
        )
    if state == "aprovado":
        assert request.decided_at is not None
        db.add(
            Assignment(
                identity_id=beneficiary.id,
                role_id=request.role_id,
                entitlement_id=request.entitlement_id,
                source="pedido",
                reason=request.justification[:300],
                granted_by=chain[-1][1],
                granted_at=request.decided_at,
                expires_at=(
                    request.decided_at + timedelta(days=request.duration_days)
                    if request.duration_days
                    else None
                ),
                request_id=request.id,
            )
        )
        db.flush()
        provision_accounts(db, beneficiary, effective_access(db, beneficiary.id).apps)
    return request


# ---- campanhas de revisao -----------------------------------------------------


def _campaign(rt: Runtime, db: Session, item: dict[str, Any], now: datetime) -> Campaign:
    created = _ago(item, now)
    days = int(item.get("prazo_dias", 14))
    campaign = iga.create_campaign(
        rt,
        db,
        None,
        None,
        str(item["nome"]),
        str(item["escopo"]),
        item.get("valor"),
        days,
        actor=str(item["criada_por"]),
        record=False,
    )
    campaign.created_at = created
    campaign.due_at = created + timedelta(days=days)
    items = list(
        db.scalars(select(ReviewItem).where(ReviewItem.campaign_id == campaign.id).order_by(ReviewItem.id))
    )
    comment = item.get("comentario")

    def keep(position: int, review: ReviewItem, latest: datetime) -> None:
        review.decision = "manter"
        review.decided_at = min(created + timedelta(hours=2 + 3 * position), latest)
        review.comment = comment

    if item.get("situacao") == "encerrada":
        closed = min(campaign.due_at, now - timedelta(days=1))
        for position, review in enumerate(items):
            keep(position, review, closed - timedelta(hours=1))
        campaign.status = "encerrada"
        campaign.closed_at = closed
        return campaign
    # Aberta: so fica pendente o que um visitante consegue decidir (revisor com
    # login). Sem revisor com login, o item com sinal de risco vai para quem
    # delega; o resto o revisor ja manteve.
    logins = set(db.scalars(select(Credential.identity_id)))
    delegate = item.get("delegar_para")
    for position, review in enumerate(items):
        if review.reviewer_id in logins:
            continue
        if delegate and delegate != review.identity_id and set(review.flags) - {"privilegiado"}:
            review.reviewer_id = delegate
        else:
            keep(position, review, now - timedelta(hours=1))
    return campaign


# ---- elevacoes e sessoes gravadas ----------------------------------------------


def _elevation(rt: Runtime, db: Session, item: dict[str, Any], now: datetime) -> int:
    target = db.get(PamTarget, item["alvo"])
    person = db.get(Identity, item["pessoa"])
    assert target is not None and person is not None
    state = item.get("situacao", "pendente")
    glass = state == "break-glass"
    minutes = BREAK_GLASS_MINUTES if glass else int(item.get("minutos", 30))
    requested = _ago(item, now)
    approver = iga._not_self(db, target.owner_id, person.id)  # no break-glass, quem revisa depois
    if approver is None and not glass:
        approver = next((a for a in iga._admins(db) if a != person.id), None)
    el = Elevation(
        identity_id=person.id,
        target_id=target.id,
        level="admin" if glass else str(item["nivel"]),
        minutes=minutes,
        justification=str(item["justificativa"])[:1000],
        ticket=item.get("chamado"),
        approver_id=approver,
        requested_at=requested,
        break_glass=glass,
    )
    db.add(el)
    if state == "pendente":
        db.flush()
        return 0
    auto = target.environment == "homologacao" and minutes <= 60
    start = requested if glass or auto else requested + timedelta(minutes=4)
    if start + timedelta(minutes=minutes) > now:
        raise ScenarioError(f"cenario.yaml: a elevacao de {person.id} em {target.id} ainda estaria valendo")
    el.status = "expirada"
    el.decided_by = "break-glass" if glass else "política pam-autoaprovar-homologacao" if auto else approver
    el.decided_at = start
    el.starts_at = start
    el.expires_at = start + timedelta(minutes=minutes)
    el.auto_approved = auto
    el.ended_at = el.expires_at
    el.end_reason = "prazo da elevação venceu"
    db.flush()
    commands = item.get("sessao") or []
    if not commands:
        return 0
    ended = _session(rt, db, el, target, person, [str(c) for c in commands], item)
    if state == "revogada":
        el.status = "revogada"
        el.ended_at = ended
        el.end_reason = _stopped_reason(db, item)
    return 1


def _stopped_reason(db: Session, item: dict[str, Any]) -> str:
    who = db.get(Identity, item.get("encerrada_por") or "")
    return f"encerrada por {who.name if who else 'administração'}: {item.get('motivo_fim') or 'sem motivo'}"


def _session(
    rt: Runtime,
    db: Session,
    el: Elevation,
    target: PamTarget,
    person: Identity,
    commands: list[str],
    item: dict[str, Any],
) -> datetime:
    assert el.starts_at is not None and el.expires_at is not None
    session = PrivSession(
        id=secrets.token_hex(8),
        elevation_id=el.id,
        identity_id=person.id,
        target_id=target.id,
        level=el.level,
        started_at=el.starts_at + timedelta(minutes=1),
    )
    db.add(session)
    db.flush()
    events: list[tuple[float, str, str]] = [
        (0.0, "sistema", rt.sandbox.open(session.id, target, el.level, person.id))
    ]
    offset = 0.0
    left = False
    try:
        for text in commands:
            offset += 5 + len(text) * 0.25  # o tempo de digitar
            events.append((offset, "entrada", text))
            reason = next((why for pattern, why in rt.org.command_filters if pattern.search(text)), None)
            if reason:
                session.blocked += 1
                message = f"bloqueado pelo PAM: {reason}. O comando foi gravado e a segurança foi avisada."
                events.append((offset + 0.2, "bloqueio", message))
                continue
            clock = session.started_at + timedelta(seconds=offset)  # o host ve a hora da gravacao
            output, left = rt.sandbox.execute(session.id, text, at=clock)
            events.append((offset + 0.4, "saida", output[:MAX_OUTPUT]))
            session.commands += 1
            if left:
                break
    finally:
        rt.sandbox.close(session.id)
    offset += 4
    if item.get("situacao") == "revogada":
        session.status, session.ended_by = "terminada", str(item.get("encerrada_por") or "sistema")
        session.end_reason = _stopped_reason(db, item)
    elif left:
        session.status, session.ended_by, session.end_reason = "encerrada", person.id, "saiu do alvo"
    else:
        session.status, session.ended_by, session.end_reason = (
            "expirada",
            "sistema",
            "prazo da elevação venceu",
        )
        offset = max(offset, (el.expires_at - session.started_at).total_seconds())
    events.append((offset, "sistema", f"sessão {session.status}: {session.end_reason}"))
    session.ended_at = session.started_at + timedelta(seconds=offset)
    for at, kind, data in events:
        db.add(SessionEvent(session_id=session.id, offset_s=round(at, 3), kind=kind, data=data))
    db.flush()
    return session.ended_at
