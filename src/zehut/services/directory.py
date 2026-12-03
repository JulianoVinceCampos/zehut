"""Consultas ao diretorio: quem e quem, que acesso efetivo cada um tem e como
isso vira entidade Cedar."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..authz import entity_ref, uid
from ..models import (
    Account,
    Application,
    Assignment,
    Department,
    Entitlement,
    Identity,
    PamTarget,
    Role,
    RoleEntitlement,
    SodRule,
    iso,
    utcnow,
)


def active_assignments(db: Session, identity_id: str) -> list[Assignment]:
    return list(
        db.scalars(
            select(Assignment).where(Assignment.identity_id == identity_id, Assignment.status == "ativo")
        )
    )


def role_entitlement_map(db: Session) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = defaultdict(list)
    for row in db.scalars(select(RoleEntitlement)):
        mapping[row.role_id].append(row.entitlement_id)
    return mapping


@dataclass
class EffectiveAccess:
    roles: dict[str, list[Assignment]] = field(default_factory=lambda: defaultdict(list))
    entitlements: dict[str, list[Assignment]] = field(default_factory=lambda: defaultdict(list))

    @property
    def apps(self) -> set[str]:
        return {e.split(":", 1)[0] for e in self.entitlements}


def effective_access(
    db: Session, identity_id: str, role_map: dict[str, list[str]] | None = None
) -> EffectiveAccess:
    role_map = role_entitlement_map(db) if role_map is None else role_map
    access = EffectiveAccess()
    for assignment in active_assignments(db, identity_id):
        if assignment.role_id:
            access.roles[assignment.role_id].append(assignment)
            for ent in role_map.get(assignment.role_id, []):
                access.entitlements[ent].append(assignment)
        if assignment.entitlement_id:
            access.entitlements[assignment.entitlement_id].append(assignment)
    return access


def effective_entitlements(db: Session, identity_id: str) -> set[str]:
    return set(effective_access(db, identity_id).entitlements)


def direct_reports(db: Session, manager_id: str) -> list[Identity]:
    return list(
        db.scalars(
            select(Identity)
            .where(Identity.manager_id == manager_id, Identity.status != "desligado")
            .order_by(Identity.name)
        )
    )


def sod_violations_for(
    db: Session, entitlements: set[str], rules: list[SodRule] | None = None
) -> list[SodRule]:
    rules = list(db.scalars(select(SodRule))) if rules is None else rules
    return [rule for rule in rules if entitlements & set(rule.side_a) and entitlements & set(rule.side_b)]


# ---- entidades Cedar ----------------------------------------------------


def user_entities(
    db: Session, identity: Identity, access: EffectiveAccess | None = None
) -> list[dict[str, Any]]:
    access = access or effective_access(db, identity.id)
    parents = [uid("Papel", r) for r in sorted(access.roles)]
    parents += [uid("GrupoAplicacao", f"app-{a}") for a in sorted(access.apps)]
    user = {
        "uid": uid("Usuario", identity.id),
        "attrs": {
            "departamento": identity.department_id,
            "cargo": identity.title,
            "nivel_acesso": int(identity.clearance),
            "vinculo": identity.employment,
            "situacao": identity.status,
            "local": identity.location or "",
            "gestor": identity.manager_id or "",
        },
        "parents": parents,
    }
    groups = [{"uid": p, "attrs": {}, "parents": []} for p in parents]
    return [user, *groups]


def application_entity(app: Application) -> list[dict[str, Any]]:
    group = uid("GrupoAplicacao", f"app-{app.id}")
    return [
        {
            "uid": uid("Aplicacao", app.id),
            "attrs": {
                "departamento": app.department_id,
                "sensibilidade": int(app.sensitivity),
                "ambiente": app.environment,
                "dono": app.owner_id,
                "grupo_acesso": entity_ref("GrupoAplicacao", f"app-{app.id}"),
            },
            "parents": [],
        },
        {"uid": group, "attrs": {}, "parents": []},
    ]


def target_entity(target: PamTarget) -> list[dict[str, Any]]:
    return [
        {
            "uid": uid("AlvoPrivilegiado", target.id),
            "attrs": {
                "departamento": target.department_id,
                "sensibilidade": int(target.sensitivity),
                "ambiente": target.environment,
                "tipo": target.kind,
                "dono": target.owner_id,
            },
            "parents": [],
        }
    ]


CONSOLE = uid("Console", "zehut")
CONSOLE_ENTITY: list[dict[str, Any]] = [{"uid": CONSOLE, "attrs": {}, "parents": []}]


# ---- serializacao -------------------------------------------------------


def identity_brief(identity: Identity, departments: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "id": identity.id,
        "nome": identity.name,
        "cargo": identity.title,
        "departamento": identity.department_id,
        "departamento_nome": (departments or {}).get(identity.department_id, identity.department_id),
        "situacao": identity.status,
        "vinculo": identity.employment,
        "nivel_acesso": identity.clearance,
        "gestor": identity.manager_id,
        "local": identity.location,
        "email": identity.email,
        "protegida": identity.protected,
    }


def department_names(db: Session) -> dict[str, str]:
    return {d.id: d.name for d in db.scalars(select(Department))}


def entitlement_catalog(db: Session) -> dict[str, Entitlement]:
    return {e.id: e for e in db.scalars(select(Entitlement))}


def app_catalog(db: Session) -> dict[str, Application]:
    return {a.id: a for a in db.scalars(select(Application))}


def role_catalog(db: Session) -> dict[str, Role]:
    return {r.id: r for r in db.scalars(select(Role))}


def describe_access(db: Session, identity_id: str) -> dict[str, Any]:
    ents = entitlement_catalog(db)
    apps = app_catalog(db)
    roles = role_catalog(db)
    access = effective_access(db, identity_id)

    def source(a: Assignment) -> dict[str, Any]:
        return {
            "atribuicao": a.id,
            "origem": a.source,
            "papel": a.role_id,
            "concedido_em": iso(a.granted_at),
            "concedido_por": a.granted_by,
            "expira_em": iso(a.expires_at),
            "motivo": a.reason,
            "protegido": a.protected,
        }

    return {
        "papeis": [
            {
                "id": rid,
                "nome": roles[rid].name if rid in roles else rid,
                "origens": [source(a) for a in items],
            }
            for rid, items in sorted(access.roles.items())
        ],
        "direitos": [
            {
                "id": eid,
                "nome": ents[eid].name if eid in ents else eid,
                "aplicacao": eid.split(":", 1)[0],
                "aplicacao_nome": apps[eid.split(":", 1)[0]].name if eid.split(":", 1)[0] in apps else "",
                "privilegiado": bool(ents[eid].privileged) if eid in ents else False,
                "risco": ents[eid].risk if eid in ents else 0,
                "origens": [source(a) for a in items],
            }
            for eid, items in sorted(access.entitlements.items())
        ],
    }


def accounts_of(db: Session, identity_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(select(Account).where(Account.identity_id == identity_id).order_by(Account.app_id))
    return [account_dict(a) for a in rows]


def account_dict(a: Account, dormancy_days: int = 90) -> dict[str, Any]:
    idle = (utcnow() - a.last_used_at).days if a.last_used_at else None
    return {
        "id": a.id,
        "aplicacao": a.app_id,
        "usuario": a.username,
        "identidade": a.identity_id,
        "situacao": a.status,
        "origem": a.origin,
        "criada_em": iso(a.created_at),
        "ultimo_uso": iso(a.last_used_at),
        "dias_sem_uso": idle,
        "dormente": idle is not None and idle > dormancy_days,
        "observacao": a.note,
    }


def provision_accounts(db: Session, identity: Identity, app_ids: set[str]) -> list[str]:
    """Cria ou reativa a conta da pessoa em cada aplicacao. Devolve as criadas."""
    created: list[str] = []
    for app_id in sorted(app_ids):
        account = db.scalar(select(Account).where(Account.app_id == app_id, Account.username == identity.id))
        if account is None:
            db.add(
                Account(
                    app_id=app_id,
                    username=identity.id,
                    identity_id=identity.id,
                    origin="provisionada",
                    last_used_at=utcnow(),
                )
            )
            created.append(app_id)
        elif account.status != "ativa":
            account.status = "ativa"
            account.disabled_at = None
            account.disabled_by = None
            created.append(app_id)
    db.flush()
    return created


def deprovision_unused_accounts(db: Session, identity: Identity, actor: str) -> list[str]:
    """Desativa contas em aplicacoes onde a pessoa nao tem mais nenhum direito."""
    still = effective_access(db, identity.id).apps
    disabled: list[str] = []
    for account in db.scalars(
        select(Account).where(Account.identity_id == identity.id, Account.status == "ativa")
    ):
        if account.app_id not in still:
            account.status = "desativada"
            account.disabled_at = utcnow()
            account.disabled_by = actor
            disabled.append(account.app_id)
    db.flush()
    return disabled


def dormant_cutoff(days: int) -> Any:
    return utcnow() - timedelta(days=days)
