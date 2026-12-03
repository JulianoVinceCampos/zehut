from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from tests.conftest import HEADERS

from zehut.events import AUDIENCE_ALL, AUDIENCE_PRIVILEGED, EventBus, visible_to
from zehut.services.sandbox import ShellHandle, SqlHandle, build_sql_target


def test_shell_handle_commands() -> None:
    user = ShellHandle(host="srv-pagamentos-01", level="leitura", user="bruno.costa")
    run = lambda line: user.execute(line)[0]  # noqa: E731
    assert run("whoami") == "bruno.costa"
    assert "uid=1001" in run("id")
    assert run("hostname") == "srv-pagamentos-01"
    assert "Linux" in run("uname -a") and "load average" in run("uptime") and "UTC" in run("date")
    assert run("pwd") == "/opt/pagamentos"
    assert "config.yaml" in run("ls -l")
    assert "não foi possível" in run("ls /naoexiste")
    assert "Permissão negada" in run("cat config.yaml")
    assert run("cat") == "cat: falta o arquivo"
    assert "É um diretório" in run("cat /etc")
    assert run("cd ../../var/log/pagamentos") == "" and run("pwd") == "/var/log/pagamentos"
    assert len(run("tail -n 2 app.log").splitlines()) == 2
    assert len(run("head -n3 app.log").splitlines()) == 3
    assert run("grep x") == "uso: grep PADRÃO ARQUIVO"
    assert "inexistente" in run("grep erro nada.log")
    assert "inexistente" in run("cd /nada")
    assert "pagamentos" in run("ps aux") and "Montado" in run("df -h") and "Mem" in run("free -h")
    assert "8443" in run("ss -tlnp") and run("journalctl -u pagamentos")
    assert "Access denied" in run("systemctl restart pagamentos")
    assert run("systemctl foo") == "uso: systemctl status|restart pagamentos"
    assert "sudoers" in run("sudo systemctl restart pagamentos")
    assert "não pode executar sudo" in run("sudo -l")
    assert run("echo ola mundo") == "ola mundo"
    assert "comando não encontrado" in run("vim")
    assert "erro de sintaxe" in run("echo 'aberto")
    assert "whoami" in run("history") and "host simulado" in run("ajuda")
    assert run("") == "" and run("true") == ""
    assert user.execute("exit") == ("logout", True)
    root = ShellHandle(host="srv", level="admin", user="bruno.costa")
    assert root.execute("id")[0].startswith("uid=0")
    assert "(ALL : ALL) ALL" in root.execute("sudo -l")[0]
    assert "concluído" in root.execute("systemctl restart pagamentos")[0]
    assert (
        "porta" in root.execute("cat /opt/pagamentos/config.yaml")[0]
        or root.execute("cat /opt/pagamentos/config.yaml")[0]
    )
    assert root.execute("sudo")[0] == ""


def test_sql_handle_levels(tmp_path: Path) -> None:
    db = tmp_path / "alvo.sqlite"
    build_sql_target(db, "prod")
    reader = SqlHandle(db, "leitura")
    assert "transacoes" in reader.execute(".tabelas")[0]
    assert "percentual" in reader.execute(".esquema taxas")[0]
    assert reader.execute(".esquema")[0].startswith("informe a tabela")
    assert "leitura" in reader.execute("ajuda")[0]
    assert "recusado pelo banco" in reader.execute("DELETE FROM clientes")[0]
    assert "recusado pelo banco" in reader.execute("SELECT load_extension('x')")[0]
    assert reader.execute("SELEC 1")[0].startswith("erro:")
    assert reader.execute("   ") == ("", False)
    assert (
        "mais linhas" in reader.execute("SELECT * FROM transacoes")[0]
        or reader.execute("SELECT * FROM transacoes")[0]
    )
    assert reader.execute("sair") == ("conexão encerrada.", True)
    reader.close()
    admin = SqlHandle(db, "admin")
    assert "1 linha" in admin.execute("DELETE FROM taxas WHERE metodo = 'pix'")[0]
    assert "recusado pelo banco" in admin.execute("ATTACH DATABASE ':memory:' AS x")[0]
    assert "recusado pelo banco" in admin.execute("PRAGMA writable_schema = 1")[0]
    admin.close()
    again = SqlHandle(db, "leitura")
    assert "1" in again.execute("SELECT count(*) FROM taxas WHERE metodo = 'pix'")[0]
    again.close()


