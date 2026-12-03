"""Leitura, validacao e carga dos dados padrao (pasta docker/).

A validacao junta todos os problemas de uma vez, com arquivo e item, antes de
tocar no banco: um seed quebrado nunca deixa o sistema meio carregado.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .authz import MODULES
from .models import (
    AccessRequest,
    Account,
    Application,
    Approval,
    Assignment,
    AuthSession,
    Campaign,
    Credential,
    Department,
    Elevation,
    Entitlement,
    Identity,
    Meta,
    PamTarget,
    PolicyModule,
    PolicyVersion,
    PrivSession,
    ReviewItem,
    Role,
    RoleEntitlement,
    SessionEvent,
    SodRule,
    VaultSecret,
    utcnow,
)
from .security import Cipher, generate_password, hash_password
from .services.sandbox import SHELL_PROFILES, SQL_PROFILES

STATUSES = {"ativo", "afastado", "desligado"}
EMPLOYMENTS = {"empregado", "prestador"}
ENVIRONMENTS = {"producao", "homologacao"}
TARGET_KINDS = {"sql", "shell"}
SEVERITIES = {"alta", "media", "baixa"}
BIRTHRIGHT_KEYS = {"todos", "departamentos", "tem_subordinados"}
_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]{1,62}$")


class SeedError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("seed invalido:\n  - " + "\n  - ".join(errors))
        self.errors = errors


@dataclass
class SeedBundle:
    org: dict[str, Any]
    departments: list[dict[str, Any]]
    identities: list[dict[str, Any]]
    applications: list[dict[str, Any]]
    roles: list[dict[str, Any]]
    assignments: list[dict[str, Any]]
    accounts: dict[str, Any]
    sod: list[dict[str, Any]]
    pam: dict[str, Any]
    personas: dict[str, Any]
    policies: list[tuple[str, str]]
    schema: str
    scenario: dict[str, Any] = field(default_factory=dict)
    fingerprint: str = ""
    entitlement_ids: set[str] = field(default_factory=set)


def _load_yaml(path: Path, errors: list[str]) -> dict[str, Any]:
    if not path.is_file():
        errors.append(f"{path.name}: arquivo ausente")
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        errors.append(f"{path.name}: YAML invalido: {exc}")
        return {}
    if not isinstance(data, dict):
        errors.append(f"{path.name}: o documento precisa ser um mapa")
        return {}
    return data


def _as_list(data: dict[str, Any], key: str, fname: str, errors: list[str]) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        errors.append(f"{fname}: '{key}' precisa ser uma lista de itens")
        return []
    return value


def _date(value: Any, where: str, errors: list[str]) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{where}: data invalida '{value}' (use AAAA-MM-DD)")
        return None


def read_bundle(config_dir: Path) -> SeedBundle:
    errors: list[str] = []
    seed = config_dir / "seed"
    pol = config_dir / "policies"
    org_doc = _load_yaml(seed / "organizacao.yaml", errors)
    ident_doc = _load_yaml(seed / "identidades.yaml", errors)
    apps_doc = _load_yaml(seed / "aplicacoes.yaml", errors)
    roles_doc = _load_yaml(seed / "papeis.yaml", errors)
    assign_doc = _load_yaml(seed / "atribuicoes.yaml", errors)
    acc_doc = _load_yaml(seed / "contas.yaml", errors)
    sod_doc = _load_yaml(seed / "sod.yaml", errors)
    pam_doc = _load_yaml(seed / "pam.yaml", errors)
    persona_doc = _load_yaml(seed / "personas.yaml", errors)

    policies: list[tuple[str, str]] = []
    for module_id, _name in MODULES:
        path = pol / f"{module_id}.cedar"
        if path.is_file():
            policies.append((module_id, path.read_text(encoding="utf-8")))
        else:
            errors.append(f"policies/{module_id}.cedar: arquivo ausente")
    schema_path = pol / "esquema.cedarschema"
    schema = schema_path.read_text(encoding="utf-8") if schema_path.is_file() else ""
    if not schema:
        errors.append("policies/esquema.cedarschema: arquivo ausente")
    if errors:
        raise SeedError(errors)

    org = org_doc.get("empresa") or {}
    for key in ("nome", "dominio_email", "fuso_horario"):
        if not org.get(key):
            errors.append(f"organizacao.yaml: empresa.{key} e obrigatorio")
    for cidr in org.get("redes_corporativas") or []:
        try:
            ipaddress.ip_network(str(cidr), strict=False)
        except ValueError:
            errors.append(f"organizacao.yaml: rede invalida '{cidr}'")
    hours = org.get("horario_comercial") or {"inicio": 8, "fim": 19}
    if not (0 <= int(hours.get("inicio", 8)) < int(hours.get("fim", 19)) <= 24):
        errors.append("organizacao.yaml: horario_comercial precisa de 0 <= inicio < fim <= 24")
    org["horario_comercial"] = hours

    departments = _as_list(org_doc, "departamentos", "organizacao.yaml", errors)
    dept_ids = {str(d.get("id")) for d in departments}
    if len(dept_ids) != len(departments):
        errors.append("organizacao.yaml: id de departamento repetido")

    identities = _as_list(ident_doc, "identidades", "identidades.yaml", errors)
    ident_ids: set[str] = set()
    for item in identities:
        iid = str(item.get("id", ""))
        where = f"identidades.yaml [{iid or '?'}]"
        if not _ID.match(iid):
            errors.append(f"{where}: id precisa ser minusculo, sem espaco (ex.: ana.ribeiro)")
        if iid in ident_ids:
            errors.append(f"{where}: id repetido")
        ident_ids.add(iid)
        if not item.get("nome") or not item.get("cargo"):
            errors.append(f"{where}: nome e cargo sao obrigatorios")
        if item.get("departamento") not in dept_ids:
            errors.append(f"{where}: departamento '{item.get('departamento')}' nao existe")
        item.setdefault("situacao", "ativo")
        item.setdefault("vinculo", "empregado")
        if item["situacao"] not in STATUSES:
            errors.append(f"{where}: situacao precisa ser uma de {sorted(STATUSES)}")
        if item["vinculo"] not in EMPLOYMENTS:
            errors.append(f"{where}: vinculo precisa ser um de {sorted(EMPLOYMENTS)}")
        if item.get("nivel_acesso") not in (1, 2, 3, 4):
            errors.append(f"{where}: nivel_acesso precisa ser 1, 2, 3 ou 4")
        item["admissao"] = _date(item.get("admissao"), where, errors)
        item["fim_contrato"] = _date(item.get("fim_contrato"), where, errors)
        item["desligamento"] = _date(item.get("desligamento"), where, errors)
        if item["vinculo"] == "prestador" and not item["fim_contrato"]:
            errors.append(f"{where}: prestador precisa de fim_contrato")
    for item in identities:
        manager = item.get("gestor")
        if manager and manager not in ident_ids:
            errors.append(f"identidades.yaml [{item.get('id')}]: gestor '{manager}' nao existe")
        if manager == item.get("id"):
            errors.append(f"identidades.yaml [{item.get('id')}]: ninguem e gestor de si mesmo")
    managers = {str(i["id"]): i.get("gestor") for i in identities if i.get("id")}
    for start in managers:
        seen: set[str] = set()
        node: str | None = start
        while node:
            if node in seen:
                errors.append(f"identidades.yaml: ciclo de gestores passando por '{start}'")
                break
            seen.add(node)
            node = managers.get(node)

    applications = _as_list(apps_doc, "aplicacoes", "aplicacoes.yaml", errors)
    app_ids: set[str] = set()
    ent_ids: set[str] = set()
    for app in applications:
        aid = str(app.get("id", ""))
        where = f"aplicacoes.yaml [{aid or '?'}]"
        if not _ID.match(aid) or aid in app_ids:
            errors.append(f"{where}: id invalido ou repetido")
        app_ids.add(aid)
        if app.get("dono") not in ident_ids:
            errors.append(f"{where}: dono '{app.get('dono')}' nao existe")
        if app.get("departamento") not in dept_ids:
            errors.append(f"{where}: departamento '{app.get('departamento')}' nao existe")
        if app.get("sensibilidade") not in (1, 2, 3, 4):
            errors.append(f"{where}: sensibilidade precisa ser 1 a 4")
        app.setdefault("ambiente", "producao")
        if app["ambiente"] not in ENVIRONMENTS:
            errors.append(f"{where}: ambiente precisa ser producao ou homologacao")
        ents = app.get("direitos") or []
        if not ents:
            errors.append(f"{where}: aplicacao sem direitos")
        for ent in ents:
            full = f"{aid}:{ent.get('id')}"
            if full in ent_ids:
                errors.append(f"{where}: direito '{ent.get('id')}' repetido")
            ent_ids.add(full)
            if not ent.get("nome"):
                errors.append(f"{where}: direito '{ent.get('id')}' sem nome")
            if int(ent.get("risco", 1)) not in range(1, 6):
                errors.append(f"{where}: risco de '{ent.get('id')}' precisa ser 1 a 5")

    roles = _as_list(roles_doc, "papeis", "papeis.yaml", errors)
    role_ids: set[str] = set()
    for role in roles:
        rid = str(role.get("id", ""))
        where = f"papeis.yaml [{rid or '?'}]"
        if not _ID.match(rid) or rid in role_ids:
            errors.append(f"{where}: id invalido ou repetido")
        role_ids.add(rid)
        for ent in role.get("direitos") or []:
            if ent not in ent_ids:
                errors.append(f"{where}: direito '{ent}' nao existe (formato aplicacao:direito)")
        birth = role.get("nascimento")
        if birth is not None:
            if not isinstance(birth, dict) or not set(birth) <= BIRTHRIGHT_KEYS:
                errors.append(f"{where}: nascimento aceita so {sorted(BIRTHRIGHT_KEYS)}")
            else:
                for dept in birth.get("departamentos") or []:
                    if dept not in dept_ids:
                        errors.append(f"{where}: departamento '{dept}' nao existe")
    for required in ("colaborador", "gestor", "admin-iam", "auditor", "plantonista", "sre"):
        if required not in role_ids:
            errors.append(f"papeis.yaml: o papel '{required}' e usado pelas politicas e precisa existir")

    assignments = _as_list(assign_doc, "atribuicoes", "atribuicoes.yaml", errors)
    for item in assignments:
        where = f"atribuicoes.yaml [{item.get('identidade')} -> {item.get('papel') or item.get('direito')}]"
        if item.get("identidade") not in ident_ids:
            errors.append(f"{where}: identidade nao existe")
        if bool(item.get("papel")) == bool(item.get("direito")):
            errors.append(f"{where}: informe papel ou direito (um dos dois)")
        if item.get("papel") and item["papel"] not in role_ids:
            errors.append(f"{where}: papel nao existe")
        if item.get("direito") and item["direito"] not in ent_ids:
            errors.append(f"{where}: direito nao existe")

    for extra in acc_doc.get("contas_extras") or []:
        if extra.get("aplicacao") not in app_ids:
            errors.append(f"contas.yaml: aplicacao '{extra.get('aplicacao')}' nao existe")
        if extra.get("identidade") and extra["identidade"] not in ident_ids:
            errors.append(f"contas.yaml: identidade '{extra['identidade']}' nao existe")
    for adj in acc_doc.get("ultimo_uso") or []:
        if adj.get("aplicacao") not in app_ids:
            errors.append(f"contas.yaml: aplicacao '{adj.get('aplicacao')}' nao existe")

    sod = _as_list(sod_doc, "regras", "sod.yaml", errors)
    for rule in sod:
        where = f"sod.yaml [{rule.get('id')}]"
        if rule.get("severidade") not in SEVERITIES:
            errors.append(f"{where}: severidade precisa ser alta, media ou baixa")
        for side in ("lado_a", "lado_b"):
            values = rule.get(side) or []
            if not values:
                errors.append(f"{where}: {side} vazio")
            for ent in values:
                if ent not in ent_ids:
                    errors.append(f"{where}: direito '{ent}' nao existe")

    targets = _as_list(pam_doc, "alvos", "pam.yaml", errors)
    secret_ids: set[str] = set()
    target_ids: set[str] = set()
    for target in targets:
        where = f"pam.yaml [{target.get('id')}]"
        target_ids.add(str(target.get("id")))
        if target.get("tipo") not in TARGET_KINDS:
            errors.append(f"{where}: tipo precisa ser sql ou shell")
        profiles = SQL_PROFILES if target.get("tipo") == "sql" else SHELL_PROFILES
        target.setdefault("perfil", "pagamentos")
        if target["perfil"] not in profiles:
            errors.append(f"{where}: perfil precisa ser um de {list(profiles)}")
        if target.get("ambiente") not in ENVIRONMENTS:
            errors.append(f"{where}: ambiente invalido")
        if target.get("dono") not in ident_ids:
            errors.append(f"{where}: dono '{target.get('dono')}' nao existe")
        if target.get("departamento") not in dept_ids:
            errors.append(f"{where}: departamento nao existe")
        if target.get("sensibilidade") not in (1, 2, 3, 4):
            errors.append(f"{where}: sensibilidade precisa ser 1 a 4")
        for account in target.get("contas") or []:
            if account.get("id") in secret_ids:
                errors.append(f"{where}: conta '{account.get('id')}' repetida")
            secret_ids.add(str(account.get("id")))
    for flt in pam_doc.get("filtros_de_comando") or []:
        try:
            re.compile(str(flt.get("padrao")))
        except re.error as exc:
            errors.append(f"pam.yaml: filtro '{flt.get('padrao')}' nao compila: {exc}")

    personas = persona_doc
    if not personas.get("senha_demo"):
        errors.append("personas.yaml: senha_demo e obrigatoria")
    status_by_id = {str(i.get("id")): i.get("situacao") for i in identities}
    for persona in personas.get("personas") or []:
        user = persona.get("usuario")
        if user not in ident_ids:
            errors.append(f"personas.yaml: '{user}' nao existe em identidades.yaml")
        elif status_by_id.get(user) != "ativo":
            errors.append(f"personas.yaml: '{user}' precisa estar ativo")
        try:
            secret = str(persona.get("totp_demo", ""))
            base64.b32decode(secret + "=" * (-len(secret) % 8))
        except (binascii.Error, ValueError):
            errors.append(f"personas.yaml: totp_demo de '{user}' nao e base32 valido")

    scenario: dict[str, Any] = {}
    if (seed / "cenario.yaml").is_file():
        scenario = _load_yaml(seed / "cenario.yaml", errors)
        roles_by_id = {str(r.get("id")): r for r in roles}
        _check_scenario(scenario, ident_ids, status_by_id, roles_by_id, ent_ids, target_ids, dept_ids, errors)

    if errors:
        raise SeedError(errors)

    digest = hashlib.sha256()
    for path in sorted(config_dir.rglob("*")):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())

    return SeedBundle(
        org=org,
        departments=departments,
        identities=identities,
        applications=applications,
        roles=roles,
        assignments=assignments,
        accounts=acc_doc,
        sod=sod,
        pam=pam_doc,
        personas=personas,
        policies=policies,
        schema=schema,
        scenario=scenario,
        fingerprint=digest.hexdigest()[:16],
        entitlement_ids=ent_ids,
    )


_AGO = re.compile(r"^(\d{1,4})(m|h|d)$")
REQUEST_STATES = {"pendente", "aprovado", "negado"}
ELEVATION_STATES = {"pendente", "expirada", "revogada", "break-glass"}
CAMPAIGN_STATES = {"aberta", "encerrada"}


def parse_ago(value: Any) -> timedelta | None:
    """'30m', '5h', '2d' viram um intervalo; qualquer outra coisa, None."""
    match = _AGO.match(str(value or "").strip())
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    return (
        timedelta(minutes=amount) if unit == "m" else timedelta(hours=amount if unit == "h" else amount * 24)
    )


def _check_scenario(
    doc: dict[str, Any],
    ident_ids: set[str],
    status_by_id: dict[str, Any],
    roles: dict[str, dict[str, Any]],
    ent_ids: set[str],
    target_ids: set[str],
    dept_ids: set[str],
    errors: list[str],
) -> None:
    for item in doc.get("pedidos") or []:
        who = item.get("beneficiario")
        where = f"cenario.yaml [pedido de {who}]"
        if status_by_id.get(who) != "ativo":
            errors.append(f"{where}: beneficiario precisa existir e estar ativo")
        if bool(item.get("papel")) == bool(item.get("direito")):
            errors.append(f"{where}: informe papel ou direito (um dos dois)")
        if item.get("papel") and not (roles.get(item["papel"]) or {}).get("solicitavel"):
            errors.append(f"{where}: papel '{item['papel']}' nao existe ou nao esta no catalogo")
        if item.get("direito") and (
            item["direito"] not in ent_ids or item["direito"].startswith("console-zehut:")
        ):
            errors.append(f"{where}: direito '{item['direito']}' nao existe ou nao esta no catalogo")
        if item.setdefault("situacao", "pendente") not in REQUEST_STATES:
            errors.append(f"{where}: situacao precisa ser uma de {sorted(REQUEST_STATES)}")
        if item.get("duracao_dias") not in (None, 7, 30, 90):
            errors.append(f"{where}: duracao_dias precisa ser 7, 30 ou 90 (ou ficar de fora)")
        if len(str(item.get("justificativa") or "")) < 10:
            errors.append(f"{where}: justificativa precisa de pelo menos 10 caracteres")
        if parse_ago(item.get("ha")) is None:
            errors.append(f"{where}: ha precisa ser como 30m, 5h ou 2d")
    for item in doc.get("elevacoes") or []:
        who = item.get("pessoa")
        where = f"cenario.yaml [elevacao de {who} em {item.get('alvo')}]"
        if status_by_id.get(who) != "ativo":
            errors.append(f"{where}: pessoa precisa existir e estar ativa")
        if item.get("alvo") not in target_ids:
            errors.append(f"{where}: alvo nao existe em pam.yaml")
        if item.setdefault("situacao", "pendente") not in ELEVATION_STATES:
            errors.append(f"{where}: situacao precisa ser uma de {sorted(ELEVATION_STATES)}")
        if item["situacao"] != "break-glass" and item.get("nivel") not in ("leitura", "admin"):
            errors.append(f"{where}: nivel precisa ser leitura ou admin")
        if item.get("encerrada_por") and item["encerrada_por"] not in ident_ids:
            errors.append(f"{where}: encerrada_por nao existe")
        if not isinstance(item.get("sessao") or [], list):
            errors.append(f"{where}: sessao precisa ser uma lista de comandos")
        if item["situacao"] == "pendente" and item.get("sessao"):
            errors.append(f"{where}: elevacao pendente nao tem sessao")
        if len(str(item.get("justificativa") or "")) < 10:
            errors.append(f"{where}: justificativa precisa de pelo menos 10 caracteres")
        if parse_ago(item.get("ha")) is None:
            errors.append(f"{where}: ha precisa ser como 30m, 5h ou 2d")
    for item in doc.get("campanhas") or []:
        where = f"cenario.yaml [campanha {item.get('nome')}]"
        if item.get("escopo") not in ("privilegiados", "departamento", "todos"):
            errors.append(f"{where}: escopo precisa ser privilegiados, departamento ou todos")
        if item.get("escopo") == "departamento" and item.get("valor") not in dept_ids:
            errors.append(f"{where}: departamento '{item.get('valor')}' nao existe")
        if item.get("criada_por") not in ident_ids:
            errors.append(f"{where}: criada_por nao existe")
        if item.get("delegar_para") and status_by_id.get(item["delegar_para"]) != "ativo":
            errors.append(f"{where}: delegar_para precisa existir e estar ativo")
        if item.setdefault("situacao", "aberta") not in CAMPAIGN_STATES:
            errors.append(f"{where}: situacao precisa ser aberta ou encerrada")
        if parse_ago(item.get("ha")) is None:
            errors.append(f"{where}: ha precisa ser como 30m, 5h ou 2d")


# Tabelas apagadas numa restauracao. A trilha de auditoria fica: restaurar a
# demonstracao e um evento auditado como qualquer outro.
_RESET_ORDER = [
    SessionEvent,
    PrivSession,
    VaultSecret,
    Elevation,
    PamTarget,
    ReviewItem,
    Campaign,
    Approval,
    AccessRequest,
    Account,
    Assignment,
    RoleEntitlement,
    Role,
    SodRule,
    Entitlement,
    Application,
    AuthSession,
    Credential,
    PolicyVersion,
    PolicyModule,
    Identity,
    Department,
    Meta,
]


def birthright_matches(rule: dict[str, Any] | None, dept: str, has_reports: bool) -> bool:
    if not rule:
        return False
    if rule.get("todos"):
        return True
    if rule.get("tem_subordinados") and has_reports:
        return True
    return dept in (rule.get("departamentos") or [])


def _days_ago(days: int) -> Any:
    return utcnow() - timedelta(days=days)


def _stable_days(key: str, upper: int = 20) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % upper


def apply(
    db: Session, bundle: SeedBundle, cipher: Cipher, demo_password: str, keep_sessions: bool = True
) -> dict[str, int]:
    """Apaga o estado de dominio e recarrega o seed numa transacao so.

    Sessoes web abertas sobrevivem a restauracao quando a pessoa continua ativa
    no seed novo: quem clicou em "restaurar" nao e jogado para fora.
    """
    kept: list[dict[str, Any]] = []
    if keep_sessions:
        columns = [c.name for c in AuthSession.__table__.columns]
        kept = [
            {name: getattr(s, name) for name in columns}
            for s in db.scalars(select(AuthSession).where(AuthSession.revoked_at.is_(None)))
        ]
    for model in _RESET_ORDER:
        db.execute(delete(model))
    db.flush()

    db.add_all(Department(id=d["id"], name=d["nome"]) for d in bundle.departments)
    db.flush()

    domain = bundle.org["dominio_email"]
    personas = {p["usuario"]: p for p in bundle.personas.get("personas") or []}
    # Insere sem gestor e liga os gestores depois (a ordem do arquivo nao importa).
    for item in bundle.identities:
        db.add(
            Identity(
                id=item["id"],
                name=item["nome"],
                email=f"{item['id']}@{domain}",
                department_id=item["departamento"],
                title=item["cargo"],
                clearance=int(item["nivel_acesso"]),
                employment=item["vinculo"],
                status=item["situacao"],
                location=item.get("local") or "",
                hired_on=item.get("admissao"),
                contract_end=item.get("fim_contrato"),
                terminated_on=item.get("desligamento"),
                note=item.get("observacao"),
                protected=item["id"] in personas,
            )
        )
    db.flush()
    for item in bundle.identities:
        if item.get("gestor"):
            ident = db.get(Identity, item["id"])
            assert ident is not None
            ident.manager_id = item["gestor"]
    db.flush()

    password_hash = hash_password(demo_password)
    for user, persona in personas.items():
        db.add(
            Credential(
                identity_id=user,
                password_hash=password_hash,
                totp_secret_enc=cipher.encrypt(str(persona["totp_demo"]), aad=f"totp:{user}"),
                persona=True,
                tour=persona.get("roteiro"),
            )
        )

    active_ids = {i["id"] for i in bundle.identities if i["situacao"] == "ativo"}
    for row in kept:
        if row["identity_id"] in active_ids and row["identity_id"] in personas:
            db.add(AuthSession(**row))

    for app in bundle.applications:
        db.add(
            Application(
                id=app["id"],
                name=app["nome"],
                description=app.get("descricao") or "",
                owner_id=app["dono"],
                department_id=app["departamento"],
                sensitivity=int(app["sensibilidade"]),
                environment=app["ambiente"],
            )
        )
        for ent in app["direitos"]:
            db.add(
                Entitlement(
                    id=f"{app['id']}:{ent['id']}",
                    app_id=app["id"],
                    name=ent["nome"],
                    privileged=bool(ent.get("privilegiado")),
                    risk=int(ent.get("risco", 1)),
                )
            )
    db.flush()

    for role in bundle.roles:
        db.add(
            Role(
                id=role["id"],
                name=role["nome"],
                description=role.get("descricao") or "",
                kind=role.get("tipo") or "negocio",
                requestable=bool(role.get("solicitavel")),
                birthright=role.get("nascimento"),
            )
        )
    db.flush()
    for role in bundle.roles:
        for ent in role.get("direitos") or []:
            db.add(RoleEntitlement(role_id=role["id"], entitlement_id=ent))

    for rule in bundle.sod:
        db.add(
            SodRule(
                id=rule["id"],
                name=rule["nome"],
                severity=rule["severidade"],
                side_a=list(rule["lado_a"]),
                side_b=list(rule["lado_b"]),
                risk=rule.get("risco") or "",
            )
        )

    # Acesso de nascimento
    has_reports = {i.get("gestor") for i in bundle.identities if i.get("situacao") != "desligado"}
    count_assign = 0
    for item in bundle.identities:
        if item["situacao"] == "desligado":
            continue
        for role in bundle.roles:
            if birthright_matches(role.get("nascimento"), item["departamento"], item["id"] in has_reports):
                db.add(
                    Assignment(
                        identity_id=item["id"],
                        role_id=role["id"],
                        source="nascimento",
                        reason="Acesso de nascimento",
                        granted_by="sistema",
                        granted_at=_days_ago(_stable_days(item["id"] + role["id"], 300) + 30),
                    )
                )
                count_assign += 1
    for item in bundle.assignments:
        db.add(
            Assignment(
                identity_id=item["identidade"],
                role_id=item.get("papel"),
                entitlement_id=item.get("direito"),
                source="seed",
                reason=item.get("motivo"),
                protected=bool(item.get("protegido")),
                granted_by="carga-inicial",
                granted_at=_days_ago(_stable_days(str(item), 400) + 60),
            )
        )
        count_assign += 1
    db.flush()

    # Contas: uma por pessoa e aplicacao em que ela tem direito
    from .services.directory import effective_entitlements  # import tardio: evita ciclo

    ent_app = {e: e.split(":", 1)[0] for e in bundle.entitlement_ids}
    last_use = {
        (a["aplicacao"], a["usuario"]): int(a.get("dias_sem_uso", 0))
        for a in bundle.accounts.get("ultimo_uso") or []
    }
    count_acc = 0
    for item in bundle.identities:
        apps = {ent_app[e] for e in effective_entitlements(db, item["id"])}
        for app_id in sorted(apps):
            days = last_use.get((app_id, item["id"]), _stable_days(app_id + item["id"]))
            db.add(
                Account(
                    app_id=app_id,
                    username=item["id"],
                    identity_id=item["id"],
                    origin="provisionada",
                    created_at=_days_ago(days + 120),
                    last_used_at=_days_ago(days),
                )
            )
            count_acc += 1
    for extra in bundle.accounts.get("contas_extras") or []:
        days = int(extra.get("dias_sem_uso", 0))
        db.add(
            Account(
                app_id=extra["aplicacao"],
                username=extra["usuario"],
                identity_id=extra.get("identidade"),
                origin="legada",
                note=extra.get("observacao"),
                created_at=_days_ago(days + 200),
                last_used_at=_days_ago(days),
            )
        )
        count_acc += 1

    for target in bundle.pam.get("alvos") or []:
        db.add(
            PamTarget(
                id=target["id"],
                name=target["nome"],
                kind=target["tipo"],
                environment=target["ambiente"],
                sensitivity=int(target["sensibilidade"]),
                department_id=target["departamento"],
                owner_id=target["dono"],
                host=target.get("host") or "",
                max_minutes=int(target.get("duracao_maxima_min", 60)),
            )
        )
        db.flush()
        for account in target.get("contas") or []:
            db.add(
                VaultSecret(
                    id=account["id"],
                    target_id=target["id"],
                    account_name=account["conta"],
                    ciphertext=cipher.encrypt(generate_password(), aad=f"cofre:{account['id']}"),
                )
            )

    for position, (module_id, text) in enumerate(bundle.policies):
        name = dict(MODULES)[module_id]
        db.add(PolicyModule(id=module_id, name=name, position=position, text=text))
        db.flush()
        db.add(
            PolicyVersion(
                module_id=module_id, version=1, text=text, author="sistema", note="padrão do repositório"
            )
        )

    db.add(Meta(key="empresa", value={k: v for k, v in bundle.org.items() if k != "redes_corporativas"}))
    db.add(Meta(key="seed", value={"impressao": bundle.fingerprint, "carregado_em": utcnow().isoformat()}))
    db.flush()
    return {
        "identidades": len(bundle.identities),
        "aplicacoes": len(bundle.applications),
        "papeis": len(bundle.roles),
        "atribuicoes": count_assign,
        "contas": count_acc,
        "alvos_pam": len(bundle.pam.get("alvos") or []),
        "personas": len(personas),
    }
