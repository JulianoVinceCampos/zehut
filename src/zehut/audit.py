"""Trilha de auditoria a prova de adulteracao.

Cada evento carrega o hash do anterior e e selado com HMAC-SHA256 usando a
chave de assinatura. Alterar, remover ou reordenar qualquer evento quebra a
cadeia a partir dele, e `verify` aponta exatamente onde.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AuditEvent, iso, utcnow

GENESIS = "0" * 64


def _canonical(event: AuditEvent) -> bytes:
    payload = {
        "seq": event.seq,
        "em": event.at.isoformat(timespec="microseconds"),
        "ator": event.actor,
        "acao": event.action,
        "categoria": event.category,
        "alvo": event.target,
        "resultado": event.outcome,
        "severidade": event.severity,
        "mensagem": event.message,
        "detalhes": event.details or {},
        "anterior": event.prev_hash,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode(
        "utf-8"
    )


class AuditLog:
    def __init__(self, signing_key: bytes) -> None:
        self._key = signing_key
        self._lock = threading.Lock()

    def _seal(self, event: AuditEvent) -> str:
        return hmac.new(self._key, _canonical(event), hashlib.sha256).hexdigest()

    def append(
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
        at: datetime | None = None,
    ) -> AuditEvent:
        """Grava o evento e faz commit da transacao do chamador junto.

        O lock vai ate o commit: duas threads nunca leem o mesmo "ultimo hash".
        """
        with self._lock:
            last = db.scalar(select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1))
            event = AuditEvent(
                at=at or utcnow(),
                actor=actor,
                action=action,
                category=category,
                target=target,
                outcome=outcome,
                severity=severity,
                message=message,
                details=json.loads(json.dumps(details or {}, default=str)),
                prev_hash=last.hash if last else GENESIS,
                hash="",
            )
            db.add(event)
            db.flush()
            event.hash = self._seal(event)
            db.commit()
            return event

    def verify(self, db: Session) -> dict[str, Any]:
        expected_prev = GENESIS
        count = 0
        for event in db.scalars(select(AuditEvent).order_by(AuditEvent.seq)):
            count += 1
            if event.prev_hash != expected_prev:
                return {
                    "integra": False,
                    "eventos": count,
                    "quebra_em": event.seq,
                    "motivo": "o elo com o evento anterior nao confere (removido ou reordenado)",
                }
            if not hmac.compare_digest(self._seal(event), event.hash):
                return {
                    "integra": False,
                    "eventos": count,
                    "quebra_em": event.seq,
                    "motivo": "o conteudo do evento nao confere com o selo (alterado)",
                }
            expected_prev = event.hash
        return {"integra": True, "eventos": count, "quebra_em": None, "ultimo_hash": expected_prev}

    @staticmethod
    def count(db: Session) -> int:
        return int(db.scalar(select(func.count()).select_from(AuditEvent)) or 0)


def to_dict(event: AuditEvent) -> dict[str, Any]:
    return {
        "seq": event.seq,
        "em": iso(event.at),
        "ator": event.actor,
        "acao": event.action,
        "categoria": event.category,
        "alvo": event.target,
        "resultado": event.outcome,
        "severidade": event.severity,
        "mensagem": event.message,
        "detalhes": event.details,
        "anterior": event.prev_hash,
        "hash": event.hash,
    }
