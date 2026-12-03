"""Ciclo de vida da identidade (JML): admissao, movimentacao e desligamento,
mais o acesso de nascimento que acompanha cada mudanca."""

from __future__ import annotations

import base64
import re
import secrets
import unicodedata
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AccessRequest,
    Approval,
    Assignment,
    Credential,
    Department,
    Identity,
    Role,
    utcnow,
)
from ..security import hash_password, otpauth_uri
from ..seed import birthright_matches
from . import Conflict, NotFound, ServiceError
from .auth import revoke_sessions
from .directory import (
    deprovision_unused_accounts,
    direct_reports,
    effective_access,
    provision_accounts,
)
from .guard import Guard, Principal
from .iga import create_campaign, revoke_assignment

if TYPE_CHECKING:
    from ..runtime import Runtime


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", plain)
    if not words:
        raise ServiceError("nome inválido")
    return f"{words[0]}.{words[-1]}" if len(words) > 1 else words[0]


def _has_reports(db: Session, identity_id: str) -> bool:
    return bool(direct_reports(db, identity_id))


def apply_birthright(rt: Runtime, db: Session, identity: Identity, actor: str) -> dict[str, list[str]]:
    """Concede o nascimento que falta e remove o que deixou de valer."""
    roles = list(db.scalars(select(Role).where(Role.birthright.is_not(None))))
    if identity.status == "desligado":
        desired: set[str] = set()
    else:
        reports = _has_reports(db, identity.id)
        desired = {r.id for r in roles if birthright_matches(r.birthright, identity.department_id, reports)}
    current = {
        a.role_id: a
        for a in db.scalars(
            select(Assignment).where(
                Assignment.identity_id == identity.id,
                Assignment.source == "nascimento",
                Assignment.status == "ativo",
            )
        )
        if a.role_id
    }
    granted = sorted(desired - set(current))
    removed = sorted(set(current) - desired)
    for role_id in granted:
        db.add(
            Assignment(
                identity_id=identity.id,
                role_id=role_id,
                source="nascimento",
                reason="Acesso de nascimento",
                granted_by=actor,
            )
        )
    for role_id in removed:
        assignment = current[role_id]
        assignment.status = "revogado"
        assignment.revoked_at = utcnow()
        assignment.revoked_by = actor
        assignment.revoke_reason = "deixou de cumprir a regra de nascimento"
    db.flush()
    if identity.status != "desligado":
        provision_accounts(db, identity, effective_access(db, identity.id).apps)
    deprovision_unused_accounts(db, identity, actor)
    return {"concedidos": granted, "removidos": removed}


