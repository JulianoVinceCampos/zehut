"""Governanca de identidade (IGA): catalogo, pedidos, aprovacoes, segregacao
de funcoes, campanhas de revisao e reconciliacao de contas."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..events import AUDIENCE_ALL
from ..models import (
    AccessRequest,
    Account,
    Application,
    Approval,
    Assignment,
    Campaign,
    Entitlement,
    Identity,
    ReviewItem,
    Role,
    SodRule,
    iso,
    utcnow,
)
from . import Conflict, NotFound, ServiceError
from .directory import (
    account_dict,
    app_catalog,
    deprovision_unused_accounts,
    effective_access,
    entitlement_catalog,
    provision_accounts,
    role_catalog,
    role_entitlement_map,
    sod_violations_for,
)
from .guard import Guard, Principal

if TYPE_CHECKING:
    from ..runtime import Runtime

DURATIONS = (None, 7, 30, 90)
HIDDEN_APPS = {"console-zehut"}  # o console so se ganha por papel, nao por direito avulso


# ---- catalogo ---------------------------------------------------------------


def catalog(db: Session) -> list[dict[str, Any]]:
    ents = entitlement_catalog(db)
    apps = app_catalog(db)
    role_map = role_entitlement_map(db)
    items: list[dict[str, Any]] = []
    for role in db.scalars(select(Role).where(Role.requestable.is_(True)).order_by(Role.name)):
        granted = role_map.get(role.id, [])
        items.append(
            {
                "tipo": "papel",
                "id": role.id,
                "nome": role.name,
                "descricao": role.description,
                "direitos": [{"id": e, "nome": ents[e].name} for e in granted if e in ents],
                "aplicacoes": sorted({apps[ents[e].app_id].name for e in granted if e in ents}),
                "privilegiado": any(ents[e].privileged for e in granted if e in ents),
                "risco": max((ents[e].risk for e in granted if e in ents), default=1),
            }
        )
    for ent in sorted(ents.values(), key=lambda e: (e.app_id, e.name)):
        if ent.app_id in HIDDEN_APPS:
            continue
        app = apps[ent.app_id]
        items.append(
            {
                "tipo": "direito",
                "id": ent.id,
                "nome": ent.name,
                "descricao": app.description,
                "direitos": [{"id": ent.id, "nome": ent.name}],
                "aplicacoes": [app.name],
                "aplicacao": app.id,
                "sensibilidade": app.sensitivity,
                "privilegiado": ent.privileged,
                "risco": ent.risk,
            }
        )
    return items


def _target(db: Session, kind: str, target_id: str) -> tuple[Role | None, Entitlement | None, list[str]]:
    if kind == "papel":
        role = db.get(Role, target_id)
        if role is None or not role.requestable:
            raise NotFound("papel inexistente ou fora do catálogo")
        return role, None, role_entitlement_map(db).get(role.id, [])
    if kind == "direito":
        ent = db.get(Entitlement, target_id)
        if ent is None or ent.app_id in HIDDEN_APPS:
            raise NotFound("direito inexistente ou fora do catálogo")
        return None, ent, [ent.id]
    raise ServiceError("tipo precisa ser 'papel' ou 'direito'")


def sod_conflicts(db: Session, holding: set[str], adding: set[str]) -> list[dict[str, Any]]:
    total = holding | adding
    out = []
    for rule in sod_violations_for(db, total):
        involved = (set(rule.side_a) | set(rule.side_b)) & adding
        if involved:
            out.append(
                {
                    "regra": rule.id,
                    "nome": rule.name,
                    "severidade": rule.severity,
                    "risco": rule.risk,
                    "lado_a": sorted(set(rule.side_a) & total),
                    "lado_b": sorted(set(rule.side_b) & total),
                }
            )
    return out


def request_risk(
    ents: list[Entitlement], apps: dict[str, Application], sod: list[dict[str, Any]], beneficiary: Identity
) -> int:
    score = max((e.risk for e in ents), default=1) * 10
    if any(e.privileged for e in ents):
        score += 15
    if any(apps[e.app_id].sensitivity > beneficiary.clearance for e in ents if e.app_id in apps):
        score += 10
    if any(e.app_id in apps and apps[e.app_id].department_id != beneficiary.department_id for e in ents):
        score += 10
    if sod:
        score += 30 if any(s["severidade"] == "alta" for s in sod) else 20
    if beneficiary.employment == "prestador":
        score += 5
    return min(score, 100)


def _admins(db: Session) -> list[str]:
    rows = db.scalars(
        select(Assignment.identity_id)
        .join(Identity, Identity.id == Assignment.identity_id)
        .where(Assignment.role_id == "admin-iam", Assignment.status == "ativo", Identity.status == "ativo")
    )
    return sorted(set(rows))


def _active(db: Session, identity_id: str | None) -> Identity | None:
    if not identity_id:
        return None
    ident = db.get(Identity, identity_id)
    return ident if ident is not None and ident.status == "ativo" else None


def _not_self(db: Session, approver: str | None, beneficiary: str) -> str | None:
    """Sobe na hierarquia ate achar alguem ativo que nao seja o beneficiario."""
    seen: set[str] = set()
    current = approver
    while current and current not in seen:
        seen.add(current)
        ident = _active(db, current)
        if ident is not None and ident.id != beneficiary:
            return ident.id
        nxt = db.get(Identity, current)
        current = nxt.manager_id if nxt else None
    return None


def approval_chain(
    db: Session, beneficiary: Identity, ents: list[Entitlement], sod: list[dict[str, Any]]
) -> list[tuple[str, str]]:
    apps = app_catalog(db)
    admins = [a for a in _admins(db) if a != beneficiary.id]
    chain: list[tuple[str, str]] = []

    manager = _not_self(db, beneficiary.manager_id, beneficiary.id) or (admins[0] if admins else None)
    if manager:
        chain.append(("gestor", manager))
    for app_id in sorted({e.app_id for e in ents}):
        app = apps[app_id]
        needs_owner = app.sensitivity >= 3 or any(e.privileged for e in ents if e.app_id == app_id)
        owner = _not_self(db, app.owner_id, beneficiary.id)
        if needs_owner and owner and owner not in [c[1] for c in chain]:
            chain.append(("dono", owner))
    if sod:
        security = next((a for a in admins if a not in [c[1] for c in chain]), None) or (
            admins[0] if admins else None
        )
        if security:
            chain.append(("seguranca", security))
    if not chain:
        raise ServiceError("não há aprovador ativo para este pedido")
    return chain


def preview(db: Session, p: Principal, kind: str, target_id: str) -> dict[str, Any]:
    _role, _ent, ent_ids = _target(db, kind, target_id)
    ents_all = entitlement_catalog(db)
    ents = [ents_all[e] for e in ent_ids if e in ents_all]
    holding = set(effective_access(db, p.id).entitlements)
    sod = sod_conflicts(db, holding, set(ent_ids))
    chain = approval_chain(db, p.identity, ents, sod)
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    return {
        "ja_possui": set(ent_ids) <= holding,
        "sod": sod,
        "risco": request_risk(ents, app_catalog(db), sod, p.identity),
        "etapas": [{"tipo": k, "aprovador": a, "aprovador_nome": names.get(a, a)} for k, a in chain],
    }


def create_request(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    kind: str,
    target_id: str,
    justification: str,
    duration_days: int | None,
) -> AccessRequest:
    guard.require(db, p, "solicitar_acesso")
    justification = (justification or "").strip()
    if len(justification) < 10:
        raise ServiceError("escreva uma justificativa com pelo menos 10 caracteres")
    if duration_days not in DURATIONS:
        raise ServiceError("duração precisa ser permanente, 7, 30 ou 90 dias")
    role, ent, ent_ids = _target(db, kind, target_id)
    duplicate = db.scalar(
        select(AccessRequest).where(
            AccessRequest.beneficiary_id == p.id,
            AccessRequest.status == "pendente",
            AccessRequest.role_id == (role.id if role else None),
            AccessRequest.entitlement_id == (ent.id if ent else None),
        )
    )
    if duplicate:
        raise Conflict(f"já existe o pedido #{duplicate.id} aguardando aprovação")
    access = effective_access(db, p.id)
    if role and role.id in access.roles or ent and ent.id in access.entitlements and not role:
        raise Conflict("você já tem esse acesso")
    ents_all = entitlement_catalog(db)
    ents = [ents_all[e] for e in ent_ids if e in ents_all]
    sod = sod_conflicts(db, set(access.entitlements), set(ent_ids))
    risk = request_risk(ents, app_catalog(db), sod, p.identity)
    chain = approval_chain(db, p.identity, ents, sod)

    request = AccessRequest(
        requester_id=p.id,
        beneficiary_id=p.id,
        role_id=role.id if role else None,
        entitlement_id=ent.id if ent else None,
        justification=justification[:1000],
        duration_days=duration_days,
        risk=risk,
        sod=sod,
        current_step=1,
    )
    db.add(request)
    db.flush()
    for step, (step_kind, approver) in enumerate(chain, start=1):
        db.add(Approval(request_id=request.id, step=step, kind=step_kind, approver_id=approver))
    label = role.name if role else (ent.name if ent else target_id)
    sod_note = f", conflito SoD: {', '.join(s['nome'] for s in sod)}" if sod else ""
    rt.record(
        db,
        actor=p.id,
        action="iga.pedido.criado",
        category="iga",
        target=f"pedido #{request.id}",
        severity="aviso" if sod else "info",
        message=f"{p.identity.name} pediu {label} (risco {risk}{sod_note}); aguardando {chain[0][1]}",
        details={"pedido": request.id, "etapas": chain, "sod": sod, "risco": risk},
        to=[chain[0][1]],
        data={"pedido": request.id},
    )
    return request


def request_dict(db: Session, request: AccessRequest, names: dict[str, str] | None = None) -> dict[str, Any]:
    names = names or {i.id: i.name for i in db.scalars(select(Identity))}
    ents = entitlement_catalog(db)
    roles = role_catalog(db)
    approvals = db.scalars(select(Approval).where(Approval.request_id == request.id).order_by(Approval.step))
    target_name = (
        roles[request.role_id].name
        if request.role_id and request.role_id in roles
        else ents[request.entitlement_id].name
        if request.entitlement_id and request.entitlement_id in ents
        else ""
    )
    return {
        "id": request.id,
        "tipo": "papel" if request.role_id else "direito",
        "alvo": request.role_id or request.entitlement_id,
        "alvo_nome": target_name,
        "beneficiario": request.beneficiary_id,
        "beneficiario_nome": names.get(request.beneficiary_id, request.beneficiary_id),
        "justificativa": request.justification,
        "duracao_dias": request.duration_days,
        "situacao": request.status,
        "risco": request.risk,
        "sod": request.sod,
        "etapa_atual": request.current_step,
        "criado_em": iso(request.created_at),
        "decidido_em": iso(request.decided_at),
        "etapas": [
            {
                "id": a.id,
                "etapa": a.step,
                "tipo": a.kind,
                "aprovador": a.approver_id,
                "aprovador_nome": names.get(a.approver_id, a.approver_id),
                "situacao": a.status,
                "decidido_em": iso(a.decided_at),
                "comentario": a.comment,
            }
            for a in approvals
        ],
    }


def my_requests(db: Session, identity_id: str) -> list[dict[str, Any]]:
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    rows = db.scalars(
        select(AccessRequest)
        .where(AccessRequest.beneficiary_id == identity_id)
        .order_by(AccessRequest.id.desc())
        .limit(50)
    )
    return [request_dict(db, r, names) for r in rows]


def pending_for(db: Session, identity_id: str) -> list[dict[str, Any]]:
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    rows = db.execute(
        select(Approval, AccessRequest)
        .join(AccessRequest, AccessRequest.id == Approval.request_id)
        .where(
            Approval.approver_id == identity_id,
            Approval.status == "aguardando",
            AccessRequest.status == "pendente",
            AccessRequest.current_step == Approval.step,
        )
        .order_by(AccessRequest.id)
    )
    return [{"aprovacao": a.id, "etapa": a.kind, **request_dict(db, r, names)} for a, r in rows]


def decide(
    rt: Runtime, db: Session, guard: Guard, p: Principal, approval_id: int, approve: bool, comment: str
) -> AccessRequest:
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise NotFound("aprovação inexistente")
    request = db.get(AccessRequest, approval.request_id)
    assert request is not None
    designated = (
        approval.approver_id == p.id
        and approval.status == "aguardando"
        and request.status == "pendente"
        and request.current_step == approval.step
    )
    guard.require(
        db,
        p,
        "aprovar_solicitacao",
        extra={"designado": designated, "proprio_beneficiario": request.beneficiary_id == p.id},
        message="você não é o aprovador desta etapa" if not designated else None,
    )
    now = utcnow()
    approval.status = "aprovado" if approve else "negado"
    approval.decided_at = now
    approval.comment = (comment or "").strip()[:500] or None
    beneficiary = db.get(Identity, request.beneficiary_id)
    assert beneficiary is not None
    if not approve:
        request.status = "negado"
        request.decided_at = now
        for later in db.scalars(
            select(Approval).where(Approval.request_id == request.id, Approval.step > approval.step)
        ):
            later.status = "pulado"
        rt.record(
            db,
            actor=p.id,
            action="iga.pedido.negado",
            category="iga",
            target=f"pedido #{request.id}",
            outcome="negado",
            message=f"{p.identity.name} negou o pedido #{request.id} de {beneficiary.name}",
            details={"pedido": request.id, "etapa": approval.kind, "comentario": approval.comment},
            to=[request.beneficiary_id],
            data={"pedido": request.id},
        )
        return request
    nxt = db.scalar(
        select(Approval).where(Approval.request_id == request.id, Approval.step == approval.step + 1)
    )
    if nxt is not None:
        request.current_step = nxt.step
        rt.record(
            db,
            actor=p.id,
            action="iga.pedido.etapa",
            category="iga",
            target=f"pedido #{request.id}",
            message=f"{p.identity.name} aprovou a etapa {approval.kind} do pedido #{request.id}; agora com {nxt.approver_id}",
            details={"pedido": request.id, "etapa": approval.kind, "proximo": nxt.approver_id},
            to=[request.beneficiary_id, nxt.approver_id],
            data={"pedido": request.id},
        )
        return request
    request.status = "aprovado"
    request.decided_at = now
    fulfill(rt, db, request, actor=p.id)
    return request


def fulfill(rt: Runtime, db: Session, request: AccessRequest, actor: str) -> Assignment:
    beneficiary = db.get(Identity, request.beneficiary_id)
    assert beneficiary is not None
    expires = utcnow() + timedelta(days=request.duration_days) if request.duration_days else None
    assignment = Assignment(
        identity_id=beneficiary.id,
        role_id=request.role_id,
        entitlement_id=request.entitlement_id,
        source="pedido",
        reason=request.justification[:300],
        granted_by=actor,
        expires_at=expires,
        request_id=request.id,
    )
    db.add(assignment)
    db.flush()
    created = provision_accounts(db, beneficiary, effective_access(db, beneficiary.id).apps)
    target = request.role_id or request.entitlement_id
    rt.record(
        db,
        actor=actor,
        action="iga.acesso.concedido",
        category="iga",
        target=f"{beneficiary.id} -> {target}",
        message=(
            f"Pedido #{request.id} aprovado: {beneficiary.name} recebeu {target}"
            + (f" até {expires:%d/%m}" if expires else "")
            + (f"; contas criadas em {', '.join(created)}" if created else "")
        ),
        details={"pedido": request.id, "atribuicao": assignment.id, "contas_criadas": created},
        to=[beneficiary.id],
        data={"pedido": request.id},
    )
    return assignment


def cancel(rt: Runtime, db: Session, p: Principal, request_id: int) -> AccessRequest:
    request = db.get(AccessRequest, request_id)
    if request is None or request.beneficiary_id != p.id:
        raise NotFound("pedido inexistente")
    if request.status != "pendente":
        raise Conflict("só dá para cancelar pedido pendente")
    request.status = "cancelado"
    request.decided_at = utcnow()
    for approval in db.scalars(select(Approval).where(Approval.request_id == request.id)):
        if approval.status == "aguardando":
            approval.status = "pulado"
    rt.record(
        db,
        actor=p.id,
        action="iga.pedido.cancelado",
        category="iga",
        target=f"pedido #{request.id}",
        message=f"{p.identity.name} cancelou o pedido #{request.id}",
    )
    return request


# ---- revogacao e expiracao ------------------------------------------------------


def revoke_assignment(
    rt: Runtime,
    db: Session,
    actor: str,
    assignment: Assignment,
    reason: str,
    *,
    force: bool = False,
    record: bool = True,
) -> list[str]:
    if assignment.status != "ativo":
        raise Conflict("este acesso já não está ativo")
    if assignment.protected and not force:
        raise Conflict(
            "acesso protegido na demonstração pública (as personas precisam dele); "
            "faça o teste com outra identidade"
        )
    assignment.status = "revogado"
    assignment.revoked_at = utcnow()
    assignment.revoked_by = actor
    assignment.revoke_reason = reason[:300]
    db.flush()
    identity = db.get(Identity, assignment.identity_id)
    assert identity is not None
    disabled = deprovision_unused_accounts(db, identity, actor)
    if record:
        rt.record(
            db,
            actor=actor,
            action="iga.acesso.revogado",
            category="iga",
            target=f"{identity.id} -> {assignment.role_id or assignment.entitlement_id}",
            severity="aviso",
            message=(
                f"{identity.name} perdeu {assignment.role_id or assignment.entitlement_id}: {reason}"
                + (f"; contas desativadas em {', '.join(disabled)}" if disabled else "")
            ),
            details={"atribuicao": assignment.id, "contas_desativadas": disabled},
            to=[identity.id],
        )
    return disabled


def expire_assignments(rt: Runtime, db: Session) -> int:
    now = utcnow()
    expired = list(
        db.scalars(
            select(Assignment).where(
                Assignment.status == "ativo",
                Assignment.expires_at.is_not(None),
                Assignment.expires_at <= now,
            )
        )
    )
    for assignment in expired:
        assignment.status = "expirado"
        assignment.revoked_at = now
        assignment.revoked_by = "sistema"
        assignment.revoke_reason = "prazo do acesso venceu"
        identity = db.get(Identity, assignment.identity_id)
        if identity:
            deprovision_unused_accounts(db, identity, "sistema")
        rt.record(
            db,
            actor="sistema",
            action="iga.acesso.expirado",
            category="iga",
            target=f"{assignment.identity_id} -> {assignment.role_id or assignment.entitlement_id}",
            message=f"Acesso temporário de {assignment.identity_id} venceu e foi removido",
            to=[assignment.identity_id],
        )
    return len(expired)


# ---- segregacao de funcoes ---------------------------------------------------


def sod_report(db: Session) -> dict[str, Any]:
    rules = list(db.scalars(select(SodRule).order_by(SodRule.id)))
    ents = entitlement_catalog(db)
    role_map = role_entitlement_map(db)
    violations = []
    for identity in db.scalars(select(Identity).order_by(Identity.name)):
        access = effective_access(db, identity.id, role_map)
        held = set(access.entitlements)
        for rule in sod_violations_for(db, held, rules):

            def side(values: list[str], access: Any = access, held: set[str] = held) -> list[dict[str, Any]]:
                return [
                    {
                        "direito": e,
                        "nome": ents[e].name if e in ents else e,
                        "via": [
                            {
                                "atribuicao": a.id,
                                "papel": a.role_id,
                                "origem": a.source,
                                "protegido": a.protected,
                            }
                            for a in access.entitlements[e]
                        ],
                    }
                    for e in values
                    if e in held
                ]

            violations.append(
                {
                    "identidade": identity.id,
                    "nome": identity.name,
                    "situacao": identity.status,
                    "regra": rule.id,
                    "regra_nome": rule.name,
                    "severidade": rule.severity,
                    "risco": rule.risk,
                    "lado_a": side(rule.side_a),
                    "lado_b": side(rule.side_b),
                }
            )
    return {
        "regras": [
            {
                "id": r.id,
                "nome": r.name,
                "severidade": r.severity,
                "lado_a": r.side_a,
                "lado_b": r.side_b,
                "risco": r.risk,
            }
            for r in rules
        ],
        "violacoes": violations,
    }


# ---- reconciliacao -----------------------------------------------------------


def reconciliation(db: Session, dormancy_days: int) -> dict[str, Any]:
    identities = {i.id: i for i in db.scalars(select(Identity))}
    apps = app_catalog(db)
    role_map = role_entitlement_map(db)
    access_apps: dict[str, set[str]] = {}
    orphans, dormant, excess = [], [], []
    for account in db.scalars(select(Account).where(Account.status == "ativa").order_by(Account.app_id)):
        item = account_dict(account, dormancy_days)
        item["aplicacao_nome"] = apps[account.app_id].name if account.app_id in apps else account.app_id
        owner = identities.get(account.identity_id or "")
        if owner is None:
            orphans.append({**item, "motivo": "sem identidade dona"})
            continue
        item["nome"] = owner.name
        if owner.status == "desligado":
            orphans.append({**item, "motivo": "identidade desligada no RH"})
            continue
        if owner.id not in access_apps:
            access_apps[owner.id] = effective_access(db, owner.id, role_map).apps
        if account.app_id not in access_apps[owner.id]:
            excess.append({**item, "motivo": "conta sem direito que a justifique"})
        elif item["dormente"]:
            dormant.append({**item, "motivo": f"sem uso há {item['dias_sem_uso']} dias"})
    return {"orfas": orphans, "dormentes": dormant, "excedentes": excess, "dormencia_dias": dormancy_days}


def disable_account(rt: Runtime, db: Session, p: Principal, account_id: int, reason: str) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise NotFound("conta inexistente")
    if account.status != "ativa":
        raise Conflict("a conta já está desativada")
    account.status = "desativada"
    account.disabled_at = utcnow()
    account.disabled_by = p.id
    rt.record(
        db,
        actor=p.id,
        action="iga.conta.desativada",
        category="iga",
        target=f"{account.app_id}/{account.username}",
        severity="aviso",
        message=f"{p.identity.name} desativou a conta {account.username} em {account.app_id}: {reason}",
        details={"conta": account.id, "motivo": reason},
    )
    return account


# ---- campanhas de revisao ----------------------------------------------------

SCOPES = {"privilegiados", "departamento", "aplicacao", "todos", "movimentacao"}


def _grants(assignment: Assignment, role_map: dict[str, list[str]]) -> list[str]:
    if assignment.entitlement_id:
        return [assignment.entitlement_id]
    return role_map.get(assignment.role_id or "", [])


def item_flags(
    db: Session,
    assignment: Assignment,
    identity: Identity,
    grants: list[str],
    ents: dict[str, Entitlement],
    apps: dict[str, Application],
    held: set[str],
    rules: list[SodRule],
    dormancy_days: int,
) -> tuple[list[str], int]:
    flags: list[str] = []
    score = 0
    if any(ents[e].privileged for e in grants if e in ents):
        flags.append("privilegiado")
        score += 30
    if any(e in (set(r.side_a) | set(r.side_b)) for r in sod_violations_for(db, held, rules) for e in grants):
        flags.append("conflito SoD")
        score += 30
    if identity.status != "ativo":
        flags.append(f"identidade {identity.status}")
        score += 40
    if any(e in ents and apps[ents[e].app_id].department_id != identity.department_id for e in grants):
        flags.append("fora do departamento")
        score += 15
    accounts = {a.app_id: a for a in db.scalars(select(Account).where(Account.identity_id == identity.id))}
    cutoff = utcnow() - timedelta(days=dormancy_days)
    for e in grants:
        if e in ents:
            acc = accounts.get(ents[e].app_id)
            if acc and acc.last_used_at and acc.last_used_at < cutoff:
                flags.append("conta dormente")
                score += 20
                break
    sensitivity = max((apps[ents[e].app_id].sensitivity for e in grants if e in ents), default=1)
    score += sensitivity * 5
    return flags, min(score, 100)


def _reviewer(
    db: Session,
    identity: Identity,
    grants: list[str],
    ents: dict[str, Entitlement],
    apps: dict[str, Application],
    fallback: list[str],
) -> str | None:
    manager = _not_self(db, identity.manager_id, identity.id)
    if manager:
        return manager
    for e in grants:
        if e in ents:
            owner = _not_self(db, apps[ents[e].app_id].owner_id, identity.id)
            if owner:
                return owner
    return next((a for a in fallback if a != identity.id), None)


def create_campaign(
    rt: Runtime,
    db: Session,
    guard: Guard | None,
    p: Principal | None,
    name: str,
    scope_kind: str,
    scope_value: str | None,
    due_days: int = 14,
    *,
    only_identity: str | None = None,
    reviewer_override: str | None = None,
    actor: str | None = None,
    record: bool = True,
) -> Campaign:
    if guard is not None and p is not None:
        guard.require(db, p, "gerenciar_campanhas")
    if scope_kind not in SCOPES:
        raise ServiceError(f"escopo precisa ser um de {sorted(SCOPES)}")
    name = (name or "").strip()
    if len(name) < 4:
        raise ServiceError("dê um nome à campanha")
    actor = actor or (p.id if p else "sistema")
    ents = entitlement_catalog(db)
    apps = app_catalog(db)
    role_map = role_entitlement_map(db)
    rules = list(db.scalars(select(SodRule)))
    admins = _admins(db)
    identities = {i.id: i for i in db.scalars(select(Identity))}
    if scope_kind == "departamento" and scope_value not in {i.department_id for i in identities.values()}:
        raise ServiceError("departamento inexistente")
    if scope_kind == "aplicacao" and scope_value not in apps:
        raise ServiceError("aplicação inexistente")

    query = select(Assignment).where(Assignment.status == "ativo", Assignment.source != "nascimento")
    if only_identity:
        query = query.where(Assignment.identity_id == only_identity)
    campaign = Campaign(
        name=name[:160],
        scope_kind=scope_kind,
        scope_value=scope_value,
        created_by=actor,
        due_at=utcnow() + timedelta(days=max(1, min(due_days, 90))),
    )
    db.add(campaign)
    db.flush()
    held_cache: dict[str, set[str]] = {}
    reviewers: set[str] = set()
    count = 0
    for assignment in db.scalars(query.order_by(Assignment.identity_id)):
        identity = identities[assignment.identity_id]
        grants = _grants(assignment, role_map)
        if scope_kind == "privilegiados" and not any(ents[e].privileged for e in grants if e in ents):
            continue
        if scope_kind == "departamento" and identity.department_id != scope_value:
            continue
        if scope_kind == "aplicacao" and not any(e.split(":", 1)[0] == scope_value for e in grants):
            continue
        if identity.id not in held_cache:
            held_cache[identity.id] = set(effective_access(db, identity.id, role_map).entitlements)
        flags, risk = item_flags(
            db, assignment, identity, grants, ents, apps, held_cache[identity.id], rules, rt.org.dormancy_days
        )
        reviewer = reviewer_override or _reviewer(db, identity, grants, ents, apps, admins)
        if reviewer is None or reviewer == identity.id:
            continue
        db.add(
            ReviewItem(
                campaign_id=campaign.id,
                assignment_id=assignment.id,
                identity_id=identity.id,
                reviewer_id=reviewer,
                risk=risk,
                flags=flags,
            )
        )
        reviewers.add(reviewer)
        count += 1
    if count == 0:
        db.rollback()
        raise ServiceError("nenhum acesso no escopo escolhido")
    if not record:
        return campaign
    rt.record(
        db,
        actor=actor,
        action="iga.campanha.aberta",
        category="iga",
        target=f"campanha #{campaign.id}",
        message=f"Campanha '{campaign.name}' aberta com {count} itens para {len(reviewers)} revisor(es)",
        details={"campanha": campaign.id, "itens": count, "revisores": sorted(reviewers)},
        to=sorted(reviewers),
        audience=AUDIENCE_ALL,
        data={"campanha": campaign.id},
    )
    return campaign


def _item_dict(
    db: Session,
    item: ReviewItem,
    names: dict[str, str],
    ents: dict[str, Entitlement],
    roles: dict[str, Role],
    role_map: dict[str, list[str]],
) -> dict[str, Any]:
    assignment = db.get(Assignment, item.assignment_id)
    assert assignment is not None
    grants = _grants(assignment, role_map)
    return {
        "id": item.id,
        "campanha": item.campaign_id,
        "identidade": item.identity_id,
        "nome": names.get(item.identity_id, item.identity_id),
        "revisor": item.reviewer_id,
        "revisor_nome": names.get(item.reviewer_id, item.reviewer_id),
        "acesso": assignment.role_id or assignment.entitlement_id,
        "acesso_nome": (
            roles[assignment.role_id].name
            if assignment.role_id in roles
            else ents[assignment.entitlement_id].name
            if assignment.entitlement_id in ents
            else ""
        ),
        "tipo": "papel" if assignment.role_id else "direito",
        "direitos": [{"id": e, "nome": ents[e].name if e in ents else e} for e in grants],
        "origem": assignment.source,
        "motivo_original": assignment.reason,
        "concedido_em": iso(assignment.granted_at),
        "protegido": assignment.protected,
        "situacao_atribuicao": assignment.status,
        "decisao": item.decision,
        "decidido_em": iso(item.decided_at),
        "comentario": item.comment,
        "risco": item.risk,
        "sinais": item.flags,
    }


def campaigns(db: Session) -> list[dict[str, Any]]:
    out = []
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    for c in db.scalars(select(Campaign).order_by(Campaign.id.desc())):
        items = list(db.scalars(select(ReviewItem).where(ReviewItem.campaign_id == c.id)))
        tally: dict[str, int] = defaultdict(int)
        for item in items:
            tally[item.decision] += 1
        out.append(
            {
                "id": c.id,
                "nome": c.name,
                "escopo": c.scope_kind,
                "valor": c.scope_value,
                "situacao": c.status,
                "criada_por": names.get(c.created_by, c.created_by),
                "criada_em": iso(c.created_at),
                "prazo": iso(c.due_at),
                "encerrada_em": iso(c.closed_at),
                "itens": len(items),
                "pendentes": tally["pendente"],
                "mantidos": tally["manter"],
                "revogados": tally["revogar"],
            }
        )
    return out


def campaign_items(
    db: Session, campaign_id: int | None = None, reviewer: str | None = None, only_pending: bool = False
) -> list[dict[str, Any]]:
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    ents = entitlement_catalog(db)
    roles = role_catalog(db)
    role_map = role_entitlement_map(db)
    query = select(ReviewItem).join(Campaign, Campaign.id == ReviewItem.campaign_id)
    if campaign_id is not None:
        query = query.where(ReviewItem.campaign_id == campaign_id)
    if reviewer is not None:
        query = query.where(ReviewItem.reviewer_id == reviewer, Campaign.status == "aberta")
    if only_pending:
        query = query.where(ReviewItem.decision == "pendente")
    rows = db.scalars(query.order_by(ReviewItem.risk.desc(), ReviewItem.id))
    return [_item_dict(db, i, names, ents, roles, role_map) for i in rows]


def review(
    rt: Runtime, db: Session, guard: Guard, p: Principal, item_id: int, decision: str, comment: str
) -> ReviewItem:
    if decision not in ("manter", "revogar"):
        raise ServiceError("decisão precisa ser 'manter' ou 'revogar'")
    item = db.get(ReviewItem, item_id)
    if item is None:
        raise NotFound("item de revisão inexistente")
    campaign = db.get(Campaign, item.campaign_id)
    assert campaign is not None
    designated = item.reviewer_id == p.id and item.decision == "pendente" and campaign.status == "aberta"
    guard.require(
        db,
        p,
        "revisar_acesso",
        extra={"designado": designated, "proprio_beneficiario": item.identity_id == p.id},
        message="este item não está com você ou já foi decidido" if not designated else None,
    )
    assignment = db.get(Assignment, item.assignment_id)
    assert assignment is not None
    comment = (comment or "").strip()[:500]
    if decision == "revogar" and assignment.status == "ativo":
        revoke_assignment(
            rt,
            db,
            p.id,
            assignment,
            f"revisão '{campaign.name}'" + (f": {comment}" if comment else ""),
            record=False,
        )
    item.decision = decision
    item.decided_at = utcnow()
    item.comment = comment or None
    pending = (
        len(
            list(
                db.scalars(
                    select(ReviewItem.id).where(
                        ReviewItem.campaign_id == campaign.id, ReviewItem.decision == "pendente"
                    )
                )
            )
        )
        - 1
    )
    identity = db.get(Identity, item.identity_id)
    rt.record(
        db,
        actor=p.id,
        action="iga.revisao.decidida",
        category="iga",
        target=f"campanha #{campaign.id} item #{item.id}",
        severity="aviso" if decision == "revogar" else "info",
        message=(
            f"{p.identity.name} {'revogou' if decision == 'revogar' else 'manteve'} "
            f"{assignment.role_id or assignment.entitlement_id} de {identity.name if identity else item.identity_id}"
            f" ({max(pending, 0)} pendente(s) na campanha)"
        ),
        details={"campanha": campaign.id, "item": item.id, "decisao": decision, "comentario": comment},
        to=[item.identity_id],
        data={"campanha": campaign.id},
    )
    return item


def close_campaign(rt: Runtime, db: Session, guard: Guard, p: Principal, campaign_id: int) -> Campaign:
    guard.require(db, p, "gerenciar_campanhas")
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise NotFound("campanha inexistente")
    if campaign.status != "aberta":
        raise Conflict("a campanha já está encerrada")
    pending = list(
        db.scalars(
            select(ReviewItem).where(ReviewItem.campaign_id == campaign.id, ReviewItem.decision == "pendente")
        )
    )
    campaign.status = "encerrada"
    campaign.closed_at = utcnow()
    rt.record(
        db,
        actor=p.id,
        action="iga.campanha.encerrada",
        category="iga",
        target=f"campanha #{campaign.id}",
        severity="aviso" if pending else "info",
        message=f"Campanha '{campaign.name}' encerrada"
        + (f" com {len(pending)} item(ns) sem decisão" if pending else ""),
        details={"campanha": campaign.id, "sem_decisao": [i.id for i in pending]},
    )
    return campaign
