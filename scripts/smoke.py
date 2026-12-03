#!/usr/bin/env python3
"""Teste de fumaca de ponta a ponta contra um zehut rodando.

    python3 scripts/smoke.py                       # http://127.0.0.1:8080
    python3 scripts/smoke.py http://localhost:8770

So biblioteca padrao: roda no CI contra o container, no `make smoke` e em
qualquer maquina com Python 3. Percorre o caminho que um visitante faz:
saude, cabecalhos de seguranca, login errado e certo, MFA com TOTP, elevacao
JIT no PAM, terminal gravado com comando barrado, feed ao vivo, decisao do
Cedar e verificacao da trilha de auditoria.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import struct
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080").rstrip("/")
if not BASE.startswith(("http://", "https://")):
    sys.exit(f"URL precisa ser http(s): {BASE}")
HEADERS = {"X-Requested-With": "zehut", "Content-Type": "application/json", "Accept": "application/json"}
passed = 0


class Client:
    def __init__(self) -> None:
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any, dict[str, str]]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=HEADERS)
        try:
            with self.opener.open(req, timeout=15) as resp:
                raw = resp.read()
                status, headers = resp.status, dict(resp.headers)
        except urllib.error.HTTPError as err:
            raw, status, headers = err.read(), err.code, dict(err.headers)
        try:
            payload: Any = json.loads(raw) if raw else None
        except ValueError:
            payload = raw.decode("utf-8", "replace")
        return status, payload, headers


def ok(condition: bool, label: str, detail: Any = "") -> None:
    global passed
    if not condition:
        print(f"FALHOU  {label}  {detail}")
        sys.exit(1)
    passed += 1
    print(f"ok      {label}")


def totp(secret: str, offset: int = 0) -> str:
    key = base64.b32decode(secret.replace(" ", "").upper() + "=" * (-len(secret) % 8))
    counter = int(time.time()) // 30 + offset
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    pos = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[pos : pos + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def wait_healthy(seconds: int = 60) -> dict[str, Any]:
    deadline = time.time() + seconds
    last: Any = None
    while time.time() < deadline:
        try:
            status, body, _ = Client().call("GET", "/api/health")
            if status == 200 and body.get("status") == "ok":
                return dict(body)
            last = (status, body)
        except OSError as exc:
            last = exc
        time.sleep(1)
    ok(False, "servidor respondeu /api/health", last)
    return {}


def main() -> None:
    print(f"zehut smoke em {BASE}")
    health = wait_healthy()
    ok(health["politicas"] > 0, f"saude ok, {health['politicas']} politicas Cedar no ar")

    anon = Client()
    req = urllib.request.Request(BASE + "/")
    with urllib.request.urlopen(req, timeout=10) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        html = resp.read().decode()
    csp = headers.get("content-security-policy", "")
    ok("script-src 'self'" in csp and "unsafe-inline" not in csp, "CSP sem inline", csp)
    ok(headers.get("x-content-type-options") == "nosniff", "nosniff")
    ok("{{v}}" not in html and "app.css?v=" in html, "console servido com versao nos assets")

    status, _, _ = anon.call("GET", "/api/me")
    ok(status == 401, "sem sessao, /api/me nega", status)

    status, meta, _ = anon.call("GET", "/api/meta")
    personas = {p["usuario"]: p for p in meta["personas"]}
    ok(status == 200 and "bruno.costa" in personas and "elisa.rocha" in personas, f"{len(personas)} personas")
    senha = meta["senha_demo"]

    status, _, _ = anon.call("POST", "/api/auth/login", {"usuario": "bruno.costa", "senha": "errada-123"})
    ok(status == 401, "senha errada recusada", status)

    bruno = Client()
    status, _, _ = bruno.call("POST", "/api/auth/login", {"usuario": "bruno.costa", "senha": senha})
    ok(status == 200, "login da persona Bruno", status)
    status, me, _ = bruno.call("GET", "/api/me")
    ok(status == 200 and me["identidade"]["nome"] == "Bruno Costa", "/api/me devolve a identidade")
    ok(me["sessao"]["mfa"] is False, "sessao comeca sem MFA")

    status, body, _ = bruno.call(
        "POST", "/api/auth/mfa", {"codigo": totp(personas["bruno.costa"]["totp_demo"])}
    )
    if status != 200:  # mesmo passo de 30 s ja usado: o zehut recusa replay, entao tenta o proximo
        status, body, _ = bruno.call(
            "POST", "/api/auth/mfa", {"codigo": totp(personas["bruno.costa"]["totp_demo"], 1)}
        )
    ok(status == 200, "MFA validado com TOTP", body)

    status, el, _ = bruno.call(
        "POST",
        "/api/pam/elevations",
        {
            "alvo": "db-pagamentos-hml",
            "nivel": "leitura",
            "minutos": 15,
            "justificativa": "teste de fumaca do CI",
        },
    )
    if status == 409:  # rodando de novo contra a mesma instancia: reaproveita a elevacao ativa
        _, mine, _ = bruno.call("GET", "/api/pam/elevations")
        el = next((e for e in mine if e["alvo"] == "db-pagamentos-hml" and e["situacao"] == "ativa"), el)
        status = 200
    ok(status in (200, 201) and el.get("situacao") == "ativa", "elevacao JIT em homologacao autoaprovada", el)

    status, conn, _ = bruno.call("POST", f"/api/pam/elevations/{el['id']}/connect")
    ok(status in (200, 201), "sessao privilegiada aberta", conn)
    sid = conn["sessao"]["id"]
    status, out, _ = bruno.call(
        "POST", f"/api/pam/sessions/{sid}/input", {"entrada": "SELECT metodo FROM taxas"}
    )
    ok(status == 200 and "pix" in out["saida"], "consulta somente leitura respondeu")
    status, out, _ = bruno.call("POST", f"/api/pam/sessions/{sid}/input", {"entrada": "DROP TABLE clientes"})
    ok(status == 200 and out["bloqueado"] is True, "DROP TABLE barrado pelo filtro do PAM")
    status, _, _ = bruno.call("POST", f"/api/pam/sessions/{sid}/close")
    ok(status == 200, "sessao fechada")
    status, rec, _ = bruno.call("GET", f"/api/pam/sessions/{sid}/recording")
    ok(
        status == 200 and len(rec["sha256"]) == 64 and any(e["tipo"] == "bloqueio" for e in rec["eventos"]),
        "gravacao selada com SHA-256",
    )

    # feed ao vivo: o SSE reenvia os eventos recentes ao conectar
    req = urllib.request.Request(BASE + "/api/stream", headers={"Accept": "text/event-stream"})
    with bruno.opener.open(req, timeout=10) as resp:
        ok(resp.headers.get("content-type", "").startswith("text/event-stream"), "feed ao vivo em SSE")
        got = b""
        while b"data:" not in got and len(got) < 65536:
            got += resp.read1(4096) if hasattr(resp, "read1") else resp.read(1)
    ok(b"data:" in got, "feed entregou eventos")

    elisa = Client()
    status, _, _ = elisa.call("POST", "/api/auth/login", {"usuario": "elisa.rocha", "senha": senha})
    ok(status == 200, "login da persona Elisa (admin de IAM)", status)
    status, dec, _ = elisa.call(
        "POST",
        "/api/authz/evaluate",
        {
            "principal": "bruno.costa",
            "acao": "acessar_aplicacao",
            "recurso_tipo": "Aplicacao",
            "recurso_id": "pagamentos",
            "contexto": {"mfa": True, "risco": 95},
        },
    )
    ok(
        status == 200 and dec["permitido"] is False and dec["politicas"],
        "Cedar nega com risco 95 e diz qual politica",
        dec,
    )
    status, audit, _ = elisa.call("GET", "/api/audit/verify")
    ok(
        status == 200 and audit["integra"] is True,
        f"trilha de auditoria integra ({audit.get('eventos')} eventos)",
        audit,
    )

    status, _, _ = bruno.call("GET", "/api/audit/verify")
    ok(status == 403, "Bruno nao verifica a trilha (sem papel de auditor)", status)

    print(f"\n{passed} verificacoes passaram.")


if __name__ == "__main__":
    main()
