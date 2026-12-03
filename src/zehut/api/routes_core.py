"""Autenticacao, perfil da sessao, painel, diretorio e feed ao vivo."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import __version__
from ..events import visible_to
from ..models import (
    AccessRequest,
    Application,
    AuditEvent,
    Credential,
    Elevation,
    Identity,
    iso,
)
from ..security import otpauth_uri
from ..services import NotFound, auth, dashboard
from ..services.directory import (
    accounts_of,
    application_entity,
    department_names,
    describe_access,
    direct_reports,
    effective_access,
    entitlement_catalog,
    identity_brief,
    user_entities,
)
from ..services.guard import Guard, Principal
from .deps import COOKIE, client_ip, current, get_db, get_guard, get_rt

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    usuario: str = Field(max_length=64)
    senha: str = Field(max_length=200)


class MfaIn(BaseModel):
    codigo: str = Field(min_length=6, max_length=8)


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    rt = get_rt(request)
    return {
        "status": "ok",
        "versao": __version__,
        "politicas": len(rt.engine.catalog),
        "assinantes_ao_vivo": rt.bus.subscriber_count,
        "origem_das_chaves": rt.settings.keys_source,
        "seed": rt.bundle.fingerprint,
    }


@router.get("/meta")
def meta(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    rt = get_rt(request)
    names = department_names(db)
    personas = []
    for credential in db.scalars(select(Credential).where(Credential.persona.is_(True))):
        identity = db.get(Identity, credential.identity_id)
        if identity is None:
            continue
        secret = auth.totp_secret(rt, db, identity.id)
        personas.append(
            {
                "usuario": identity.id,
                "nome": identity.name,
                "cargo": identity.title,
                "departamento": names.get(identity.department_id, identity.department_id),
                "vinculo": identity.employment,
                "roteiro": credential.tour,
                "totp_demo": secret,
            }
        )
    order = [p["usuario"] for p in rt.bundle.personas.get("personas") or []]
    personas.sort(key=lambda p: order.index(p["usuario"]) if p["usuario"] in order else 99)
    return {
        "empresa": rt.org.name,
        "aviso": rt.org.notice,
        "senha_demo": rt.demo_password,
        "personas": personas,
        "versao": __version__,
        "fuso": str(rt.org.tz),
        "horario_comercial": [rt.org.business_start, rt.org.business_end],
    }


@router.get("/meta/totp/{usuario}.svg")
def totp_qr(usuario: str, request: Request, db: Session = Depends(get_db)) -> Response:
    rt = get_rt(request)
    credential = db.get(Credential, usuario)
    if credential is None or not credential.persona:
        raise HTTPException(status_code=404, detail="só as personas de demonstração têm QR público")
    secret = auth.totp_secret(rt, db, usuario)
    assert secret is not None
    qr = segno.make(otpauth_uri(secret, usuario, f"zehut {rt.org.name}"), error="m")
    svg = qr.svg_inline(scale=5, dark="#0b1220", light="#ffffff", border=2)
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


def _set_cookie(response: Response, token: str, request: Request) -> None:
    rt = get_rt(request)
    response.set_cookie(
        COOKIE,
        token,
        max_age=rt.settings.session_ttl_s,
        httponly=True,
        secure=rt.settings.secure_cookies,
        samesite="lax",
        path="/",
    )


@router.post("/auth/login")
def login(
    body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> dict[str, Any]:
    rt = get_rt(request)
    token, session, identity = auth.login(
        rt, db, body.usuario, body.senha, client_ip(request), request.headers.get("user-agent", "")
    )
    _set_cookie(response, token, request)
    return {
        "usuario": identity.id,
        "nome": identity.name,
        "dispositivo": session.device,
        "rede": session.network,
    }


@router.post("/auth/logout")
def logout(
    request: Request, response: Response, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, bool]:
    auth.logout(get_rt(request), db, p)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/mfa")
def mfa(
    body: MfaIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current)
) -> dict[str, Any]:
    auth.verify_mfa(get_rt(request), db, p, body.codigo, client_ip(request))
    return {"mfa": True, "validado_em": iso(p.session.mfa_at)}


@router.get("/me")
def me(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    access = guard.access(db, p)
    score, factors = guard.risk(db, p)
    credential = db.get(Credential, p.id)
    return {
        "identidade": identity_brief(p.identity, department_names(db)),
        "papeis": sorted(access.roles),
        "aplicacoes": sorted(access.apps),
        "pode": guard.capabilities(db, p),
        "sessao": {
            "mfa": p.mfa,
            "mfa_em": iso(p.session.mfa_at),
            "dispositivo": p.session.device,
            "rede": p.session.network,
            "ip": p.session.ip,
            "inicio": iso(p.session.created_at),
            "expira_em": iso(p.session.expires_at),
        },
        "risco": {"pontos": score, "fatores": factors},
        "persona": bool(credential and credential.persona),
        "tem_mfa": bool(credential and credential.totp_secret_enc),
    }


@router.get("/dashboard")
def get_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "ver_painel", quiet=True)
    return dashboard.dashboard(get_rt(request), db, guard, p)


def _sees_everyone(db: Session, guard: Guard, p: Principal) -> bool:
    roles = guard.access(db, p).roles
    return "admin-iam" in roles or "auditor" in roles


@router.get("/identities")
def identities(
    q: str = "",
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    guard.require(db, p, "ver_identidades", quiet=True)
    names = department_names(db)
    if _sees_everyone(db, guard, p):
        rows = list(db.scalars(select(Identity).order_by(Identity.name)))
        scope = "todos"
    else:
        rows = [p.identity, *direct_reports(db, p.id)]
        scope = "minha equipe"
    term = q.strip().lower()
    if term:
        rows = [i for i in rows if term in i.name.lower() or term in i.id or term in i.title.lower()]
    catalog = entitlement_catalog(db)
    out = []
    for ident in rows:
        brief = identity_brief(ident, names)
        access = effective_access(db, ident.id)
        brief["papeis"] = sorted(access.roles)
        brief["direitos"] = len(access.entitlements)
        brief["privilegiados"] = sum(1 for e in access.entitlements if e in catalog and catalog[e].privileged)
        out.append(brief)
    return {"escopo": scope, "identidades": out}


@router.get("/identities/{identity_id}")
def identity_detail(
    identity_id: str,
    request: Request,
    db: Session = Depends(get_db),
    p: Principal = Depends(current),
    guard: Guard = Depends(get_guard),
) -> dict[str, Any]:
    rt = get_rt(request)
    ident = db.get(Identity, identity_id)
    if ident is None:
        raise NotFound("identidade inexistente")
    if identity_id != p.id:
        guard.require(db, p, "ver_identidades", quiet=True)
        if not _sees_everyone(db, guard, p) and ident.manager_id != p.id:
            raise NotFound("identidade fora da sua equipe")
    names = department_names(db)
    access = effective_access(db, ident.id)
    entities = user_entities(db, ident, access)
    ctx = {"mfa": True, "hora": 10, "dia_semana": 3, "rede": "corporativa", "risco": 0}
    apps = []
    for app in db.scalars(select(Application).order_by(Application.name)):
        decision = rt.engine.decide(
            {"type": "Usuario", "id": ident.id},
            "acessar_aplicacao",
            {"type": "Aplicacao", "id": app.id},
            ctx,
            entities + application_entity(app),
        )
        apps.append(
            {
                "aplicacao": app.id,
                "nome": app.name,
                "sensibilidade": app.sensitivity,
                "tem_direito": app.id in access.apps,
                "permitido": decision.allowed,
                "explicacao": decision.explain(),
            }
        )
    events = db.scalars(
        select(AuditEvent)
        .where(or_(AuditEvent.actor == ident.id, AuditEvent.target.like(f"%{ident.id}%")))
        .order_by(AuditEvent.seq.desc())
        .limit(25)
    )
    manager = db.get(Identity, ident.manager_id) if ident.manager_id else None
    return {
        "identidade": {
            **identity_brief(ident, names),
            "gestor_nome": manager.name if manager else None,
            "admissao": iso(ident.hired_on),
            "fim_contrato": iso(ident.contract_end),
            "desligamento": iso(ident.terminated_on),
            "observacao": ident.note,
            "origem": ident.origin,
        },
        "equipe": [identity_brief(r, names) for r in direct_reports(db, ident.id)],
        "acesso": describe_access(db, ident.id),
        "contas": accounts_of(db, ident.id),
        "aplicacoes": apps,
        "pedidos": [
            {
                "id": r.id,
                "situacao": r.status,
                "alvo": r.role_id or r.entitlement_id,
                "criado_em": iso(r.created_at),
            }
            for r in db.scalars(
                select(AccessRequest)
                .where(AccessRequest.beneficiary_id == ident.id)
                .order_by(AccessRequest.id.desc())
                .limit(10)
            )
        ],
        "elevacoes": [
            {
                "id": e.id,
                "alvo": e.target_id,
                "nivel": e.level,
                "situacao": e.status,
                "solicitado_em": iso(e.requested_at),
            }
            for e in db.scalars(
                select(Elevation)
                .where(Elevation.identity_id == ident.id)
                .order_by(Elevation.id.desc())
                .limit(10)
            )
        ],
        "eventos": [
            {"seq": e.seq, "em": iso(e.at), "acao": e.action, "mensagem": e.message, "resultado": e.outcome}
            for e in events
        ],
    }


@router.get("/online")
def who_is_online(db: Session = Depends(get_db), p: Principal = Depends(current)) -> list[dict[str, Any]]:
    names = {i.id: i.name for i in db.scalars(select(Identity))}
    seen: dict[str, dict[str, Any]] = {}
    for s in auth.online(db):
        item = seen.setdefault(
            s.identity_id,
            {
                "identidade": s.identity_id,
                "nome": names.get(s.identity_id, s.identity_id),
                "dispositivos": set(),
                "mfa": False,
            },
        )
        item["dispositivos"].add(s.device)
        item["mfa"] = item["mfa"] or s.mfa_at is not None
    return [{**v, "dispositivos": sorted(v["dispositivos"])} for v in seen.values()]


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    rt = get_rt(request)
    guard = get_guard(request)
    token = request.cookies.get(COOKIE)

    def resolve() -> tuple[str, bool] | None:
        db = rt.db.session()
        try:
            principal = auth.resolve(rt, db, token)
            if principal is None:
                return None
            return principal.id, guard.can(db, principal, "monitorar_sessoes")
        finally:
            db.close()

    info = await asyncio.to_thread(resolve)
    if info is None:
        raise HTTPException(status_code=401, detail="sessão inexistente ou expirada")
    identity_id, privileged = info

    def still_valid() -> bool:
        return resolve() is not None

    def fmt(event: dict[str, Any]) -> str:
        return f"id: {event['id']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

    async def events() -> AsyncIterator[str]:
        sub = rt.bus.open()
        try:
            yield "retry: 3000\n\n"
            for event in rt.bus.recent(60):
                if visible_to(event, identity_id, privileged):
                    yield fmt(event)
            while True:
                try:
                    event = await asyncio.wait_for(sub.queue.get(), timeout=20)
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    if not await asyncio.to_thread(still_valid):
                        yield fmt(
                            {
                                "id": 0,
                                "tipo": "auth.sessao.revogada",
                                "para": [identity_id],
                                "dados": {"identidade": identity_id},
                            }
                        )
                        break
                    yield ": ping\n\n"
                    continue
                if visible_to(event, identity_id, privileged):
                    yield fmt(event)
        finally:
            rt.bus.close(sub)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
