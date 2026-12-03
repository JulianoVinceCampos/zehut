"""Autenticacao do perfil de demonstracao: senha (scrypt), segundo fator TOTP
(RFC 6238) e sessao opaca em cookie HttpOnly.

O token vai so para o navegador; o banco guarda o SHA-256 dele. Vazar o banco
nao entrega sessoes validas.
"""

from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..events import AUDIENCE_ALL
from ..models import AuthSession, Credential, Identity, utcnow
from ..security import DUMMY_HASH, new_token, token_digest, verify_password, verify_totp
from . import ServiceError
from .guard import Principal

if TYPE_CHECKING:
    from ..runtime import Runtime

_MOBILE = re.compile(r"Mobi|Android|iPhone|iPad|iPod|Windows Phone", re.IGNORECASE)


class AuthError(ServiceError):
    status = 401


class LoginThrottle:
    """Atraso exponencial por (origem, usuario). Contar por origem, e nao so por
    usuario, impede que um visitante bloqueie a persona de todos os outros."""

    WINDOW_S = 15 * 60
    FREE_ATTEMPTS = 5

    def __init__(self) -> None:
        self._fails: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._by_user: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, items: deque[float], now: float) -> None:
        while items and now - items[0] > self.WINDOW_S:
            items.popleft()

    def wait_seconds(self, origin: str, user: str) -> int:
        now = time.monotonic()
        with self._lock:
            items = self._fails[(origin, user)]
            self._trim(items, now)
            extra = len(items) - self.FREE_ATTEMPTS
            if extra < 0:
                return 0
            penalty = min(30 * 2**extra, 15 * 60)
            return max(int(items[-1] + penalty - now), 0)

    def fail(self, origin: str, user: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._fails[(origin, user)].append(now)
            self._by_user[user].append(now)

    def success(self, origin: str, user: str) -> None:
        with self._lock:
            self._fails.pop((origin, user), None)

    def recent_failures(self, user: str) -> int:
        now = time.monotonic()
        with self._lock:
            items = self._by_user.get(user)
            if not items:
                return 0
            self._trim(items, now)
            return len(items)


def classify_device(user_agent: str) -> str:
    return "celular" if _MOBILE.search(user_agent or "") else "desktop"


def login(
    rt: Runtime, db: Session, username: str, password: str, ip: str, user_agent: str
) -> tuple[str, AuthSession, Identity]:
    username = (username or "").strip().lower()[:64]
    device = classify_device(user_agent)
    network = rt.org.network_of(ip)
    wait = rt.throttle.wait_seconds(ip, username)
    if wait:
        raise AuthError(f"muitas tentativas seguidas; tente de novo em {wait} s")

    credential = db.get(Credential, username) if username else None
    identity = db.get(Identity, username) if username else None
    ok = verify_password(password or "", credential.password_hash if credential else DUMMY_HASH)
    if not (ok and credential and identity):
        rt.throttle.fail(ip, username)
        rt.record(
            db,
            actor=username or "anonimo",
            action="auth.login.falha",
            category="autenticacao",
            outcome="falha",
            severity="aviso",
            message=f"Falha de login para '{username or '?'}' ({device}, rede {network})",
            details={"ip": ip, "dispositivo": device, "rede": network},
        )
        raise AuthError("usuário ou senha inválidos")

    if identity.status != "ativo":
        rt.record(
            db,
            actor=identity.id,
            action="auth.login.bloqueado",
            category="autenticacao",
            outcome="negado",
            severity="aviso",
            message=f"{identity.name} tentou entrar, mas está {identity.status}",
            details={"ip": ip, "situacao": identity.status},
        )
        raise AuthError(f"acesso encerrado: identidade {identity.status} no RH")

    rt.throttle.success(ip, username)
    token = new_token()
    now = utcnow()
    session = AuthSession(
        id=token_digest(token),
        identity_id=identity.id,
        created_at=now,
        expires_at=now + timedelta(seconds=rt.settings.session_ttl_s),
        last_seen_at=now,
        ip=ip[:64],
        user_agent=(user_agent or "")[:300],
        device=device,
        network=network,
    )
    db.add(session)
    credential.last_login_at = now
    rt.record(
        db,
        actor=identity.id,
        action="auth.login",
        category="autenticacao",
        message=f"{identity.name} entrou pelo {device} (rede {network})",
        details={"ip": ip, "dispositivo": device, "rede": network},
        audience=AUDIENCE_ALL,
    )
    return token, session, identity


def resolve(rt: Runtime, db: Session, token: str | None) -> Principal | None:
    if not token:
        return None
    session = db.get(AuthSession, token_digest(token))
    now = utcnow()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        return None
    identity = db.get(Identity, session.identity_id)
    if identity is None:
        return None
    if identity.status != "ativo":
        session.revoked_at = now
        session.revoke_reason = f"identidade {identity.status}"
        db.commit()
        return None
    if (now - session.last_seen_at).total_seconds() > 60:
        session.last_seen_at = now
        db.commit()
    return Principal(identity=identity, session=session)


def logout(rt: Runtime, db: Session, p: Principal) -> None:
    p.session.revoked_at = utcnow()
    p.session.revoke_reason = "saiu"
    rt.record(
        db,
        actor=p.id,
        action="auth.logout",
        category="autenticacao",
        message=f"{p.identity.name} saiu",
    )


def totp_secret(rt: Runtime, db: Session, identity_id: str) -> str | None:
    credential = db.get(Credential, identity_id)
    if credential is None or not credential.totp_secret_enc:
        return None
    return rt.cipher.decrypt(credential.totp_secret_enc, aad=f"totp:{identity_id}")


def verify_mfa(rt: Runtime, db: Session, p: Principal, code: str, ip: str) -> None:
    key = f"mfa:{p.id}"
    wait = rt.throttle.wait_seconds(ip, key)
    if wait:
        raise ServiceError(f"muitas tentativas de MFA; tente de novo em {wait} s")
    secret = totp_secret(rt, db, p.id)
    credential = db.get(Credential, p.id)
    if secret is None or credential is None:
        raise ServiceError("esta identidade não tem segundo fator cadastrado")
    step = verify_totp(secret, code, credential.totp_last_step)
    if step is None:
        rt.throttle.fail(ip, key)
        rt.record(
            db,
            actor=p.id,
            action="auth.mfa.falha",
            category="autenticacao",
            outcome="falha",
            severity="aviso",
            message=f"{p.identity.name} errou o código MFA",
        )
        raise ServiceError("código inválido ou já usado; espere o próximo")
    rt.throttle.success(ip, key)
    credential.totp_last_step = step
    p.session.mfa_at = utcnow()
    p._risk = None
    rt.record(
        db,
        actor=p.id,
        action="auth.mfa",
        category="autenticacao",
        message=f"{p.identity.name} validou o MFA (TOTP)",
    )


def revoke_sessions(rt: Runtime, db: Session, identity_id: str, reason: str, actor: str) -> int:
    now = utcnow()
    sessions = list(
        db.scalars(
            select(AuthSession).where(
                AuthSession.identity_id == identity_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )
    )
    for session in sessions:
        session.revoked_at = now
        session.revoke_reason = reason
    db.flush()
    if sessions:
        rt.bus.publish(
            "auth.sessao.revogada",
            category="autenticacao",
            actor=actor,
            severity="aviso",
            message=f"{len(sessions)} sessão(ões) de {identity_id} encerrada(s): {reason}",
            to=[identity_id],
            data={"identidade": identity_id, "motivo": reason},
        )
    return len(sessions)


def online(db: Session) -> list[AuthSession]:
    now = utcnow()
    return list(
        db.scalars(
            select(AuthSession).where(
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
                AuthSession.last_seen_at > now - timedelta(minutes=10),
            )
        )
    )