def joiner(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    *,
    name: str,
    department: str,
    title: str,
    manager: str | None,
    employment: str,
    contract_end: date | None,
    clearance: int,
    location: str,
    create_login: bool,
) -> dict[str, Any]:
    guard.require(db, p, "executar_jml")
    name = (name or "").strip()
    if len(name) < 5 or " " not in name:
        raise ServiceError("informe nome e sobrenome")
    if db.get(Department, department) is None:
        raise ServiceError("departamento inexistente")
    if employment not in ("empregado", "prestador"):
        raise ServiceError("vínculo precisa ser empregado ou prestador")
    if employment == "prestador" and not contract_end:
        raise ServiceError("prestador precisa de data de fim de contrato")
    if contract_end and contract_end <= date.today():
        raise ServiceError("o fim do contrato precisa ser no futuro")
    if clearance not in (1, 2, 3, 4):
        raise ServiceError("nível de acesso precisa ser 1 a 4")
    if manager:
        boss = db.get(Identity, manager)
        if boss is None or boss.status != "ativo":
            raise ServiceError("o gestor precisa ser uma identidade ativa")
    if len((title or "").strip()) < 3:
        raise ServiceError("informe o cargo")

    base = _slug(name)
    ident_id, n = base, 1
    while db.get(Identity, ident_id) is not None:
        n += 1
        ident_id = f"{base}{n}"
    identity = Identity(
        id=ident_id,
        name=name[:120],
        email=f"{ident_id}@{rt.org.email_domain}",
        department_id=department,
        title=title.strip()[:120],
        manager_id=manager or None,
        clearance=clearance,
        employment=employment,
        status="ativo",
        location=(location or "").strip()[:80],
        hired_on=date.today(),
        contract_end=contract_end,
        origin="jml",
    )
    db.add(identity)
    db.flush()
    birth = apply_birthright(rt, db, identity, p.id)
    manager_change: dict[str, list[str]] = {}
    if manager:
        boss = db.get(Identity, manager)
        assert boss is not None
        manager_change = apply_birthright(rt, db, boss, p.id)

    credentials: dict[str, Any] | None = None
    if create_login:
        seed = base64.b32encode(secrets.token_bytes(20)).decode()
        db.add(
            Credential(
                identity_id=identity.id,
                password_hash=hash_password(rt.demo_password),
                totp_secret_enc=rt.cipher.encrypt(seed, aad=f"totp:{identity.id}"),
                persona=False,
            )
        )
        credentials = {
            "usuario": identity.id,
            "senha": rt.demo_password,
            "totp": seed,
            "otpauth": otpauth_uri(seed, identity.id, f"zehut {rt.org.name}"),
        }
    accounts = sorted(effective_access(db, identity.id).apps)
    rt.record(
        db,
        actor=p.id,
        action="jml.admissao",
        category="jml",
        target=identity.id,
        message=(
            f"Admissão de {identity.name} em {department}: papéis {', '.join(birth['concedidos']) or 'nenhum'}"
            + (f"; contas em {', '.join(accounts)}" if accounts else "")
            + ("; login no console criado" if create_login else "")
        ),
        details={
            "identidade": identity.id,
            "nascimento": birth,
            "contas": accounts,
            "gestor_ganhou": manager_change.get("concedidos", []),
        },
    )
    return {"identidade": identity.id, "nascimento": birth, "contas": accounts, "credenciais": credentials}


def mover(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    identity_id: str,
    *,
    department: str,
    title: str,
    manager: str | None,
) -> dict[str, Any]:
    guard.require(db, p, "executar_jml")
    identity = db.get(Identity, identity_id)
    if identity is None:
        raise NotFound("identidade inexistente")
    if identity.status == "desligado":
        raise Conflict("identidade desligada não muda de área")
    if identity.protected:
        raise Conflict(
            "persona protegida na demonstração pública; use uma identidade criada na admissão ou do RH"
        )
    if db.get(Department, department) is None:
        raise ServiceError("departamento inexistente")
    if manager and (manager == identity.id or db.get(Identity, manager) is None):
        raise ServiceError("gestor inválido")
    if (
        department == identity.department_id
        and (title or identity.title) == identity.title
        and (manager or None) == identity.manager_id
    ):
        raise ServiceError("nada mudou")
    before = {"departamento": identity.department_id, "cargo": identity.title, "gestor": identity.manager_id}
    old_manager = identity.manager_id
    identity.department_id = department
    identity.title = (title or identity.title).strip()[:120]
    identity.manager_id = manager or None
    identity.updated_at = utcnow()
    db.flush()
    birth = apply_birthright(rt, db, identity, p.id)
    for boss_id in {old_manager, manager} - {None}:
        boss = db.get(Identity, boss_id)
        if boss:
            apply_birthright(rt, db, boss, p.id)
    rt.record(
        db,
        actor=p.id,
        action="jml.movimentacao",
        category="jml",
        target=identity.id,
        severity="aviso",
        message=(
            f"Movimentação de {identity.name}: {before['departamento']} -> {department}; "
            f"nascimento removido: {', '.join(birth['removidos']) or 'nenhum'}; "
            f"concedido: {', '.join(birth['concedidos']) or 'nenhum'}"
        ),
        details={"antes": before, "nascimento": birth},
        to=[identity.id],
    )
    campaign_id = None
    reviewer = identity.manager_id
    if reviewer:
        try:
            campaign = create_campaign(
                rt,
                db,
                None,
                None,
                f"Movimentação: {identity.name}",
                "movimentacao",
                identity.id,
                due_days=7,
                only_identity=identity.id,
                reviewer_override=reviewer,
                actor=p.id,
            )
            campaign_id = campaign.id
        except ServiceError:
            campaign_id = None  # nada alem do nascimento para revisar
    return {"identidade": identity.id, "nascimento": birth, "campanha": campaign_id}


