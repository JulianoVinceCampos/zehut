"""Barramento de eventos em memoria para o feed ao vivo (SSE).

Os servicos rodam em threads (rotas sincronas do FastAPI); os assinantes SSE
rodam no loop asyncio. `publish` e seguro para chamar de qualquer thread.
Um processo so: o deploy de demonstracao roda um worker, e o compose tambem.
"""

from __future__ import annotations

import asyncio
import itertools
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .models import iso, utcnow

# Quem pode ver cada evento:
#   todos         qualquer sessao autenticada
#   privilegiado  quem pode monitorar sessoes (admin de IAM, auditoria)
# "para" lista identidades que tambem recebem o evento mesmo sem ser
# privilegiadas (o dono do pedido, o aprovador, a pessoa desconectada...).
AUDIENCE_ALL = "todos"
AUDIENCE_PRIVILEGED = "privilegiado"


@dataclass(eq=False)
class Subscription:
    queue: asyncio.Queue[dict[str, Any]]
    loop: asyncio.AbstractEventLoop
    dropped: int = 0


@dataclass
class EventBus:
    history_size: int = 400
    _history: deque[dict[str, Any]] = field(default_factory=deque)
    _subs: set[Subscription] = field(default_factory=set)
    _ids: itertools.count[int] = field(default_factory=lambda: itertools.count(1))
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def publish(
        self,
        kind: str,
        *,
        category: str,
        message: str,
        actor: str = "sistema",
        outcome: str = "sucesso",
        severity: str = "info",
        audience: str = AUDIENCE_ALL,
        to: list[str] | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            event = {
                "id": next(self._ids),
                "em": iso(utcnow()),
                "tipo": kind,
                "categoria": category,
                "mensagem": message,
                "ator": actor,
                "resultado": outcome,
                "severidade": severity,
                "publico": audience,
                "para": sorted(set(to or [])),
                "dados": data or {},
            }
            self._history.append(event)
            while len(self._history) > self.history_size:
                self._history.popleft()
            subscribers = list(self._subs)
        for sub in subscribers:
            try:
                sub.loop.call_soon_threadsafe(self._deliver, sub, event)
            except RuntimeError:
                continue  # loop encerrado; a assinatura sai no proximo ciclo
        return event

    @staticmethod
    def _deliver(sub: Subscription, event: dict[str, Any]) -> None:
        try:
            sub.queue.put_nowait(event)
        except asyncio.QueueFull:
            sub.dropped += 1

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)
        return items[-limit:]

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    def open(self) -> Subscription:
        sub = Subscription(queue=asyncio.Queue(maxsize=500), loop=asyncio.get_running_loop())
        with self._lock:
            self._subs.add(sub)
        return sub

    def close(self, sub: Subscription) -> None:
        with self._lock:
            self._subs.discard(sub)


def visible_to(event: dict[str, Any], identity_id: str, privileged: bool) -> bool:
    if privileged:
        return True
    if identity_id in event.get("para", []):
        return True
    return bool(event.get("publico") == AUDIENCE_ALL)
