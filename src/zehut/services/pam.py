"""Acesso privilegiado (PAM): elevacao sob demanda com aprovacao e prazo,
break-glass, sessoes intermediadas e gravadas, filtro de comandos e cofre com
rotacao automatica."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..events import AUDIENCE_ALL, AUDIENCE_PRIVILEGED
from ..models import Elevation, Identity, PamTarget, PrivSession, SessionEvent, VaultSecret, iso, utcnow
from ..security import generate_password
from . import Conflict, NotFound, ServiceError
from .guard import Guard, Principal
from .iga import _admins, _not_self

if TYPE_CHECKING:
    from ..runtime import Runtime

LEVELS = ("leitura", "admin")
BREAK_GLASS_MINUTES = 30
CHECKOUT_MAX = timedelta(minutes=30)
PENDING_TTL = timedelta(hours=24)
MAX_INPUT = 2000
MAX_OUTPUT = 8000


def _names(db: Session) -> dict[str, str]:
    return {i.id: i.name for i in db.scalars(select(Identity))}


def active_elevation(db: Session, identity_id: str, target_id: str) -> Elevation | None:
    return db.scalar(
        select(Elevation).where(
            Elevation.identity_id == identity_id,
            Elevation.target_id == target_id,
            Elevation.status == "ativa",
            Elevation.expires_at > utcnow(),
        )
    )


def elevation_dict(el: Elevation, names: dict[str, str], targets: dict[str, PamTarget]) -> dict[str, Any]:
    target = targets.get(el.target_id)
    remaining = (
        int((el.expires_at - utcnow()).total_seconds()) if el.expires_at and el.status == "ativa" else 0
    )
    return {
        "id": el.id,
        "identidade": el.identity_id,
        "nome": names.get(el.identity_id, el.identity_id),
        "alvo": el.target_id,
        "alvo_nome": target.name if target else el.target_id,
        "ambiente": target.environment if target else "",
        "nivel": el.level,
        "minutos": el.minutes,
        "justificativa": el.justification,
        "chamado": el.ticket,
        "situacao": el.status,
        "aprovador": el.approver_id,
        "aprovador_nome": names.get(el.approver_id or "", el.approver_id),
        "decidido_por": el.decided_by,
        "decidido_em": iso(el.decided_at),
        "observacao": el.decision_note,
        "solicitado_em": iso(el.requested_at),
        "inicio": iso(el.starts_at),
        "expira_em": iso(el.expires_at),
        "segundos_restantes": max(remaining, 0),
        "break_glass": el.break_glass,
        "autoaprovada": el.auto_approved,
        "encerrada_em": iso(el.ended_at),
        "motivo_fim": el.end_reason,
    }


def targets(rt: Runtime, db: Session, guard: Guard, p: Principal) -> list[dict[str, Any]]:
    names = _names(db)
    all_targets = {
        t.id: t for t in db.scalars(select(PamTarget).order_by(PamTarget.environment.desc(), PamTarget.id))
    }
    out = []
    for target in all_targets.values():
        can = guard.decide(db, p, "solicitar_elevacao", target, quiet=True, audit_denial=False)
        mine = db.scalars(
            select(Elevation)
            .where(
                Elevation.identity_id == p.id,
                Elevation.target_id == target.id,
                Elevation.status.in_(("pendente", "ativa")),
            )
            .order_by(Elevation.id.desc())
        ).first()
        break_glass = guard.decide(db, p, "break_glass", target, quiet=True, audit_denial=False)
        accounts = list(db.scalars(select(VaultSecret).where(VaultSecret.target_id == target.id)))
        out.append(
            {
                "id": target.id,
                "nome": target.name,
                "tipo": target.kind,
                "ambiente": target.environment,
                "sensibilidade": target.sensitivity,
                "departamento": target.department_id,
                "dono": target.owner_id,
                "dono_nome": names.get(target.owner_id, target.owner_id),
                "host": target.host,
                "duracao_maxima": target.max_minutes,
                "duracoes": [d for d in rt.org.durations if d <= target.max_minutes],
                "pode_solicitar": can.allowed,
                "motivo": can.explain(),
                "pode_break_glass": break_glass.allowed,
                "motivo_break_glass": break_glass.explain(),
                "minha_elevacao": elevation_dict(mine, names, all_targets) if mine else None,
                "contas": [{"id": s.id, "conta": s.account_name} for s in accounts],
            }
        )
    return out


def _activate(el: Elevation, decided_by: str, note: str | None = None, auto: bool = False) -> None:
    now = utcnow()
    el.status = "ativa"
    el.decided_by = decided_by
    el.decided_at = now
    el.decision_note = note
    el.starts_at = now
    el.expires_at = now + timedelta(minutes=el.minutes)
    el.auto_approved = auto


def request_elevation(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    target_id: str,
    level: str,
    minutes: int,
    justification: str,
    ticket: str | None,
) -> Elevation:
    target = db.get(PamTarget, target_id)
    if target is None:
        raise NotFound("alvo inexistente")
    guard.require(db, p, "solicitar_elevacao", target)
    if level not in LEVELS:
        raise ServiceError("nível precisa ser leitura ou admin")
    if minutes not in rt.org.durations or minutes > target.max_minutes:
        raise ServiceError(
            f"duração precisa ser uma de {[d for d in rt.org.durations if d <= target.max_minutes]} minutos"
        )
    justification = (justification or "").strip()
    if len(justification) < 10:
        raise ServiceError("escreva uma justificativa com pelo menos 10 caracteres")
    existing = db.scalar(
        select(Elevation).where(
            Elevation.identity_id == p.id,
            Elevation.target_id == target.id,
            Elevation.status.in_(("pendente", "ativa")),
        )
    )
    if existing:
        raise Conflict(f"você já tem a elevação #{existing.id} ({existing.status}) para este alvo")
    approver = _not_self(db, target.owner_id, p.id) or next(iter(a for a in _admins(db) if a != p.id), None)
    el = Elevation(
        identity_id=p.id,
        target_id=target.id,
        level=level,
        minutes=minutes,
        justification=justification[:1000],
        ticket=(ticket or "").strip()[:40] or None,
        approver_id=approver,
    )
    db.add(el)
    db.flush()
    auto = guard.decide(
        db, p, "autoaprovar_elevacao", target, extra={"duracao_min": minutes}, audit_denial=False
    )
    if auto.allowed:
        _activate(el, f"política {', '.join(r.id for r in auto.reasons)}", auto=True)
        rt.record(
            db,
            actor=p.id,
            action="pam.elevacao.autoaprovada",
            category="pam",
            target=target.id,
            message=f"{p.identity.name} recebeu {level} em {target.name} por {minutes} min (aprovação automática pela política)",
            details={"elevacao": el.id, "politicas": [r.id for r in auto.reasons]},
            data={"elevacao": el.id},
        )
        return el
    if approver is None:
        raise ServiceError("não há aprovador ativo para este alvo")
    rt.record(
        db,
        actor=p.id,
        action="pam.elevacao.solicitada",
        category="pam",
        target=target.id,
        severity="aviso" if target.environment == "producao" else "info",
        message=f"{p.identity.name} pediu {level} em {target.name} por {minutes} min; aguardando {names_of(db, approver)}",
        details={"elevacao": el.id, "aprovador": approver, "chamado": el.ticket},
        to=[approver],
        data={"elevacao": el.id},
    )
    return el


def names_of(db: Session, identity_id: str | None) -> str:
    if not identity_id:
        return "?"
    ident = db.get(Identity, identity_id)
    return ident.name if ident else identity_id


def pending_elevations_for(db: Session, identity_id: str) -> list[dict[str, Any]]:
    names = _names(db)
    tgts = {t.id: t for t in db.scalars(select(PamTarget))}
    rows = db.scalars(
        select(Elevation)
        .where(Elevation.approver_id == identity_id, Elevation.status == "pendente")
        .order_by(Elevation.id)
    )
    return [elevation_dict(e, names, tgts) for e in rows]


def decide_elevation(
    rt: Runtime, db: Session, guard: Guard, p: Principal, elevation_id: int, approve: bool, note: str
) -> Elevation:
    el = db.get(Elevation, elevation_id)
    if el is None:
        raise NotFound("elevação inexistente")
    target = db.get(PamTarget, el.target_id)
    assert target is not None
    designated = el.approver_id == p.id and el.status == "pendente"
    guard.require(
        db,
        p,
        "aprovar_elevacao",
        target,
        extra={"designado": designated, "proprio_beneficiario": el.identity_id == p.id},
        message="esta elevação não está com você ou já foi decidida" if not designated else None,
    )
    clean_note = (note or "").strip()[:500] or None
    if approve:
        _activate(el, p.id, clean_note)
    else:
        el.status = "negada"
        el.decided_by = p.id
        el.decided_at = utcnow()
        el.decision_note = clean_note
    rt.record(
        db,
        actor=p.id,
        action="pam.elevacao.aprovada" if approve else "pam.elevacao.negada",
        category="pam",
        target=target.id,
        outcome="sucesso" if approve else "negado",
        message=(
            f"{p.identity.name} {'aprovou' if approve else 'negou'} {el.level} em {target.name} "
            f"para {names_of(db, el.identity_id)}" + (f" por {el.minutes} min" if approve else "")
        ),
        details={"elevacao": el.id, "observacao": clean_note},
        to=[el.identity_id],
        data={"elevacao": el.id},
    )
    return el


def break_glass(
    rt: Runtime, db: Session, guard: Guard, p: Principal, target_id: str, justification: str
) -> Elevation:
    target = db.get(PamTarget, target_id)
    if target is None:
        raise NotFound("alvo inexistente")
    guard.require(db, p, "break_glass", target)
    justification = (justification or "").strip()
    if len(justification) < 10:
        raise ServiceError("break-glass exige justificativa (pelo menos 10 caracteres)")
    if active_elevation(db, p.id, target.id):
        raise Conflict("você já tem elevação ativa neste alvo")
    for pending in db.scalars(
        select(Elevation).where(
            Elevation.identity_id == p.id, Elevation.target_id == target.id, Elevation.status == "pendente"
        )
    ):
        pending.status = "cancelada"
        pending.end_reason = "substituída por break-glass"
    el = Elevation(
        identity_id=p.id,
        target_id=target.id,
        level="admin",
        minutes=BREAK_GLASS_MINUTES,
        justification=justification[:1000],
        break_glass=True,
        approver_id=_not_self(db, target.owner_id, p.id),  # quem faz a revisao posterior
    )
    db.add(el)
    db.flush()
    _activate(el, "break-glass")
    rt.record(
        db,
        actor=p.id,
        action="pam.break_glass",
        category="pam",
        target=target.id,
        severity="critico",
        message=f"BREAK-GLASS: {p.identity.name} abriu admin em {target.name} sem aprovação prévia ({BREAK_GLASS_MINUTES} min)",
        details={"elevacao": el.id, "justificativa": justification},
        audience=AUDIENCE_ALL,
        to=[target.owner_id, *_admins(db)],
        data={"elevacao": el.id},
    )
    return el


def acknowledge_break_glass(
    rt: Runtime, db: Session, guard: Guard, p: Principal, elevation_id: int, note: str
) -> Elevation:
    el = db.get(Elevation, elevation_id)
    if el is None or not el.break_glass:
        raise NotFound("break-glass inexistente")
    target = db.get(PamTarget, el.target_id)
    assert target is not None
    if p.id not in (target.owner_id, *_admins(db)) or p.id == el.identity_id:
        raise Conflict("a revisão posterior é do dono do alvo ou da administração de IAM, e não de quem usou")
    if el.decision_note:
        raise Conflict("este break-glass já foi revisado")
    el.decision_note = f"revisado por {p.id}: {(note or '').strip()[:400] or 'sem observação'}"
    rt.record(
        db,
        actor=p.id,
        action="pam.break_glass.revisado",
        category="pam",
        target=target.id,
        message=f"{p.identity.name} revisou o break-glass #{el.id} de {names_of(db, el.identity_id)}",
        details={"elevacao": el.id, "observacao": note},
    )
    return el


def _recording_digest(db: Session, session_id: str) -> str:
    digest = hashlib.sha256()
    for ev in db.scalars(
        select(SessionEvent).where(SessionEvent.session_id == session_id).order_by(SessionEvent.id)
    ):
        digest.update(f"{ev.offset_s:.3f}|{ev.kind}|{ev.data}\n".encode())
    return digest.hexdigest()


def _event(db: Session, session: PrivSession, kind: str, data: str) -> None:
    offset = (utcnow() - session.started_at).total_seconds()
    db.add(SessionEvent(session_id=session.id, offset_s=round(offset, 3), kind=kind, data=data))


def _close_session(
    rt: Runtime, db: Session, session: PrivSession, actor: str, reason: str, status: str
) -> None:
    if session.status != "ativa":
        return
    rt.sandbox.close(session.id)
    session.status = status
    session.ended_at = utcnow()
    session.ended_by = actor
    session.end_reason = reason
    _event(db, session, "sistema", f"sessão {status}: {reason}")
    db.flush()
    target = db.get(PamTarget, session.target_id)
    rt.record(
        db,
        actor=actor,
        action="pam.sessao.terminada" if status == "terminada" else "pam.sessao.encerrada",
        category="pam",
        target=session.target_id,
        severity="aviso" if status == "terminada" else "info",
        message=(
            f"Sessão {session.id} de {names_of(db, session.identity_id)} em "
            f"{target.name if target else session.target_id} {status}: {reason}"
        ),
        details={
            "sessao": session.id,
            "comandos": session.commands,
            "bloqueios": session.blocked,
            "gravacao_sha256": _recording_digest(db, session.id),
        },
        to=[session.identity_id],
        data={"sessao": session.id, "situacao": status},
    )


def _end_elevation(
    rt: Runtime, db: Session, el: Elevation, actor: str, reason: str, status: str
) -> dict[str, int]:
    el.status = status
    el.ended_at = utcnow()
    el.end_reason = reason
    closed = 0
    for session in db.scalars(
        select(PrivSession).where(PrivSession.elevation_id == el.id, PrivSession.status == "ativa")
    ):
        _close_session(rt, db, session, actor, reason, "terminada" if status != "expirada" else "expirada")
        closed += 1
    rotated = 0
    for secret in db.scalars(
        select(VaultSecret).where(
            VaultSecret.target_id == el.target_id, VaultSecret.checked_out_by == el.identity_id
        )
    ):
        rotate(rt, db, secret, actor, f"fim da elevação: {reason}")
        rotated += 1
    target = db.get(PamTarget, el.target_id)
    rt.record(
        db,
        actor=actor,
        action=f"pam.elevacao.{status}",
        category="pam",
        target=el.target_id,
        message=(
            f"Elevação #{el.id} de {names_of(db, el.identity_id)} em "
            f"{target.name if target else el.target_id} {status}: {reason}"
        ),
        details={"elevacao": el.id, "sessoes_encerradas": closed, "segredos_rotacionados": rotated},
        to=[el.identity_id],
        data={"elevacao": el.id},
    )
    return {"sessoes": closed, "segredos": rotated}


def end_elevation(
    rt: Runtime, db: Session, guard: Guard, p: Principal, elevation_id: int, reason: str
) -> Elevation:
    el = db.get(Elevation, elevation_id)
    if el is None:
        raise NotFound("elevação inexistente")
    if el.status not in ("pendente", "ativa"):
        raise Conflict("esta elevação já terminou")
    if el.identity_id != p.id:
        guard.require(db, p, "encerrar_sessao")
    if el.status == "pendente":
        el.status = "cancelada"
        el.ended_at = utcnow()
        el.end_reason = reason
        rt.record(
            db,
            actor=p.id,
            action="pam.elevacao.cancelada",
            category="pam",
            target=el.target_id,
            message=f"Pedido de elevação #{el.id} cancelado por {p.identity.name}",
        )
        return el
    _end_elevation(rt, db, el, p.id, reason or "encerrada antes do prazo", "revogada")
    return el


def start_session(rt: Runtime, db: Session, guard: Guard, p: Principal, elevation_id: int) -> dict[str, Any]:
    el = db.get(Elevation, elevation_id)
    if el is None or el.identity_id != p.id:
        raise NotFound("elevação inexistente")
    target = db.get(PamTarget, el.target_id)
    assert target is not None
    live = el.status == "ativa" and el.expires_at is not None and el.expires_at > utcnow()
    guard.require(
        db, p, "conectar", target, extra={"elevacao_ativa": live, "nivel_elevacao": el.level if live else ""}
    )
    existing = db.scalar(
        select(PrivSession).where(PrivSession.elevation_id == el.id, PrivSession.status == "ativa")
    )
    if existing and rt.sandbox.has(existing.id):
        return {
            "sessao": session_dict(existing, _names(db), {target.id: target}),
            "banner": "sessão retomada",
        }
    if existing:
        _close_session(rt, db, existing, "sistema", "conexão perdida com o alvo", "encerrada")
    session = PrivSession(
        id=secrets.token_hex(8), elevation_id=el.id, identity_id=p.id, target_id=target.id, level=el.level
    )
    db.add(session)
    db.flush()
    banner = rt.sandbox.open(session.id, target, el.level, p.id)
    _event(db, session, "sistema", banner)
    rt.record(
        db,
        actor=p.id,
        action="pam.sessao.iniciada",
        category="pam",
        target=target.id,
        severity="aviso" if target.environment == "producao" else "info",
        message=f"{p.identity.name} abriu sessão {el.level} em {target.name} (gravando)",
        details={"sessao": session.id, "elevacao": el.id, "mfa": p.mfa},
        to=[target.owner_id],
        data={"sessao": session.id},
    )
    return {"sessao": session_dict(session, _names(db), {target.id: target}), "banner": banner}


def session_input(rt: Runtime, db: Session, p: Principal, session_id: str, text: str) -> dict[str, Any]:
    session = db.get(PrivSession, session_id)
    if session is None or session.identity_id != p.id:
        raise NotFound("sessão inexistente")
    if session.status != "ativa":
        raise Conflict(f"sessão {session.status}: {session.end_reason or ''}".strip())
    el = db.get(Elevation, session.elevation_id)
    if el is None or el.status != "ativa" or (el.expires_at and el.expires_at <= utcnow()):
        _close_session(rt, db, session, "sistema", "a elevação não está mais ativa", "expirada")
        raise Conflict("a elevação terminou; a sessão foi encerrada")
    text = (text or "")[:MAX_INPUT]
    target = db.get(PamTarget, session.target_id)
    assert target is not None
    _event(db, session, "entrada", text)
    for pattern, reason in rt.org.command_filters:
        if pattern.search(text):
            session.blocked += 1
            message = f"bloqueado pelo PAM: {reason}. O comando foi gravado e a segurança foi avisada."
            _event(db, session, "bloqueio", message)
            rt.record(
                db,
                actor=p.id,
                action="pam.comando.bloqueado",
                category="pam",
                target=target.id,
                outcome="negado",
                severity="critico",
                message=f"{p.identity.name} tentou um comando bloqueado em {target.name}: {reason}",
                details={"sessao": session.id, "comando": text[:300], "motivo": reason},
                to=[target.owner_id],
                data={"sessao": session.id, "entrada": text[:300], "saida": message},
            )
            return {"saida": message, "encerrada": False, "bloqueado": True}
    output, closed = rt.sandbox.execute(session.id, text)
    output = output[:MAX_OUTPUT]
    _event(db, session, "saida", output)
    session.commands += 1
    db.commit()
    rt.bus.publish(
        "pam.sessao.io",
        category="pam",
        actor=p.id,
        audience=AUDIENCE_PRIVILEGED,
        to=[p.id],
        message=f"{p.identity.name}@{target.id}: {text.strip()[:90]}",
        data={"sessao": session.id, "entrada": text[:500], "saida": output[:1500]},
    )
    if closed:
        _close_session(rt, db, session, p.id, "saiu do alvo", "encerrada")
    return {"saida": output, "encerrada": closed, "bloqueado": False}


def close_session(rt: Runtime, db: Session, p: Principal, session_id: str) -> None:
    session = db.get(PrivSession, session_id)
    if session is None or session.identity_id != p.id:
        raise NotFound("sessão inexistente")
    _close_session(rt, db, session, p.id, "encerrada por quem a abriu", "encerrada")


def terminate_session(
    rt: Runtime, db: Session, guard: Guard, p: Principal, session_id: str, reason: str
) -> None:
    guard.require(db, p, "encerrar_sessao")
    session = db.get(PrivSession, session_id)
    if session is None:
        raise NotFound("sessão inexistente")
    if session.status != "ativa":
        raise Conflict("a sessão já terminou")
    _close_session(
        rt,
        db,
        session,
        p.id,
        f"encerrada por {p.identity.name}: {reason or 'sem motivo informado'}",
        "terminada",
    )


def session_dict(s: PrivSession, names: dict[str, str], tgts: dict[str, PamTarget]) -> dict[str, Any]:
    target = tgts.get(s.target_id)
    return {
        "id": s.id,
        "identidade": s.identity_id,
        "nome": names.get(s.identity_id, s.identity_id),
        "alvo": s.target_id,
        "alvo_nome": target.name if target else s.target_id,
        "tipo": target.kind if target else "",
        "host": target.host if target else "",
        "ambiente": target.environment if target else "",
        "nivel": s.level,
        "elevacao": s.elevation_id,
        "inicio": iso(s.started_at),
        "fim": iso(s.ended_at),
        "situacao": s.status,
        "encerrada_por": s.ended_by,
        "motivo": s.end_reason,
        "comandos": s.commands,
        "bloqueios": s.blocked,
    }


def sessions(db: Session, p: Principal, privileged: bool) -> list[dict[str, Any]]:
    names = _names(db)
    tgts = {t.id: t for t in db.scalars(select(PamTarget))}
    query = select(PrivSession).order_by(PrivSession.started_at.desc()).limit(60)
    if not privileged:
        query = query.where(PrivSession.identity_id == p.id)
    return [session_dict(s, names, tgts) for s in db.scalars(query)]


def elevations(db: Session, p: Principal, privileged: bool) -> list[dict[str, Any]]:
    names = _names(db)
    tgts = {t.id: t for t in db.scalars(select(PamTarget))}
    query = select(Elevation).order_by(Elevation.id.desc()).limit(60)
    if not privileged:
        query = query.where((Elevation.identity_id == p.id) | (Elevation.approver_id == p.id))
    return [elevation_dict(e, names, tgts) for e in db.scalars(query)]


def recording(db: Session, p: Principal, privileged: bool, session_id: str) -> dict[str, Any]:
    session = db.get(PrivSession, session_id)
    if session is None or (not privileged and session.identity_id != p.id):
        raise NotFound("sessão inexistente")
    tgts = {t.id: t for t in db.scalars(select(PamTarget))}
    events = [
        {"t": ev.offset_s, "tipo": ev.kind, "dados": ev.data}
        for ev in db.scalars(
            select(SessionEvent).where(SessionEvent.session_id == session.id).order_by(SessionEvent.id)
        )
    ]
    return {
        "sessao": session_dict(session, _names(db), tgts),
        "eventos": events,
        "sha256": _recording_digest(db, session.id),
    }


# ---- cofre -------------------------------------------------------------------


def vault(db: Session) -> list[dict[str, Any]]:
    names = _names(db)
    tgts = {t.id: t for t in db.scalars(select(PamTarget))}
    out = []
    for s in db.scalars(select(VaultSecret).order_by(VaultSecret.target_id)):
        target = tgts.get(s.target_id)
        out.append(
            {
                "id": s.id,
                "alvo": s.target_id,
                "alvo_nome": target.name if target else s.target_id,
                "ambiente": target.environment if target else "",
                "conta": s.account_name,
                "versao": s.version,
                "rotacionada_em": iso(s.rotated_at),
                "rotacionada_por": s.rotated_by,
                "retirada_por": s.checked_out_by,
                "retirada_por_nome": names.get(s.checked_out_by or "", None),
                "retirada_ate": iso(s.checkout_until),
            }
        )
    return out


def checkout(rt: Runtime, db: Session, guard: Guard, p: Principal, secret_id: str) -> dict[str, Any]:
    secret = db.get(VaultSecret, secret_id)
    if secret is None:
        raise NotFound("conta inexistente no cofre")
    target = db.get(PamTarget, secret.target_id)
    assert target is not None
    el = active_elevation(db, p.id, target.id)
    guard.require(
        db,
        p,
        "retirar_segredo",
        target,
        extra={"elevacao_ativa": el is not None, "nivel_elevacao": el.level if el else ""},
    )
    assert el is not None and el.expires_at is not None
    now = utcnow()
    if (
        secret.checked_out_by
        and secret.checked_out_by != p.id
        and secret.checkout_until
        and secret.checkout_until > now
    ):
        raise Conflict(f"retirada por {names_of(db, secret.checked_out_by)} até {iso(secret.checkout_until)}")
    password = rt.cipher.decrypt(secret.ciphertext, aad=f"cofre:{secret.id}")
    secret.checked_out_by = p.id
    secret.checked_out_at = now
    secret.checkout_until = min(el.expires_at, now + CHECKOUT_MAX)
    rt.record(
        db,
        actor=p.id,
        action="pam.segredo.retirado",
        category="pam",
        target=f"{target.id}/{secret.account_name}",
        severity="aviso",
        message=(
            f"{p.identity.name} retirou a senha de {secret.account_name} em {target.name} "
            f"(versão {secret.version}); será trocada na devolução ou no fim da elevação"
        ),
        details={"segredo": secret.id, "versao": secret.version, "ate": iso(secret.checkout_until)},
        to=[target.owner_id],
    )
    return {
        "conta": secret.account_name,
        "senha": password,
        "versao": secret.version,
        "valida_ate": iso(secret.checkout_until),
    }


def rotate(rt: Runtime, db: Session, secret: VaultSecret, actor: str, reason: str) -> None:
    secret.ciphertext = rt.cipher.encrypt(generate_password(), aad=f"cofre:{secret.id}")
    secret.version += 1
    secret.rotated_at = utcnow()
    secret.rotated_by = actor
    secret.checked_out_by = None
    secret.checked_out_at = None
    secret.checkout_until = None
    rt.record(
        db,
        actor=actor,
        action="pam.segredo.rotacionado",
        category="pam",
        target=f"{secret.target_id}/{secret.account_name}",
        message=f"Senha de {secret.account_name} ({secret.target_id}) trocada para a versão {secret.version}: {reason}",
        details={"segredo": secret.id, "versao": secret.version, "motivo": reason},
    )


def checkin(rt: Runtime, db: Session, p: Principal, secret_id: str) -> None:
    secret = db.get(VaultSecret, secret_id)
    if secret is None:
        raise NotFound("conta inexistente no cofre")
    if secret.checked_out_by != p.id:
        raise Conflict("esta senha não está retirada por você")
    rotate(rt, db, secret, p.id, "devolvida ao cofre")


def rotate_now(rt: Runtime, db: Session, guard: Guard, p: Principal, secret_id: str) -> None:
    guard.require(db, p, "encerrar_sessao", message="só a administração de IAM rotaciona sob demanda")
    secret = db.get(VaultSecret, secret_id)
    if secret is None:
        raise NotFound("conta inexistente no cofre")
    rotate(rt, db, secret, p.id, "rotação sob demanda")


# ---- desligamento e manutencao --------------------------------------------------


def end_everything_for(rt: Runtime, db: Session, identity_id: str, actor: str, reason: str) -> dict[str, int]:
    closed = elevated = rotated = 0
    for el in db.scalars(
        select(Elevation).where(
            Elevation.identity_id == identity_id, Elevation.status.in_(("ativa", "pendente"))
        )
    ):
        if el.status == "pendente":
            el.status = "cancelada"
            el.end_reason = reason
            continue
        result = _end_elevation(rt, db, el, actor, reason, "revogada")
        closed += result["sessoes"]
        rotated += result["segredos"]
        elevated += 1
    for secret in db.scalars(select(VaultSecret).where(VaultSecret.checked_out_by == identity_id)):
        rotate(rt, db, secret, actor, reason)
        rotated += 1
    return {
        "sessoes_privilegiadas_encerradas": closed,
        "elevacoes_revogadas": elevated,
        "segredos_rotacionados": rotated,
    }


def housekeeping(rt: Runtime, db: Session) -> dict[str, int]:
    now = utcnow()
    expired = 0
    for el in db.scalars(select(Elevation).where(Elevation.status == "ativa", Elevation.expires_at <= now)):
        _end_elevation(rt, db, el, "sistema", "prazo da elevação venceu", "expirada")
        expired += 1
    stale = 0
    for el in db.scalars(
        select(Elevation).where(Elevation.status == "pendente", Elevation.requested_at <= now - PENDING_TTL)
    ):
        el.status = "expirada"
        el.end_reason = "ninguém decidiu em 24 h"
        stale += 1
    rotated = 0
    for secret in db.scalars(
        select(VaultSecret).where(VaultSecret.checkout_until.is_not(None), VaultSecret.checkout_until <= now)
    ):
        rotate(rt, db, secret, "sistema", "prazo de retirada venceu")
        rotated += 1
    orphaned = 0
    for session in db.scalars(select(PrivSession).where(PrivSession.status == "ativa")):
        if not rt.sandbox.has(session.id):
            _close_session(
                rt, db, session, "sistema", "o servidor reiniciou e a conexão com o alvo caiu", "encerrada"
            )
            orphaned += 1
    db.commit()
    return {
        "elevacoes_expiradas": expired,
        "pedidos_vencidos": stale,
        "segredos_rotacionados": rotated,
        "sessoes_orfas": orphaned,
    }
