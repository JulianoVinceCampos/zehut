"""Ponto de decisao de politica (PDP) com Cedar.

O mesmo motor que a AWS usa no Verified Permissions, embutido no processo pelo
pacote `cedarpy`. As politicas ficam no banco, versionadas, e entram em vigor so
depois de validadas contra o esquema. Cada decisao devolve as politicas que a
determinaram, com o @id e a @descricao de cada uma.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import cedarpy

# Ordem de avaliacao e de exibicao dos modulos. No Cedar a ordem nao muda o
# resultado (forbid sempre vence), mas fixa os indices policyN -> @id.
MODULES: list[tuple[str, str]] = [
    ("rbac", "RBAC: papéis"),
    ("abac", "ABAC: atributos"),
    ("pam", "PAM: acesso privilegiado"),
    ("guardas", "Guardas (forbid)"),
]

CONTEXT_DEFAULTS: dict[str, Any] = {
    "mfa": False,
    "mfa_idade_min": 0,
    "hora": 12,
    "dia_semana": 3,
    "dispositivo": "desktop",
    "rede": "externa",
    "risco": 0,
    "elevacao_ativa": False,
    "nivel_elevacao": "",
    "duracao_min": 0,
    "designado": False,
    "proprio_beneficiario": False,
}

_POLICY_TOKEN = re.compile(r"\bpolicy(\d+)\b")


class PolicyError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class PolicyInfo:
    id: str
    module: str
    effect: str
    description: str


@dataclass
class Decision:
    allowed: bool
    reasons: list[PolicyInfo]
    errors: list[str]
    micros: int
    principal: str = ""
    action: str = ""
    resource: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return "permitir" if self.allowed else "negar"

    def explain(self) -> str:
        if self.errors:
            return "erro de avaliação: " + "; ".join(self.errors)
        if not self.reasons:
            return "nenhuma política concede este acesso (negação padrão)"
        names = ", ".join(r.id for r in self.reasons)
        return ("permitido por " if self.allowed else "negado por ") + names

    def as_dict(self) -> dict[str, Any]:
        return {
            "permitido": self.allowed,
            "decisao": self.label,
            "explicacao": self.explain(),
            "politicas": [asdict(r) for r in self.reasons],
            "erros": self.errors,
            "microssegundos": self.micros,
            "principal": self.principal,
            "acao": self.action,
            "recurso": self.resource,
            "contexto": self.context,
        }


def uid(kind: str, ident: str) -> dict[str, str]:
    return {"type": kind, "id": ident}


def entity_ref(kind: str, ident: str) -> dict[str, dict[str, str]]:
    return {"__entity": uid(kind, ident)}


class PolicyEngine:
    def __init__(self, schema_text: str) -> None:
        self.schema_text = schema_text
        try:
            self._schema = cedarpy.Schema.from_str(schema_text)
        except Exception as exc:  # o cedarpy levanta excecoes nativas variadas
            raise PolicyError([f"esquema invalido: {exc}"]) from exc
        self._lock = threading.Lock()
        self._policyset: Any = None
        self._index: dict[str, PolicyInfo] = {}
        self._catalog: list[PolicyInfo] = []

    # ---- carga e validacao ----------------------------------------------

    def analyze(self, modules: list[tuple[str, str]]) -> tuple[str, dict[str, PolicyInfo], list[str]]:
        errors: list[str] = []
        parts: list[str] = []
        infos: list[PolicyInfo] = []
        seen: dict[str, str] = {}
        for module_id, text in modules:
            if not text.strip():
                continue
            try:
                est = json.loads(cedarpy.policies_to_json_str(text))
            except Exception as exc:
                errors.append(f"{module_id}: erro de sintaxe: {str(exc).strip()}")
                continue
            if est.get("templates"):
                errors.append(f"{module_id}: templates de política não são suportados aqui")
            statics = est.get("staticPolicies", {})
            for key in sorted(statics, key=lambda k: int(k.removeprefix("policy"))):
                policy = statics[key]
                notes = policy.get("annotations") or {}
                pid = str(notes.get("id") or "")
                if not pid:
                    errors.append(f'{module_id}: toda política precisa de @id("...")')
                    pid = f"{module_id}-sem-id-{len(infos)}"
                elif pid in seen:
                    errors.append(f'{module_id}: @id "{pid}" repetido (já existe em {seen[pid]})')
                seen.setdefault(pid, module_id)
                infos.append(
                    PolicyInfo(pid, module_id, str(policy.get("effect")), str(notes.get("descricao", "")))
                )
            parts.append(text)
        combined = "\n\n".join(parts)
        index = {f"policy{i}": info for i, info in enumerate(infos)}
        if not errors:
            if not infos:
                errors.append("nenhuma política: tudo seria negado")
            else:
                result = cedarpy.validate_policies(combined, self.schema_text)
                if not result.validation_passed:
                    errors.extend(self._rename(str(e), index) for e in result.errors)
        return combined, index, errors

    def load(self, modules: list[tuple[str, str]]) -> list[PolicyInfo]:
        combined, index, errors = self.analyze(modules)
        if errors:
            raise PolicyError(errors)
        policyset = cedarpy.PolicySet.from_str(combined)
        with self._lock:
            self._policyset = policyset
            self._index = index
            self._catalog = list(index.values())
        return self._catalog

    @property
    def catalog(self) -> list[PolicyInfo]:
        with self._lock:
            return list(self._catalog)

    @staticmethod
    def _rename(message: str, index: dict[str, PolicyInfo]) -> str:
        def repl(match: re.Match[str]) -> str:
            info = index.get(match.group(0))
            return f'"{info.id}"' if info else match.group(0)

        return _POLICY_TOKEN.sub(repl, message)

    # ---- decisao ----------------------------------------------------------

    def decide(
        self,
        principal: dict[str, str],
        action: str,
        resource: dict[str, str],
        context: dict[str, Any],
        entities: list[dict[str, Any]],
    ) -> Decision:
        with self._lock:
            policyset, index = self._policyset, self._index
        if policyset is None:
            raise PolicyError(["políticas ainda não carregadas"])
        ctx = {**CONTEXT_DEFAULTS, **context}
        request = {
            "principal": principal,
            "action": uid("Action", action),
            "resource": resource,
            "context": ctx,
        }
        started = time.perf_counter_ns()
        result = cedarpy.is_authorized(request, policyset, entities, self._schema)
        micros = (time.perf_counter_ns() - started) // 1000
        reasons = [index.get(r, PolicyInfo(r, "?", "?", "")) for r in result.diagnostics.reasons]
        errors = [self._rename(str(e), index) for e in result.diagnostics.errors]
        return Decision(
            allowed=bool(result.allowed),
            reasons=reasons,
            errors=errors,
            micros=int(micros),
            principal=f'{principal["type"]}::"{principal["id"]}"',
            action=f'Action::"{action}"',
            resource=f'{resource["type"]}::"{resource["id"]}"',
            context=ctx,
        )
