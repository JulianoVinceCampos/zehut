"""Ponto de aplicacao de politica (PEP).

Toda rota que faz algo passa por aqui: monta as entidades e o contexto reais
da sessao, pergunta ao Cedar, publica a decisao no feed ao vivo e, se negou,
grava na trilha e interrompe com `Denied`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from ..authz import Decision
from ..models import Application, AuthSession, Identity, PamTarget, utcnow
from .directory import (
    CONSOLE,
    CONSOLE_ENTITY,
    EffectiveAccess,
    application_entity,
    effective_access,
    sod_violations_for,
    target_entity,
    user_entities,
)

if TYPE_CHECKING:
    from ..runtime import Runtime

MFA_VALIDITY = timedelta(hours=8)

CONSOLE_ACTIONS = [
    "ver_painel",
    "ver_catalogo",
    "solicitar_acesso",
    "ver_identidades",
    "gerenciar_campanhas",
    "executar_jml",
    "reconciliar_contas",
    "gerenciar_politicas",
    "ver_auditoria",
    "monitorar_sessoes",
    "encerrar_sessao",
    "restaurar_demo",
]


@dataclass
class Principal:
    identity: Identity
    session: AuthSession
    _access: EffectiveAccess | None = None
    _risk: tuple[int, list[dict[str, Any]]] | None = None
    decisions: list[Decision] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.identity.id

    @property
    def mfa(self) -> bool:
        return self.session.mfa_at is not None and utcnow() - self.session.mfa_at <= MFA_VALIDITY


class Denied(Exception):
    def __init__(self, decision: Decision, message: str | None = None) -> None:
        super().__init__(message or decision.explain())
        self.decision = decision
        self.message = message or decision.explain()

    @property
    def mfa_required(self) -> bool:
        return any(r.id == "guarda-producao-exige-mfa" for r in self.decision.reasons)


Resource = Application | PamTarget | None


class Guard:
    def __init__(self, rt: Runtime) -> None:
        self.rt = rt

    def access(self, db: Session, p: Principal) -> EffectiveAccess:
        if p._access is None:
            p._access = effective_access(db, p.id)
        return p._access

    def risk(self, db: Session, p: Principal) -> tuple[int, list[dict[str, Any]]]:
        if p._risk is not None:
            return p._risk
        factors: list[dict[str, Any]] = []
        if p.session.network == "externa":
            factors.append({"fator": "rede externa", "pontos": 10})
        if not self.rt.org.in_business_hours():
            factors.append({"fator": "fora do horário comercial", "pontos": 15})
        if p.identity.employment == "prestador":
            factors.append({"fator": "prestador de serviço", "pontos": 10})
        if not p.mfa:
            factors.append({"fator": "sessão sem MFA", "pontos": 20})
        failures = self.rt.throttle.recent_failures(p.id)
        if failures:
            factors.append(
                {"fator": f"{failures} falha(s) de login recentes", "pontos": min(5 * failures, 20)}
            )
        if sod_violations_for(db, set(self.access(db, p).entitlements)):
            factors.append({"fator": "conflito de segregação de funções ativo", "pontos": 15})
        score = min(sum(int(f["pontos"]) for f in factors), 100)
        p._risk = (score, factors)
        return p._risk

    def context(self, db: Session, p: Principal, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        now_local = self.rt.org.local_now()
        mfa_age = int((utcnow() - p.session.mfa_at).total_seconds() // 60) if p.session.mfa_at else 0
        ctx: dict[str, Any] = {
            "mfa": p.mfa,
            "mfa_idade_min": mfa_age,
            "hora": now_local.hour,
            "dia_semana": now_local.isoweekday(),
            "dispositivo": p.session.device,
            "rede": p.session.network,
            "risco": self.risk(db, p)[0],
        }
        ctx.update(extra or {})
        return ctx

    def decide(
        self,
        db: Session,
        p: Principal,
        action: str,
        resource: Resource = None,
        *,
        extra: dict[str, Any] | None = None,
        quiet: bool = False,
        audit_denial: bool = True,
    ) -> Decision:
        entities = user_entities(db, p.identity, self.access(db, p))
        if isinstance(resource, Application):
            entities += application_entity(resource)
            ref = {"type": "Aplicacao", "id": resource.id}
            label = resource.name
        elif isinstance(resource, PamTarget):
            entities += target_entity(resource)
            ref = {"type": "AlvoPrivilegiado", "id": resource.id}
            label = resource.name
        else:
            entities += CONSOLE_ENTITY
            ref = CONSOLE
            label = "console"
        decision = self.rt.engine.decide(
            {"type": "Usuario", "id": p.id}, action, ref, self.context(db, p, extra), entities
        )
        p.decisions.append(decision)
        if not quiet:
            summary = {k: decision.context.get(k) for k in ("mfa", "risco", "rede", "dispositivo", "hora")}
            self.rt.bus.publish(
                "authz.decisao",
                category="autorizacao",
                actor=p.id,
                outcome="permitido" if decision.allowed else "negado",
                severity="info" if decision.allowed else "aviso",
                message=f"{p.identity.name}: {action} em {label}: {decision.explain()}",
                data={
                    "acao": action,
                    "recurso": decision.resource,
                    "politicas": [r.id for r in decision.reasons],
                    "contexto": summary,
                    "microssegundos": decision.micros,
                },
            )
        if not decision.allowed and audit_denial and not quiet:
            self.rt.record(
                db,
                actor=p.id,
                action="authz.negado",
                category="autorizacao",
                target=decision.resource,
                outcome="negado",
                severity="aviso",
                message=f"{p.identity.name}: {action} em {label} negado",
                details={
                    "acao": action,
                    "politicas": [r.id for r in decision.reasons],
                    "erros": decision.errors,
                    "contexto": decision.context,
                },
                publish=False,
            )
        return decision

    def require(
        self,
        db: Session,
        p: Principal,
        action: str,
        resource: Resource = None,
        *,
        extra: dict[str, Any] | None = None,
        quiet: bool = False,
        message: str | None = None,
    ) -> Decision:
        decision = self.decide(db, p, action, resource, extra=extra, quiet=quiet)
        if not decision.allowed:
            raise Denied(decision, message)
        return decision

    def capabilities(self, db: Session, p: Principal) -> dict[str, bool]:
        return {
            action: self.decide(db, p, action, quiet=True, audit_denial=False).allowed
            for action in CONSOLE_ACTIONS
        }

    def can(self, db: Session, p: Principal, action: str) -> bool:
        return self.decide(db, p, action, quiet=True, audit_denial=False).allowed