def leaver(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    identity_id: str,
    reason: str,
    *,
    actor: str | None = None,
) -> dict[str, Any]:
    if guard is not None and p is not None:
        guard.require(db, p, "executar_jml")
    actor = actor or (p.id if p else "sistema")
    identity = db.get(Identity, identity_id)
    if identity is None:
        raise NotFound("identidade inexistente")
    if identity.status == "desligado":
        raise Conflict("identidade já está desligada")
    if identity.protected:
        raise Conflict(
            "persona protegida na demonstração pública: faça uma admissão, entre com ela "
            "em outro aparelho e desligue-a para ver a sessão cair ao vivo"
        )
    from .pam import end_everything_for  # import tardio: pam depende de iga

    identity.status = "desligado"
    identity.terminated_on = date.today()
    identity.updated_at = utcnow()
    db.flush()
    sessions = revoke_sessions(rt, db, identity.id, "desligamento", actor)
    pam_summary = end_everything_for(rt, db, identity.id, actor, "desligamento")

    cancelled = 0
    for request in db.scalars(
        select(AccessRequest).where(
            AccessRequest.beneficiary_id == identity.id, AccessRequest.status == "pendente"
        )
    ):
        request.status = "cancelado"
        request.decided_at = utcnow()
        for approval in db.scalars(select(Approval).where(Approval.request_id == request.id)):
            if approval.status == "aguardando":
                approval.status = "pulado"
        cancelled += 1

    revoked = []
    disabled: list[str] = []
    for assignment in list(
        db.scalars(
            select(Assignment).where(Assignment.identity_id == identity.id, Assignment.status == "ativo")
        )
    ):
        disabled += revoke_assignment(
            rt, db, actor, assignment, f"desligamento: {reason}", force=True, record=False
        )
        revoked.append(assignment.role_id or assignment.entitlement_id)
    disabled += deprovision_unused_accounts(db, identity, actor)
    disabled = sorted(set(disabled))

    moved_reports = []
    for report in direct_reports(db, identity.id):
        report.manager_id = identity.manager_id
        moved_reports.append(report.id)
    db.flush()
    if identity.manager_id:
        boss = db.get(Identity, identity.manager_id)
        if boss:
            apply_birthright(rt, db, boss, actor)

    summary = {
        "sessoes_encerradas": sessions,
        "acessos_revogados": revoked,
        "contas_desativadas": disabled,
        "pedidos_cancelados": cancelled,
        "equipe_realocada": moved_reports,
        **pam_summary,
    }
    rt.record(
        db,
        actor=actor,
        action="jml.desligamento",
        category="jml",
        target=identity.id,
        severity="aviso",
        message=(
            f"Desligamento de {identity.name}: {sessions} sessão(ões) derrubada(s), "
            f"{len(revoked)} acesso(s) revogado(s), {len(disabled)} conta(s) desativada(s), "
            f"{pam_summary['sessoes_privilegiadas_encerradas']} sessão(ões) privilegiada(s) encerrada(s)"
        ),
        details={"motivo": reason, **summary},
        to=[identity.id],
    )
    return summary


def expire_contractors(rt: Runtime, db: Session) -> list[str]:
    today = date.today()
    done = []
    for identity in db.scalars(
        select(Identity).where(
            Identity.status == "ativo",
            Identity.employment == "prestador",
            Identity.contract_end.is_not(None),
            Identity.contract_end < today,
            Identity.protected.is_(False),
        )
    ):
        leaver(rt, db, None, None, identity.id, "fim do contrato de prestação", actor="sistema")  # type: ignore[arg-type]
        done.append(identity.id)
    return done
