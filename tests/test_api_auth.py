from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.conftest import HEADERS, PASSWORD


def test_health_meta_and_headers(app: FastAPI) -> None:
    client = TestClient(app, headers=HEADERS)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["politicas"] == 20
    assert health.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in health.headers["content-security-policy"]
    assert health.headers["cache-control"] == "no-store"
    meta = client.get("/api/meta").json()
    assert meta["senha_demo"] == PASSWORD
    assert meta["personas"][0]["usuario"] == "ana.ribeiro"
    assert client.get("/api/meta/totp/ana.ribeiro.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/api/meta/totp/ricardo.prado.svg").status_code == 404


def test_csrf_header_is_required(app: FastAPI) -> None:
    bare = TestClient(app)
    response = bare.post("/api/auth/login", json={"usuario": "ana.ribeiro", "senha": PASSWORD})
    assert response.status_code == 403
    cross = TestClient(app, headers={**HEADERS, "Origin": "https://evil.example"})
    assert (
        cross.post("/api/auth/login", json={"usuario": "ana.ribeiro", "senha": PASSWORD}).status_code == 403
    )


def test_login_wrong_password_and_throttle(app: FastAPI) -> None:
    client = TestClient(app, headers=HEADERS)
    for _ in range(5):
        assert (
            client.post("/api/auth/login", json={"usuario": "ana.ribeiro", "senha": "errada"}).status_code
            == 401
        )
    blocked = client.post("/api/auth/login", json={"usuario": "ana.ribeiro", "senha": PASSWORD})
    assert blocked.status_code == 401
    assert "tente de novo" in blocked.json()["erro"]
    # outro usuario na mesma origem continua livre: o atraso e por (origem, usuario)
    assert (
        client.post("/api/auth/login", json={"usuario": "bruno.costa", "senha": PASSWORD}).status_code == 200
    )


def test_me_capabilities_and_logout(login: Any) -> None:
    ana = login("ana.ribeiro", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Mobile")
    me = ana.get("/api/me").json()
    assert me["sessao"]["dispositivo"] == "celular"
    assert me["pode"]["ver_painel"] is True
    assert me["pode"]["gerenciar_politicas"] is False
    assert "colaborador" in me["papeis"]
    elisa = login("elisa.rocha")
    assert elisa.get("/api/me").json()["pode"]["gerenciar_politicas"] is True
    assert ana.post("/api/auth/logout").status_code == 200
    assert ana.get("/api/me").status_code == 401


def test_mfa_step_up(login: Any) -> None:
    bruno = login("bruno.costa")
    assert bruno.get("/api/me").json()["sessao"]["mfa"] is False
    bad = bruno.post("/api/auth/mfa", json={"codigo": "000000"})
    assert bad.status_code == 400
    bruno.mfa()
    me = bruno.get("/api/me").json()
    assert me["sessao"]["mfa"] is True
    assert all(f["fator"] != "sessão sem MFA" for f in me["risco"]["fatores"])


def test_dashboard_and_directory_scope(login: Any) -> None:
    carla = login("carla.mendes")
    team = carla.get("/api/identities").json()
    assert team["escopo"] == "minha equipe"
    assert {i["id"] for i in team["identidades"]} == {
        "carla.mendes",
        "bruno.costa",
        "otavio.barros",
        "camila.rangel",
        "henrique.batista",
    }
    assert carla.get("/api/identities/ana.ribeiro").status_code == 404
    elisa = login("elisa.rocha")
    everyone = elisa.get("/api/identities").json()
    assert everyone["escopo"] == "todos" and len(everyone["identidades"]) == 55
    detail = elisa.get("/api/identities/ana.ribeiro").json()
    pagamentos = next(a for a in detail["aplicacoes"] if a["aplicacao"] == "pagamentos")
    assert pagamentos["tem_direito"] is True and pagamentos["permitido"] is False
    board = elisa.get("/api/dashboard").json()
    assert board["kpis"]["violacoes_sod"] >= 2
    assert board["kpis"]["contas_orfas"] >= 3
    ana = login("ana.ribeiro")
    assert ana.get("/api/identities").status_code == 403
