"""O cenario inicial (docker/seed/cenario.yaml): cada persona entra com algo
para fazer, e o que ja aconteceu esta gravado e consistente."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from zehut.models import utcnow
from zehut.seed import SeedError, read_bundle
from zehut.services.sandbox import ShellHandle

ROOT = Path(__file__).resolve().parents[1]


def _pending(user: Any) -> dict[str, list[dict[str, Any]]]:
    return user.get("/api/approvals").json()  # type: ignore[no-any-return]


def test_every_approver_persona_starts_with_work(login: Any) -> None:
    marcos = _pending(login("marcos.teixeira"))["acessos"]
    assert {r["beneficiario"] for r in marcos} >= {"priscila.vieira", "tatiane.moraes", "eduardo.prates"}
    diego = _pending(login("diego.alves"))["acessos"]
    lucas = next(r for r in diego if r["beneficiario"] == "lucas.andrade")
    assert lucas["etapa"] == "dono" and lucas["etapas"][0]["situacao"] == "aprovado"
    elisa = _pending(login("elisa.rocha"))["acessos"]
    assert any(r["beneficiario"] == "sofia.guimaraes" and r["etapa"] == "seguranca" for r in elisa)
    carla = _pending(login("carla.mendes"))
    assert {e["identidade"] for e in carla["elevacoes"]} == {"otavio.barros", "natan.oliveira"}
    assert {r["beneficiario"] for r in carla["acessos"]} >= {"henrique.batista"}
    larissa = _pending(login("larissa.dias"))["elevacoes"]
    assert [e["alvo"] for e in larissa] == ["db-folha-prod"]
    paula = _pending(login("paula.souza"))["acessos"]
    assert any(r["beneficiario"] == "joao.pedrosa" for r in paula)
    board = login("helena.campos").get("/api/dashboard").json()
    assert board["minhas_tarefas"]["aprovacoes"] >= 2 and board["minhas_tarefas"]["revisoes"] >= 3
    assert board["kpis"]["pedidos_pendentes"] >= 9 and board["kpis"]["campanhas_abertas"] == 1


def test_sod_request_goes_through_manager_then_security(login: Any) -> None:
    helena = login("helena.campos")
    julia = next(r for r in _pending(helena)["acessos"] if r["beneficiario"] == "julia.martins")
    assert julia["sod"][0]["regra"] == "sod-fornecedor-pagamento"
    assert [e["tipo"] for e in julia["etapas"]] == ["gestor", "seguranca"]
    step = helena.post(f"/api/approvals/{julia['aprovacao']}", json={"aprovar": True}).json()
    assert step["situacao"] == "pendente" and step["etapa_atual"] == 2
    elisa = login("elisa.rocha")
    second = next(r for r in _pending(elisa)["acessos"] if r["id"] == julia["id"])
    done = elisa.post(f"/api/approvals/{second['aprovacao']}", json={"aprovar": False}).json()
    assert done["situacao"] == "negado"


def test_history_is_recorded_and_real(login: Any) -> None:
    fabio = login("fabio.lima")
    sessions = fabio.get("/api/pam/sessions").json()
    by_target = {(s["identidade"], s["alvo"], s["situacao"]) for s in sessions}
    assert ("bruno.costa", "db-pagamentos-prod", "encerrada") in by_target
    assert ("henrique.batista", "srv-pagamentos-01", "terminada") in by_target
    folha = next(s for s in sessions if s["alvo"] == "db-folha-prod")
    rec = fabio.get(f"/api/pam/sessions/{folha['id']}/recording").json()
    outputs = "\n".join(e["dados"] for e in rec["eventos"] if e["tipo"] == "saida")
    assert "reenquadramento de cargo" in outputs and "(2 linhas)" in outputs
    shadow = next(s for s in sessions if s["identidade"] == "henrique.batista")
    events = fabio.get(f"/api/pam/sessions/{shadow['id']}/recording").json()["eventos"]
    assert any(e["tipo"] == "bloqueio" for e in events) and len(events) >= 8
    old = next(s for s in sessions if s["identidade"] == "bruno.costa" and s["alvo"] == "srv-pagamentos-01")
    old_events = fabio.get(f"/api/pam/sessions/{old['id']}/recording").json()["eventos"]
    journal = next(
        e["dados"] for e in old_events if e["tipo"] == "saida" and " INFO pagamentos " in e["dados"]
    )
    assert utcnow().date().isoformat() not in journal  # o log tem a data da gravacao, nao a de hoje
    hml = next(s for s in sessions if s["alvo"] == "db-pagamentos-hml")
    hml_events = fabio.get(f"/api/pam/sessions/{hml['id']}/recording").json()["eventos"]
    assert any("recusado pelo banco" in e["dados"] for e in hml_events)
    carla = login("carla.mendes")
    glass = next(e for e in carla.get("/api/pam/elevations").json() if e["break_glass"])
    assert glass["observacao"] is None
    review = carla.post(f"/api/pam/break-glass/{glass['id']}/review", json={"observacao": "incidente real"})
    assert review.status_code == 200
    ana = login("ana.ribeiro").get("/api/requests").json()
    assert any(r["situacao"] == "negado" and r["alvo"] == "crm:exportar-base" for r in ana)
    fernanda = login("elisa.rocha").get("/api/identities/fernanda.rios").json()
    assert "operador-k8s" in {r["id"] for r in fernanda["acesso"]["papeis"]}


def test_campaigns_leave_only_what_a_visitor_can_decide(login: Any) -> None:
    elisa = login("elisa.rocha")
    campaigns = {c["situacao"]: c for c in elisa.get("/api/campaigns").json()}
    closed, open_ = campaigns["encerrada"], campaigns["aberta"]
    assert closed["pendentes"] == 0 and closed["mantidos"] == closed["itens"] > 0
    items = elisa.get(f"/api/campaigns/{open_['id']}/items").json()
    personas = {p["usuario"] for p in login("ana.ribeiro").get("/api/meta").json()["personas"]}
    pending = [i for i in items if i["decisao"] == "pendente"]
    assert pending and all(i["revisor"] in personas for i in pending)
    natan = next(i for i in items if i["identidade"] == "natan.oliveira")
    assert natan["revisor"] == "elisa.rocha" and "conflito SoD" in natan["sinais"]
    helena = login("helena.campos").get("/api/reviews").json()
    assert {i["identidade"] for i in helena} >= {"igor.santos", "rodrigo.alencar"}


def test_new_targets_have_their_own_content(rt: Any) -> None:
    conn = sqlite3.connect(rt.sandbox.path_for("db-folha-prod"))
    same = conn.execute("SELECT count(*) FROM ajustes_salariais WHERE lancado_por = aprovado_por").fetchone()
    assert same[0] == 2
    assert conn.execute("SELECT count(*) FROM colaboradores").fetchone()[0] == 180
    conn.close()
    shell = ShellHandle(host="antifraude-01", level="admin", user="natan.oliveira", service="antifraude")
    assert "Motor Antifraude" in shell.execute("systemctl status antifraude")[0]
    assert shell.execute("pwd")[0] == "/opt/antifraude"
    assert "R-117" in shell.execute("journalctl -u antifraude")[0]


def test_scenario_is_validated(tmp_path: Path) -> None:
    config = tmp_path / "docker"
    shutil.copytree(ROOT / "docker", config)
    path = config / "seed" / "cenario.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("beneficiario: priscila.vieira", "beneficiario: ninguem.aqui", 1)
    text = text.replace("ha: 20m", "ha: ontem", 1)
    text = text.replace("alvo: db-folha-prod", "alvo: nao-existe", 1)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SeedError) as exc:
        read_bundle(config)
    joined = "\n".join(exc.value.errors)
    assert "ninguem.aqui" in joined and "ha precisa ser" in joined and "alvo nao existe" in joined