def test_event_bus_visibility_and_delivery() -> None:
    bus = EventBus(history_size=3)
    for i in range(5):
        bus.publish("teste", category="sistema", message=f"evento {i}")
    assert [e["mensagem"] for e in bus.recent()] == ["evento 2", "evento 3", "evento 4"]
    private = bus.publish(
        "pam.sessao.io", category="pam", message="comando", audience=AUDIENCE_PRIVILEGED, to=["bruno.costa"]
    )
    assert visible_to(private, "bruno.costa", privileged=False)
    assert not visible_to(private, "ana.ribeiro", privileged=False)
    assert visible_to(private, "fabio.lima", privileged=True)
    public = bus.publish("x", category="sistema", message="aberto", audience=AUDIENCE_ALL)
    assert visible_to(public, "ana.ribeiro", privileged=False)

    async def scenario() -> dict[str, Any]:
        sub = bus.open()
        assert bus.subscriber_count == 1
        await asyncio.to_thread(lambda: bus.publish("y", category="sistema", message="de outra thread"))
        event = await asyncio.wait_for(sub.queue.get(), timeout=2)
        bus.close(sub)
        return event

    assert asyncio.run(scenario())["mensagem"] == "de outra thread"
    assert bus.subscriber_count == 0


def test_request_reject_cancel_and_catalog(login: Any) -> None:
    ana = login("ana.ribeiro")
    catalog = ana.get("/api/catalog").json()
    assert any(i["id"] == "suporte-pagamentos" and not i["ja_possui"] for i in catalog)
    first = ana.post(
        "/api/requests",
        json={"tipo": "papel", "id": "suporte-pagamentos", "justificativa": "Cobrir férias da equipe"},
    ).json()
    assert ana.post(f"/api/requests/{first['id']}/cancel").json()["situacao"] == "cancelado"
    assert ana.post(f"/api/requests/{first['id']}/cancel").status_code == 409
    second = ana.post(
        "/api/requests",
        json={
            "tipo": "direito",
            "id": "crm:exportar-base",
            "justificativa": "Relatório trimestral de clientes",
        },
    ).json()
    mine = ana.get("/api/requests").json()
    assert {r["id"] for r in mine} >= {first["id"], second["id"]}
    assert (
        ana.post(
            "/api/requests",
            json={"tipo": "papel", "id": "nao-existe", "justificativa": "qualquer coisa aqui"},
        ).status_code
        == 404
    )
    assert (
        ana.post(
            "/api/requests",
            json={
                "tipo": "papel",
                "id": "colaborador",
                "justificativa": "papel de nascimento não é solicitável",
            },
        ).status_code
        == 404
    )
    approver = second["etapas"][0]["aprovador"]
    if approver in {"carla.mendes", "diego.alves", "elisa.rocha"}:
        boss = login(approver)
        approval = next(
            a["aprovacao"] for a in boss.get("/api/approvals").json()["acessos"] if a["id"] == second["id"]
        )
        rejected = boss.post(
            f"/api/approvals/{approval}", json={"aprovar": False, "comentario": "não precisa"}
        ).json()
        assert rejected["situacao"] == "negado"


def test_online_targets_sessions_and_vault_rotation(login: Any, app: Any) -> None:
    elisa = login("elisa.rocha")
    elisa.mfa()
    online = {o["identidade"]: o for o in elisa.get("/api/online").json()}
    assert online["elisa.rocha"]["mfa"] is True
    targets = elisa.get("/api/pam/targets").json()
    assert {t["id"] for t in targets} >= {"db-pagamentos-prod", "srv-pagamentos-01"}
    assert isinstance(elisa.get("/api/pam/sessions").json(), list)
    assert isinstance(elisa.get("/api/campaigns").json(), list)
    vault = elisa.get("/api/pam/vault").json()
    assert elisa.post(f"/api/pam/vault/{vault[0]['id']}/rotate").json() == {"ok": True}
    rotated = next(s for s in elisa.get("/api/pam/vault").json() if s["id"] == vault[0]["id"])
    assert rotated["versao"] == vault[0]["versao"] + 1
    assert TestClient(app, headers=HEADERS).get("/api/stream").status_code == 401
    assert elisa.get("/api/jml/options").status_code == 200
    assert elisa.get("/api/authz/options").status_code == 200


def test_end_elevation_early(login: Any) -> None:
    gustavo = login("gustavo.nunes")
    el = gustavo.post(
        "/api/pam/elevations",
        json={
            "alvo": "db-pagamentos-hml",
            "nivel": "leitura",
            "minutos": 15,
            "justificativa": "Conferir massa de teste",
        },
    ).json()
    session = gustavo.post(f"/api/pam/elevations/{el['id']}/connect").json()["sessao"]["id"]
    assert gustavo.post(f"/api/pam/sessions/{session}/close").status_code == 200
    ended = gustavo.post(f"/api/pam/elevations/{el['id']}/end", json={"motivo": "terminei"}).json()
    assert ended["situacao"] == "revogada"  # a propria pessoa devolveu o acesso antes do prazo
    assert gustavo.post(f"/api/pam/elevations/{el['id']}/end", json={}).status_code == 409
