"""Administracao das politicas Cedar: leitura, edicao validada com recarga a
quente, historico de versoes, simulador e matriz de acesso."""

from __future__ import annotations

import difflib
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..authz import CONTEXT_DEFAULTS, MODULES, PolicyError
from ..models import Application, Identity, PamTarget, PolicyModule, PolicyVersion, iso, utcnow
from . import NotFound, ServiceError
from .directory import (
    CONSOLE,
    CONSOLE_ENTITY,
    application_entity,
    effective_access,
    role_entitlement_map,
    target_entity,
    user_entities,
)
from .guard import Guard, Principal

if TYPE_CHECKING:
    from ..runtime import Runtime

_ACTIONS_BY_RESOURCE = {
    "Console": [
        "ver_painel",
        "ver_catalogo",
        "solicitar_acesso",
        "ver_identidades",
        "aprovar_solicitacao",
        "revisar_acesso",
        "gerenciar_campanhas",
        "executar_jml",
        "reconciliar_contas",
        "gerenciar_politicas",
        "ver_auditoria",
        "monitorar_sessoes",
        "encerrar_sessao",
        "restaurar_demo",
    ],
    "Aplicacao": ["acessar_aplicacao"],
    "AlvoPrivilegiado": [
        "solicitar_elevacao",
        "aprovar_elevacao",
        "autoaprovar_elevacao",
        "conectar",
        "retirar_segredo",
        "break_glass",
    ],
}


def _current(db: Session) -> list[PolicyModule]:
    return list(db.scalars(select(PolicyModule).order_by(PolicyModule.position)))


def modules(rt: Runtime, db: Session) -> list[dict[str, Any]]:
    out = []
    for module in _current(db):
        _combined, index, _errors = rt.engine.analyze([(module.id, module.text)])
        out.append(
            {
                "id": module.id,
                "nome": module.name,
                "texto": module.text,
                "versao": module.version,
                "origem": module.origin,
                "atualizado_em": iso(module.updated_at),
                "atualizado_por": module.updated_by,
                "politicas": [asdict(info) for info in index.values()],
            }
        )
    return out


def validate(rt: Runtime, db: Session, module_id: str, text: str) -> list[str]:
    modules_now = [(m.id, text if m.id == module_id else m.text) for m in _current(db)]
    if module_id not in dict(MODULES):
        return [f"módulo desconhecido: {module_id}"]
    _combined, _index, errors = rt.engine.analyze(modules_now)
    return errors


def save(
    rt: Runtime, db: Session, guard: Guard, p: Principal, module_id: str, text: str, note: str
) -> dict[str, Any]:
    guard.require(db, p, "gerenciar_politicas")
    module = db.get(PolicyModule, module_id)
    if module is None:
        raise NotFound("módulo de política inexistente")
    if text == module.text:
        raise ServiceError("nada mudou")
    candidate = [(m.id, text if m.id == module_id else m.text) for m in _current(db)]
    try:
        catalog = rt.engine.load(candidate)  # valida contra o esquema e so entao troca
    except PolicyError as exc:
        raise ServiceError("política recusada: " + " | ".join(exc.errors)) from exc
    diff = list(difflib.unified_diff(module.text.splitlines(), text.splitlines(), lineterm="", n=0))
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    module.text = text
    module.version += 1
    module.origin = "editada"
    module.updated_at = utcnow()
    module.updated_by = p.id
    db.add(
        PolicyVersion(
            module_id=module.id,
            version=module.version,
            text=text,
            author=p.id,
            note=(note or "").strip()[:300] or None,
        )
    )
    rt.record(
        db,
        actor=p.id,
        action="politica.alterada",
        category="politica",
        target=f"{module.id} v{module.version}",
        severity="aviso",
        message=f"{p.identity.name} publicou {module.name} v{module.version} (+{added} -{removed} linhas); {len(catalog)} políticas em vigor",
        details={"modulo": module.id, "versao": module.version, "diff": diff[:200], "nota": note},
    )
    return {"versao": module.version, "politicas_em_vigor": len(catalog)}


def history(db: Session, module_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PolicyVersion)
        .where(PolicyVersion.module_id == module_id)
        .order_by(PolicyVersion.version.desc())
    )
    return [
        {"versao": v.version, "autor": v.author, "em": iso(v.created_at), "nota": v.note, "texto": v.text}
        for v in rows
    ]


