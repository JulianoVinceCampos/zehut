from __future__ import annotations

from typing import Any


def _approval_for(user: Any, request_id: int) -> int:
    pending = user.get("/api/approvals").json()["acessos"]
    return next(a["aprovacao"] for a in pending if a["id"] == request_id)


def test_request_flows_through_manager_and_owner(login: Any) -> None:
    ana = login("ana.ribeiro")
    preview = ana.get("/api/requests/preview", params={"tipo": "papel", "id": "suporte-pagamentos"}).json()
    assert [e["tipo"] for e in preview["etapas"]] == ["gestor", "dono"]
    created = ana.post(
        "/api/requests",
        json={
            "tipo": "papel",
            "id": "suporte-pagamentos",
            "justificativa": "Atender chamados de estorno",
            "duracao_dias": 30,
        },
    ).json()
    assert created["situacao"] == "pendente"
    assert (
        ana.post(
            "/api/requests",
            json={
                "tipo": "papel",
                "id": "suporte-pagamentos",
                "justificativa": "Atender chamados de estorno",
            },
        ).status_code
        == 409
    )

    # quem nao e o aprovador da etapa e negado pelo Cedar
    diego = login("diego.alves")
    wrong = diego.post(f"/api/approvals/{_approval_id(created, 1)}", json={"aprovar": True})
    assert wrong.status_code == 403
    assert "abac-aprovador-designado" not in str(wrong.json()["decisao"]["politicas"])


def _approval_id(request: dict[str, Any], step: int) -> int:
    return int(next(e["id"] for e in request["etapas"] if e["etapa"] == step))


def test_full_approval_grants_and_provisions(login: Any, rt: Any) -> None:
    bruno = login("bruno.costa")
    created = bruno.post(
        "/api/requests",
        json={
            "tipo": "papel",
            "id": "operador-aws",
            "justificativa": "Plantão de dezembro precisa de PowerUser",
        },
    ).json()
    assert [e["aprovador"] for e in created["etapas"]] == ["carla.mendes"]  # carla e gestora e dona
    carla = login("carla.mendes")
    approval = _approval_for(carla, created["id"])
    done = carla.post(f"/api/approvals/{approval}", json={"aprovar": True, "comentario": "ok"}).json()
    assert done["situacao"] == "aprovado"
    me = bruno.get("/api/me").json()
    assert "operador-aws" in me["papeis"]
    events = [e["acao"] for e in login("elisa.rocha").get("/api/audit").json()["eventos"]]
    assert "iga.acesso.concedido" in events


def test_sod_conflict_adds_security_step_and_blocks_self_approval(login: Any) -> None:
    julia = login("ana.ribeiro")
    created = julia.post(
        "/api/requests",
        json={
            "tipo": "direito",
            "id": "erp-financeiro:criar-fornecedor",
            "justificativa": "Teste de segregação de funções",
        },
    ).json()
    assert created["sod"] == []
    igor_like = login("diego.alves")
    req = igor_like.post(
        "/api/requests",
        json={
            "tipo": "direito",
            "id": "pagamentos:estornar-transacao",
            "justificativa": "Diego já configura taxas",
        },
    ).json()
    assert req["sod"][0]["regra"] == "sod-taxa-estorno"
    assert req["etapas"][-1]["tipo"] == "seguranca"
    assert all(e["aprovador"] != "diego.alves" for e in req["etapas"])


def test_campaign_review_revokes_access(login: Any) -> None:
    elisa = login("elisa.rocha")
    created = elisa.post(
        "/api/campaigns", json={"nome": "Privilegiados Q4", "escopo": "privilegiados", "prazo_dias": 7}
    ).json()
    items = elisa.get(f"/api/campaigns/{created['id']}/items").json()
    assert items and items[0]["risco"] >= items[-1]["risco"]
    otavio_admin = next(
        i for i in items if i["identidade"] == "otavio.barros" and i["acesso"] == "aws-producao:admin"
    )
    assert "conta dormente" in otavio_admin["sinais"]
    carla = login("carla.mendes")
    mine = carla.get("/api/reviews").json()
    assert any(i["id"] == otavio_admin["id"] for i in mine)
    response = carla.post(
        f"/api/reviews/{otavio_admin['id']}", json={"decisao": "revogar", "comentario": "não usa"}
    )
    assert response.status_code == 200
    left = {d["id"] for d in elisa.get("/api/identities/otavio.barros").json()["acesso"]["direitos"]}
    assert "aws-producao:admin" not in left and "aws-producao:leitura" in left  # o papel sre continua
    # item protegido nao pode ser revogado na demonstracao publica
    bruno = elisa.get("/api/identities/bruno.costa").json()["acesso"]["papeis"]
    origin = next(o for r in bruno if r["id"] == "plantonista" for o in r["origens"])
    assert origin["protegido"] is True
    blocked = elisa.post(f"/api/assignments/{origin['atribuicao']}/revoke", json={"motivo": "teste"})
    assert blocked.status_code == 409
    assert elisa.post(f"/api/campaigns/{created['id']}/close").json()["situacao"] == "encerrada"


def test_sod_report_and_reconciliation(login: Any) -> None:
    elisa = login("elisa.rocha")
    report = elisa.get("/api/sod").json()
    pairs = {(v["identidade"], v["regra"]) for v in report["violacoes"]}
    assert ("igor.santos", "sod-fornecedor-pagamento") in pairs
    assert ("mateus.ferreira", "sod-codigo-producao") in pairs
    recon = elisa.get("/api/accounts/reconciliation").json()
    orphans = {(a["aplicacao"], a["usuario"]) for a in recon["orfas"]}
    assert ("erp-financeiro", "svc-integracao-legado") in orphans
    assert ("crm", "vitor.hugo") in orphans
    account = next(a for a in recon["orfas"] if a["usuario"] == "svc-integracao-legado")
    assert (
        elisa.post(f"/api/accounts/{account['id']}/disable", json={"motivo": "sem dono"}).status_code == 200
    )
    ana = login("ana.ribeiro")
    assert ana.post(f"/api/accounts/{account['id']}/disable", json={}).status_code == 403
