# Operação

## Subir

| Jeito | Comando | Onde abre |
|---|---|---|
| Docker Compose | `docker compose up --build` | http://localhost:8080 |
| Compose + teste de ponta a ponta | `make up` | http://localhost:8080 |
| Imagem publicada | `docker run --rm -p 8080:8080 ghcr.io/julianovincecampos/zehut:<versão>` | http://localhost:8080 |
| Sem Docker (Python 3.11+) | `make install && make serve` | http://localhost:8080 |
| Render | botão *Deploy to Render* no README (usa `render.yaml`) | `https://<serviço>.onrender.com` |

O compose monta `./docker` só leitura dentro do container e guarda o estado no volume `zehut-data`. A imagem já traz uma cópia de `docker/`, então ela também roda sozinha.

## Variáveis

Nenhuma é obrigatória. Exemplo comentado em [`.env.example`](../.env.example).

| Variável | Padrão | Para que serve |
|---|---|---|
| `PORT` | `8080` | porta HTTP do processo |
| `ZEHUT_HOST` | `127.0.0.1` (`0.0.0.0` na imagem) | interface de escuta |
| `ZEHUT_CONFIG_DIR` | `./docker` (`/app/docker` na imagem) | pasta com `seed/` e `policies/` |
| `ZEHUT_DATA_DIR` | `.data` (`/data` na imagem) | banco, chaves geradas e alvos simulados |
| `ZEHUT_DATABASE_URL` | SQLite em `ZEHUT_DATA_DIR` | URL SQLAlchemy |
| `ZEHUT_SIGNING_KEY` | gerada em `chaves.json` | assina a trilha (HMAC); mínimo 32 caracteres |
| `ZEHUT_MASTER_KEY` | gerada em `chaves.json` | cifra o cofre (AES-256-GCM); mínimo 32 caracteres |
| `ZEHUT_DEMO_PASSWORD` | a de `personas.yaml` | senha das personas |
| `ZEHUT_SESSION_TTL` | `7200` | duração da sessão em segundos (mínimo 300) |
| `ZEHUT_SECURE_COOKIES` | `false` | cookie `Secure` e HSTS; ligue atrás de HTTPS |
| `ZEHUT_TRUST_PROXY` | `false` | lê `X-Forwarded-For`/`-Proto`; ligue só atrás de um proxy de confiança |
| `FORWARDED_ALLOW_IPS` | `*` | de quais IPs o uvicorn aceita cabeçalhos de proxy (com `ZEHUT_TRUST_PROXY`) |
| `ZEHUT_AUTO_RESET_HOURS` | `0` | restaura a configuração padrão a cada N horas |
| `ZEHUT_RESET_ON_BOOT` | `false` | recria o banco a partir de `docker/` a cada subida |
| `ZEHUT_BIND`, `ZEHUT_PORT` | `127.0.0.1`, `8080` | só no compose: interface e porta no host |

Trocar a chave mestra torna os segredos do cofre ilegíveis. O zehut detecta isso na subida e recarrega a demonstração em vez de falhar.

## Comandos

```bash
zehut serve            # API + console
zehut check            # valida docker/ (YAML, referências, esquema e políticas Cedar)
zehut seed --reset     # apaga o estado e recarrega docker/
zehut verify-audit     # confere a cadeia da trilha (sai com 2 se quebrada)
zehut ping             # consulta /api/health local (HEALTHCHECK da imagem)
```

No compose: `docker compose exec zehut zehut verify-audit`. No Python local: `python -m zehut <comando>`.

| `make` | O que faz |
|---|---|
| `make ci` | ruff, mypy, pytest com cobertura e `check` |
| `make up` / `make down` / `make logs` | compose |
| `make reset` | `seed --reset` e reinicia o container |
| `make smoke URL=…` | teste de ponta a ponta contra qualquer instância |
| `make audit` | pip-audit nas dependências fixadas |

## Saúde e observabilidade

- `GET /api/health`: versão, número de políticas no ar, assinantes do feed, origem das chaves (`ambiente`, `arquivo` ou `efemera`) e a impressão digital da configuração carregada.
- Logs em texto no stdout (uvicorn e `zehut.*`).
- A trilha exporta em JSONL por `GET /api/audit/export` (sessão com papel de auditoria ou IAM).

## Backup e restauração

O estado inteiro está em `ZEHUT_DATA_DIR`: `zehut.sqlite`, `chaves.json` e `alvos/`. Para copiar um volume do compose:

```bash
docker compose stop zehut
docker run --rm -v zehut_zehut-data:/data -v "$PWD":/backup alpine tar czf /backup/zehut-data.tgz -C /data .
docker compose start zehut
```

Guarde `chaves.json` junto com o banco: sem a chave de assinatura a trilha não verifica, e sem a mestra o cofre não abre.

## Render

`render.yaml` cria um serviço web Docker no plano gratuito com:

- `ZEHUT_SIGNING_KEY` e `ZEHUT_MASTER_KEY` geradas pelo Render;
- `ZEHUT_SECURE_COOKIES=true` e `ZEHUT_TRUST_PROXY=true` (HTTPS termina no proxy do Render);
- `ZEHUT_RESET_ON_BOOT=true` e `ZEHUT_AUTO_RESET_HOURS=6`: o plano gratuito não tem disco persistente e dorme depois de 15 minutos sem visita, então cada subida começa limpa e uma instância acordada por muito tempo se restaura sozinha;
- *health check* em `/api/health` e deploy automático a cada push na `main`.

O feed ao vivo usa SSE numa conexão HTTP comum, que o proxy do Render repassa sem configuração extra.
