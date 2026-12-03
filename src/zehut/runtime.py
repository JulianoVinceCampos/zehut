"""Estado do processo: configuracao, banco, motor de politicas, cofre,
trilha, barramento de eventos e alvos de PAM."""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import scenario
from .audit import AuditLog
from .authz import PolicyEngine, PolicyInfo
from .config import Settings
from .db import Database
from .events import AUDIENCE_ALL, EventBus
from .models import AuditEvent, Identity, PamTarget, PolicyModule, VaultSecret, utcnow
from .security import Cipher
from .seed import SeedBundle, apply, read_bundle
from .services.sandbox import SandboxManager

log = logging.getLogger("zehut")

IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True)
class OrgConfig:
    name: str
    notice: str
    email_domain: str
    tz: ZoneInfo
    networks: tuple[IpNetwork, ...]
    business_start: int
    business_end: int
    dormancy_days: int
    durations: tuple[int, ...]
    command_filters: tuple[tuple[re.Pattern[str], str], ...]

    @classmethod
    def from_bundle(cls, bundle: SeedBundle) -> OrgConfig:
        org = bundle.org
        hours = org.get("horario_comercial") or {}
        return cls(
            name=str(org["nome"]),
            notice=str(org.get("aviso") or ""),
            email_domain=str(org["dominio_email"]),
            tz=ZoneInfo(str(org["fuso_horario"])),
            networks=tuple(
                ipaddress.ip_network(str(c), strict=False) for c in org.get("redes_corporativas") or []
            ),
            business_start=int(hours.get("inicio", 8)),
            business_end=int(hours.get("fim", 19)),
            dormancy_days=int(bundle.accounts.get("dormencia_dias", 90)),
            durations=tuple(int(d) for d in bundle.pam.get("duracoes_min") or (15, 30, 60, 120)),
            command_filters=tuple(
                (re.compile(str(f["padrao"])), str(f.get("motivo") or "comando bloqueado"))
                for f in bundle.pam.get("filtros_de_comando") or []
            ),
        )

    def local_now(self) -> datetime:
        return datetime.now(self.tz)

    def in_business_hours(self, moment: datetime | None = None) -> bool:
        moment = moment or self.local_now()
        return moment.isoweekday() <= 5 and self.business_start <= moment.hour < self.business_end

    def network_of(self, ip: str) -> str:
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return "externa"
        return "corporativa" if any(address in net for net in self.networks) else "externa"


class Runtime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.bundle = read_bundle(settings.config_dir)
        self.org = OrgConfig.from_bundle(self.bundle)
        self.db = Database(settings.database_url)
        self.db.create_all()
        self.cipher = Cipher(settings.master_key)
        self.audit = AuditLog(settings.signing_key)
        self.bus = EventBus()
        self.engine = PolicyEngine(self.bundle.schema)
        self.sandbox = SandboxManager(settings.targets_dir)
        self._sync_profiles(self.bundle)
        self.started_at = utcnow()
        self.last_reset: datetime | None = None
        self._reset_lock = threading.Lock()
        from .services.auth import LoginThrottle

        self.throttle = LoginThrottle()

    @property
    def demo_password(self) -> str:
        return self.settings.demo_password_override or str(self.bundle.personas["senha_demo"])

    # ---- ciclo de vida --------------------------------------------------------

    def bootstrap(self) -> dict[str, Any]:
        with self.db.scope() as db:
            empty = not db.scalar(select(func.count()).select_from(Identity))
            keys_ok = self._keys_match(db)
        if self.settings.reset_on_boot or empty or not keys_ok:
            reason = (
                "primeira subida"
                if empty
                else "ZEHUT_RESET_ON_BOOT"
                if self.settings.reset_on_boot
                else "chave mestra mudou: segredos antigos ilegiveis"
            )
            return {"semeado": True, "motivo": reason, **self.reset("sistema", reason)}
        self.reload_policies()
        with self.db.scope() as db:
            self.sandbox.prepare(list(db.scalars(select(PamTarget))))
        self.last_reset = self.started_at
        return {"semeado": False}

    def _keys_match(self, db: Session) -> bool:
        secret = db.scalar(select(VaultSecret).limit(1))
        if secret is None:
            return True
        try:
            self.cipher.decrypt(secret.ciphertext, aad=f"cofre:{secret.id}")
        except ValueError:
            return False
        return True

    def reset(self, actor: str, reason: str) -> dict[str, Any]:
        """Recarrega o seed do disco (le de novo a pasta docker/)."""
        with self._reset_lock:
            bundle = read_bundle(self.settings.config_dir)  # invalido: nada muda
            self.bundle = bundle
            self.org = OrgConfig.from_bundle(bundle)
            self.sandbox.close_all()
            self._sync_profiles(bundle)
            with self.db.scope() as db:
                stats = apply(db, bundle, self.cipher, self.demo_password)
            self.reload_policies()
            with self.db.scope() as db:
                self.sandbox.prepare(list(db.scalars(select(PamTarget))), rebuild=True)
                in_progress = scenario.apply(self, db, bundle.scenario)
                self.record(
                    db,
                    actor=actor,
                    action="demo.restaurada",
                    category="sistema",
                    message=f"Dados padrão carregados de docker/ ({reason})",
                    severity="aviso",
                    details={
                        "motivo": reason,
                        "impressao_seed": bundle.fingerprint,
                        **stats,
                        "cenario": in_progress,
                    },
                )
            self.last_reset = utcnow()
            log.info("seed aplicado: %s; cenario: %s", stats, in_progress)
            return stats

    def _sync_profiles(self, bundle: SeedBundle) -> None:
        self.sandbox.profiles = {
            str(t["id"]): str(t.get("perfil") or "pagamentos") for t in bundle.pam.get("alvos") or []
        }

    def reload_policies(self) -> list[PolicyInfo]:
        with self.db.scope() as db:
            modules = [
                (m.id, m.text) for m in db.scalars(select(PolicyModule).order_by(PolicyModule.position))
            ]
        return self.engine.load(modules)

    # ---- auditoria + feed -------------------------------------------------------

    def record(
        self,
        db: Session,
        *,
        actor: str,
        action: str,
        category: str,
        message: str,
        target: str = "",
        outcome: str = "sucesso",
        severity: str = "info",
        details: dict[str, Any] | None = None,
        audience: str = AUDIENCE_ALL,
        to: list[str] | None = None,
        data: dict[str, Any] | None = None,
        publish: bool = True,
    ) -> AuditEvent:
        event = self.audit.append(
            db,
            actor=actor,
            action=action,
            category=category,
            message=message,
            target=target,
            outcome=outcome,
            severity=severity,
            details=details,
        )
        if publish:
            self.bus.publish(
                action,
                category=category,
                message=message,
                actor=actor,
                outcome=outcome,
                severity=severity,
                audience=audience,
                to=to,
                data={**(data or {}), "seq": event.seq, "alvo": target},
            )
        return event
