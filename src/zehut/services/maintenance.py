"""Tarefas periodicas: expirar elevacoes e acessos temporarios, girar senhas
retiradas, desligar prestador com contrato vencido e, se configurado,
restaurar a demonstracao publica de tempos em tempos."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from ..models import utcnow
from . import iga, jml, pam

if TYPE_CHECKING:
    from ..runtime import Runtime

log = logging.getLogger("zehut.manutencao")


def run(rt: Runtime) -> dict[str, Any]:
    result: dict[str, Any] = {}
    hours = rt.settings.auto_reset_hours
    if hours and rt.last_reset and utcnow() - rt.last_reset >= timedelta(hours=hours):
        result["restaurado"] = rt.reset("sistema", f"restauração automática a cada {hours:g} h")
        return result
    with rt.db.scope() as db:
        result["pam"] = pam.housekeeping(rt, db)
        result["acessos_expirados"] = iga.expire_assignments(rt, db)
        result["prestadores_desligados"] = jml.expire_contractors(rt, db)
    return result