def restore_defaults(rt: Runtime, db: Session, guard: Guard, p: Principal) -> int:
    guard.require(db, p, "gerenciar_politicas")
    defaults = dict(rt.bundle.policies)
    rt.engine.load([(m.id, defaults.get(m.id, m.text)) for m in _current(db)])
    changed = 0
    for module in _current(db):
        if module.text != defaults.get(module.id, module.text):
            module.text = defaults[module.id]
            module.version += 1
            module.origin = "padrao"
            module.updated_at = utcnow()
            module.updated_by = p.id
            db.add(
                PolicyVersion(
                    module_id=module.id,
                    version=module.version,
                    text=module.text,
                    author=p.id,
                    note="padrão do repositório restaurado",
                )
            )
            changed += 1
    rt.record(
        db,
        actor=p.id,
        action="politica.restaurada",
        category="politica",
        severity="aviso",
        message=f"{p.identity.name} restaurou as políticas padrão ({changed} módulo(s) voltaram)",
    )
    return changed


# ---- simulador ---------------------------------------------------------------


def _coerce_context(raw: dict[str, Any]) -> dict[str, Any]:
    ctx: dict[str, Any] = {}
    for key, default in CONTEXT_DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        try:
            if isinstance(default, bool):
                ctx[key] = bool(value)
            elif isinstance(default, int):
                ctx[key] = int(value)
            else:
                ctx[key] = str(value)
        except (TypeError, ValueError) as exc:
            raise ServiceError(f"contexto.{key}: valor inválido") from exc
    return ctx


def options(db: Session) -> dict[str, Any]:
    return {
        "acoes": _ACTIONS_BY_RESOURCE,
        "pessoas": [
            {"id": i.id, "nome": i.name, "situacao": i.status}
            for i in db.scalars(select(Identity).order_by(Identity.name))
        ],
        "aplicacoes": [
            {"id": a.id, "nome": a.name} for a in db.scalars(select(Application).order_by(Application.name))
        ],
        "alvos": [
            {"id": t.id, "nome": t.name} for t in db.scalars(select(PamTarget).order_by(PamTarget.name))
        ],
        "contexto_padrao": CONTEXT_DEFAULTS,
    }


def evaluate(
    rt: Runtime,
    db: Session,
    guard: Guard,
    p: Principal,
    principal_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    if principal_id != p.id and not guard.can(db, p, "ver_identidades"):
        raise ServiceError("você só pode simular o próprio acesso")
    identity = db.get(Identity, principal_id)
    if identity is None:
        raise NotFound("identidade inexistente")
    if action not in _ACTIONS_BY_RESOURCE.get(resource_type, []):
        raise ServiceError(f"a ação {action} não se aplica a {resource_type}")
    entities = user_entities(db, identity)
    if resource_type == "Aplicacao":
        app = db.get(Application, resource_id)
        if app is None:
            raise NotFound("aplicação inexistente")
        entities += application_entity(app)
        ref = {"type": "Aplicacao", "id": app.id}
    elif resource_type == "AlvoPrivilegiado":
        target = db.get(PamTarget, resource_id)
        if target is None:
            raise NotFound("alvo inexistente")
        entities += target_entity(target)
        ref = {"type": "AlvoPrivilegiado", "id": target.id}
    else:
        entities += CONSOLE_ENTITY
        ref = CONSOLE
    decision = rt.engine.decide(
        {"type": "Usuario", "id": identity.id}, action, ref, _coerce_context(context), entities
    )
    result = decision.as_dict()
    result["entidades"] = entities
    return result


def matrix(rt: Runtime, db: Session) -> dict[str, Any]:
    """Quem acessa qual aplicacao num contexto tipico (MFA, horario comercial,
    rede corporativa, risco zero). Separa RBAC (tem direito) de ABAC (passa)."""
    apps = list(db.scalars(select(Application).order_by(Application.name)))
    role_map = role_entitlement_map(db)
    ctx = {**CONTEXT_DEFAULTS, "mfa": True, "hora": 10, "dia_semana": 3, "rede": "corporativa", "risco": 0}
    app_entities = {a.id: application_entity(a) for a in apps}
    rows = []
    for identity in db.scalars(
        select(Identity).where(Identity.status != "desligado").order_by(Identity.name)
    ):
        access = effective_access(db, identity.id, role_map)
        base = user_entities(db, identity, access)
        cells = []
        for app in apps:
            decision = rt.engine.decide(
                {"type": "Usuario", "id": identity.id},
                "acessar_aplicacao",
                {"type": "Aplicacao", "id": app.id},
                ctx,
                base + app_entities[app.id],
            )
            cells.append(
                {
                    "aplicacao": app.id,
                    "permitido": decision.allowed,
                    "tem_direito": app.id in access.apps,
                    "politicas": [r.id for r in decision.reasons],
                }
            )
        rows.append(
            {"identidade": identity.id, "nome": identity.name, "situacao": identity.status, "celulas": cells}
        )
    return {
        "aplicacoes": [{"id": a.id, "nome": a.name, "sensibilidade": a.sensitivity} for a in apps],
        "linhas": rows,
        "contexto": ctx,
    }
