"""Linha de comando.

python -m zehut serve            sobe API + console (porta 8080 ou $PORT)
python -m zehut check            valida docker/seed e docker/policies sem subir nada
python -m zehut seed --reset     recarrega os dados padrao no banco
python -m zehut verify-audit     confere a cadeia da trilha de auditoria
python -m zehut ping             consulta /api/health do servidor local (HEALTHCHECK do container)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from .authz import PolicyEngine, PolicyError
from .config import ConfigError, _truthy, load_settings
from .seed import SeedError, read_bundle


def _check() -> int:
    settings = load_settings()
    try:
        bundle = read_bundle(settings.config_dir)
        engine = PolicyEngine(bundle.schema)
        catalog = engine.load(bundle.policies)
    except (SeedError, PolicyError) as exc:
        print(f"invalido:\n{exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "config": str(settings.config_dir),
                "identidades": len(bundle.identities),
                "aplicacoes": len(bundle.applications),
                "papeis": len(bundle.roles),
                "regras_sod": len(bundle.sod),
                "alvos_pam": len(bundle.pam.get("alvos") or []),
                "politicas": [p.id for p in catalog],
                "impressao": bundle.fingerprint,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _ping() -> int:
    import urllib.request

    url = f"http://127.0.0.1:{os.environ.get('PORT', '8080')}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:  # noqa: S310 - URL fixa, so loopback
            body = json.loads(resp.read())
    except (OSError, ValueError) as exc:
        print(f"indisponivel: {exc}", file=sys.stderr)
        return 1
    return 0 if body.get("status") == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zehut", description="IAM, IGA e PAM de ponta a ponta")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="sobe API + console")
    serve.add_argument("--host", default=os.environ.get("ZEHUT_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    sub.add_parser("check", help="valida a configuracao em docker/")
    seed = sub.add_parser("seed", help="carrega os dados padrao")
    seed.add_argument("--reset", action="store_true", help="apaga o estado atual antes")
    sub.add_parser("verify-audit", help="confere a trilha de auditoria")
    sub.add_parser("ping", help="consulta /api/health do servidor local")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    try:
        if args.cmd == "check":
            return _check()
        if args.cmd == "ping":
            return _ping()
        if args.cmd == "serve":
            import uvicorn

            # Cabecalhos X-Forwarded-* so valem atras de um proxy de confianca (Render,
            # ingress). Sem isso qualquer cliente escolheria o proprio IP e, com ele,
            # a "rede corporativa" que entra no contexto do Cedar.
            behind_proxy = _truthy(os.environ.get("ZEHUT_TRUST_PROXY"))
            uvicorn.run(
                "zehut.api.app:create_app",
                factory=True,
                host=args.host,
                port=args.port,
                proxy_headers=behind_proxy,
                forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "*") if behind_proxy else None,
                server_header=False,
                log_level="info",
            )
            return 0

        from .runtime import Runtime

        rt = Runtime(load_settings())
        if args.cmd == "seed":
            if args.reset:
                print(json.dumps(rt.reset("cli", "zehut seed --reset"), ensure_ascii=False))
            else:
                print(json.dumps(rt.bootstrap(), ensure_ascii=False, default=str))
            return 0
        if args.cmd == "verify-audit":
            with rt.db.scope() as db:
                result = rt.audit.verify(db)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["integra"] else 2
    except (ConfigError, SeedError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
