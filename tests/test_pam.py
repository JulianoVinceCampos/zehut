from __future__ import annotations

from typing import Any


def _elevate(bruno: Any, carla: Any, target: str = "db-pagamentos-prod", level: str = "leitura") -> int:
    created = bruno.post(
        "/api/pam/elevations",
        json={
            "alvo": target,
            "nivel": level,
            "minutos": 30,
            "justificativa": "Investigar estornos duplicados",
            "chamado": "INC-4242",
        },
    ).json()
    assert created["situacao"] == "pendente"
    decided = carla.post(f"/api/pam/elevations/{created['id']}/decision", json={"aprovar": True}).json()
    assert decided["situacao"] == "ativa"
    return int(created["id"])


def test_jit_session_requires_mfa_and_enforces_read_only(login: Any) -> None:
    bruno, carla = login("bruno.costa"), login("carla.mendes")
    elevation = _elevate(bruno, carla)
    denied = bruno.post(f"/api/pam/elevations/{elevation}/connect")
    assert denied.status_code == 403 and denied.json()["mfa_necessario"] is True
    bruno.mfa()
    opened = bruno.post(f"/api/pam/elevations/{elevation}/connect").json()
    session = opened["sessao"]["id"]
    rows = bruno.post(
        f"/api/pam/sessions/{session}/input", json={"entrada": "SELECT count(*) AS n FROM transacoes"}
    ).json()
    assert "| n" in rows["saida"] and "3000" in rows["saida"]
    write = bruno.post(
        f"/api/pam/sessions/{session}/input",
        json={"entrada": "UPDATE taxas SET percentual = 0 WHERE metodo = 'pix'"},
    ).json()
    assert "recusado pelo banco" in write["saida"]
    blocked = bruno.post(f"/api/pam/sessions/{session}/input", json={"entrada": "DROP TABLE clientes"}).json()
    assert blocked["bloqueado"] is True
    recording = bruno.get(f"/api/pam/sessions/{session}/recording").json()
    kinds = [e["tipo"] for e in recording["eventos"]]
    assert kinds[0] == "sistema" and "bloqueio" in kinds and len(recording["sha256"]) == 64
    # a administracao encerra a sessao ao vivo
    elisa = login("elisa.rocha")
    assert elisa.post(f"/api/pam/sessions/{session}/terminate", json={"motivo": "teste"}).status_code == 200
    after = bruno.post(f"/api/pam/sessions/{session}/input", json={"entrada": "SELECT 1"})
    assert after.status_code == 409


def test_admin_level_writes_to_private_copy(login: Any, rt: Any) -> None:
    bruno, carla = login("bruno.costa"), login("carla.mendes")
    elevation = _elevate(bruno, carla, level="admin")
    bruno.mfa()
    session = bruno.post(f"/api/pam/elevations/{elevation}/connect").json()["sessao"]["id"]
    out = bruno.post(
        f"/api/pam/sessions/{session}/input",
        json={"entrada": "UPDATE taxas SET percentual = 1.5 WHERE metodo = 'pix'"},
    ).json()
    assert "1 linha" in out["saida"]
    import sqlite3

    conn = sqlite3.connect(rt.sandbox.path_for("db-pagamentos-prod"))
    assert conn.execute("SELECT percentual FROM taxas WHERE metodo='pix'").fetchone()[0] == 0.99
    conn.close()
    # retirar senha: precisa de admin + MFA e nao pode ser pelo celular
    vault = bruno.get("/api/pam/vault").json()
    secret = next(s for s in vault if s["alvo"] == "db-pagamentos-prod")
    checkout = bruno.post(f"/api/pam/vault/{secret['id']}/checkout").json()
    assert len(checkout["senha"]) == 24
    assert bruno.post(f"/api/pam/vault/{secret['id']}/checkin").status_code == 200
    rotated = next(s for s in bruno.get("/api/pam/vault").json() if s["id"] == secret["id"])
    assert rotated["versao"] == secret["versao"] + 1
    phone = login("bruno.costa", "Mozilla/5.0 (Linux; Android 14) Mobile")
    phone.mfa()
    denied = phone.post(f"/api/pam/vault/{secret['id']}/checkout")
    assert denied.status_code == 403
    assert "guarda-segredo-fora-do-celular" in [p["id"] for p in denied.json()["decisao"]["politicas"]]


def test_homologation_is_auto_approved_and_department_rule(login: Any) -> None:
    nathalia_like = login("gustavo.nunes")
    hml = nathalia_like.post(
        "/api/pam/elevations",
        json={
            "alvo": "db-pagamentos-hml",
            "nivel": "admin",
            "minutos": 30,
            "justificativa": "Testar migração de taxas",
        },
    ).json()
    assert hml["situacao"] == "ativa" and hml["autoaprovada"] is True
    ana = login("ana.ribeiro")
    denied = ana.post(
        "/api/pam/elevations",
        json={
            "alvo": "db-pagamentos-prod",
            "nivel": "leitura",
            "minutos": 15,
            "justificativa": "Quero ver as transações",
        },
    )
    assert denied.status_code == 403


def test_break_glass_and_shell(login: Any) -> None:
    bruno = login("bruno.costa")
    assert (
        bruno.post(
            "/api/pam/break-glass", json={"alvo": "srv-pagamentos-01", "justificativa": "Serviço fora do ar"}
        ).status_code
        == 403
    )
    bruno.mfa()
    el = bruno.post(
        "/api/pam/break-glass", json={"alvo": "srv-pagamentos-01", "justificativa": "Serviço fora do ar"}
    ).json()
    assert el["situacao"] == "ativa"
    session = bruno.post(f"/api/pam/elevations/{el['id']}/connect").json()["sessao"]["id"]
    assert (
        bruno.post(f"/api/pam/sessions/{session}/input", json={"entrada": "whoami"}).json()["saida"] == "root"
    )
    status = bruno.post(
        f"/api/pam/sessions/{session}/input", json={"entrada": "systemctl status pagamentos"}
    ).json()
    assert "active (running)" in status["saida"]
    assert (
        bruno.post(f"/api/pam/sessions/{session}/input", json={"entrada": "rm -rf /"}).json()["bloqueado"]
        is True
    )
    assert (
        bruno.post(f"/api/pam/sessions/{session}/input", json={"entrada": "exit"}).json()["encerrada"] is True
    )
    carla = login("carla.mendes")
    assert (
        carla.post(
            f"/api/pam/break-glass/{el['id']}/review", json={"observacao": "incidente real"}
        ).status_code
        == 200
    )
    events = login("fabio.lima").get("/api/audit", params={"categoria": "pam"}).json()["eventos"]
    assert any(e["acao"] == "pam.break_glass" and e["severidade"] == "critico" for e in events)
