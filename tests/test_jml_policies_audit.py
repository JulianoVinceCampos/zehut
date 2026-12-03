from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from tests.conftest import HEADERS


def test_joiner_login_then_leaver_kills_session(login: Any, app: Any) -> None:
    elisa = login("elisa.rocha")
    hired = elisa.post(
        "/api/jml/joiner",
        json={
            "nome": "Teresa Quintana",
            "departamento": "atendimento",
            "cargo": "Analista N1",
            "gestor": "marcos.teixeira",
        },
    ).json()
    assert hired["identidade"] == "teresa.quintana"
    assert "atendimento" in hired["nascimento"]["concedidos"]
    assert "crm" in hired["contas"]
    newbie = TestClient(app, headers=HEADERS)
    assert (
        newbie.post(
            "/api/auth/login", json={"usuario": "teresa.quintana", "senha": hired["credenciais"]["senha"]}
        ).status_code
        == 200
    )
    assert newbie.get("/api/me").status_code == 200
    summary = elisa.post(
        "/api/jml/teresa.quintana/leaver", json={"motivo": "fim do período de experiência"}
    ).json()
    assert summary["sessoes_encerradas"] == 1
    assert "crm" in summary["contas_desativadas"]
    assert newbie.get("/api/me").status_code == 401
    assert (
        newbie.post(
            "/api/auth/login", json={"usuario": "teresa.quintana", "senha": hired["credenciais"]["senha"]}
        ).status_code
        == 401
    )
    assert elisa.post("/api/jml/bruno.costa/leaver", json={}).status_code == 409  # persona protegida


def test_mover_recomputes_birthright_and_opens_review(login: Any) -> None:
    elisa = login("elisa.rocha")
    moved = elisa.post(
        "/api/jml/rafael.cunha/mover",
        json={"departamento": "financeiro", "cargo": "Analista Financeiro", "gestor": "helena.campos"},
    ).json()
    assert "atendimento" in moved["nascimento"]["removidos"]
    assert "analista-financeiro" in moved["nascimento"]["concedidos"]
    assert moved["campanha"] is not None


def test_policy_edit_is_validated_and_hot_reloaded(login: Any) -> None:
    elisa = login("elisa.rocha")
    modules = elisa.get("/api/policies").json()["modulos"]
    guards = next(m for m in modules if m["id"] == "guardas")
    broken = (
        guards["texto"]
        + '\n@id("ruim")\nforbid(principal, action, resource) when { principal.nao_existe == 1 };'
    )
    check = elisa.post("/api/policies/guardas/validate", json={"texto": broken}).json()
    assert check["valida"] is False and "nao_existe" in " ".join(check["erros"])
    assert elisa.put("/api/policies/guardas", json={"texto": broken}).status_code == 400
    duplicate = (
        guards["texto"] + '\n@id("guarda-risco-alto")\nforbid(principal, action, resource) when { false };'
    )
    assert "repetido" in " ".join(
        elisa.post("/api/policies/guardas/validate", json={"texto": duplicate}).json()["erros"]
    )

    ana = login("ana.ribeiro")
    probe = {
        "principal": "ana.ribeiro",
        "acao": "ver_catalogo",
        "recurso_tipo": "Console",
        "contexto": {"risco": 10},
    }
    assert ana.post("/api/authz/evaluate", json=probe).json()["permitido"] is True
    tighter = (
        guards["texto"]
        + '\n@id("guarda-teste")\n@descricao("teste")\nforbid(principal, action == Action::"ver_catalogo", resource) when { principal.departamento == "atendimento" };'
    )
    saved = elisa.put("/api/policies/guardas", json={"texto": tighter, "nota": "teste"}).json()
    assert saved["versao"] == 2
    result = ana.post("/api/authz/evaluate", json=probe).json()
    assert result["permitido"] is False and result["politicas"][0]["id"] == "guarda-teste"
    assert len(elisa.get("/api/policies/guardas/history").json()) == 2
    assert ana.post("/api/authz/evaluate", json={**probe, "principal": "bruno.costa"}).status_code == 400
    assert elisa.post("/api/policies/restore").json()["modulos_restaurados"] == 1
    assert ana.put("/api/policies/guardas", json={"texto": tighter}).status_code == 403


def test_matrix_separates_rbac_from_abac(login: Any) -> None:
    elisa = login("elisa.rocha")
    matrix = elisa.get("/api/authz/matrix").json()
    ana = next(r for r in matrix["linhas"] if r["identidade"] == "ana.ribeiro")
    cell = next(c for c in ana["celulas"] if c["aplicacao"] == "pagamentos")
    assert cell["tem_direito"] is True and cell["permitido"] is False
    assert cell["politicas"] == ["guarda-nivel-de-acesso"]


def test_audit_chain_detects_tampering(login: Any, rt: Any) -> None:
    fabio = login("fabio.lima")
    assert fabio.get("/api/audit/verify").json()["integra"] is True
    export = fabio.get("/api/audit/export")
    assert export.status_code == 200 and export.text.count("\n") >= 2
    with rt.db.scope() as db:
        db.execute(text("UPDATE audit_events SET message = 'adulterado' WHERE seq = 2"))
    broken = fabio.get("/api/audit/verify").json()
    assert broken["integra"] is False and broken["quebra_em"] == 2
    ana = login("ana.ribeiro")
    assert ana.get("/api/audit/verify").status_code == 403
    assert ana.get("/api/audit").json()["escopo"] == "somente seus eventos"


def test_reset_restores_seed_and_keeps_session(login: Any) -> None:
    elisa = login("elisa.rocha")
    elisa.post(
        "/api/jml/joiner",
        json={"nome": "Pessoa Temporaria", "departamento": "rh", "cargo": "Analista", "criar_login": False},
    )
    assert elisa.post("/api/admin/reset").status_code == 200
    assert elisa.get("/api/me").status_code == 200
    assert elisa.get("/api/identities/pessoa.temporaria").status_code == 404
    assert elisa.get("/api/audit/verify").json()["integra"] is True


def test_maintenance_expires_elevation(login: Any, rt: Any) -> None:
    from datetime import timedelta

    from zehut.models import Elevation, utcnow
    from zehut.services import maintenance

    gustavo = login("gustavo.nunes")
    created = gustavo.post(
        "/api/pam/elevations",
        json={
            "alvo": "db-pagamentos-hml",
            "nivel": "leitura",
            "minutos": 15,
            "justificativa": "Conferir massa de teste",
        },
    ).json()
    with rt.db.scope() as db:
        el = db.get(Elevation, created["id"])
        el.expires_at = utcnow() - timedelta(seconds=1)
    result = maintenance.run(rt)
    assert result["pam"]["elevacoes_expiradas"] == 1
    mine = gustavo.get("/api/pam/elevations").json()
    assert mine[0]["situacao"] == "expirada"
