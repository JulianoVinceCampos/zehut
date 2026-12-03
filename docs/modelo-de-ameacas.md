# Modelo de ameaças

Escopo: a demonstração pública (Render, plano gratuito) e a instalação local por `docker compose`. Os dados são fictícios, então o ativo a proteger não é o conteúdo, e sim **a integridade da demonstração** (um visitante não pode quebrar a experiência dos outros nem usar o zehut como trampolim) e **a credibilidade dos controles** (o que o console diz que impede tem de ser impedido de verdade).

## Ativos

| Ativo | Por que importa |
|---|---|
| Chave de assinatura | assina a trilha (HMAC); com ela dá para forjar eventos |
| Chave mestra | cifra o cofre (AES-256-GCM) |
| Sessões | cookie dá o acesso da persona |
| Políticas Cedar | decidem tudo; editáveis pela Elisa |
| Trilha de auditoria | prova do que aconteceu |
| Servidor | processo, sistema de arquivos e rede do container |

## Fronteiras de confiança

1. Navegador → API (internet, HTTPS no Render).
2. API → alvos do PAM (no mesmo processo, mas tratados como sistemas externos).
3. Configuração em `docker/` → banco (entrada confiável, mas validada).
4. Proxy do Render → API (`X-Forwarded-*`).

## Ameaças e controles (STRIDE)

| # | Ameaça | Controle | Onde |
|---|---|---|---|
| S1 | Força bruta na senha das personas | depois de 5 falhas em 15 min, atraso exponencial por (origem, usuário), até 15 min; usuário inexistente custa o mesmo scrypt (hash fictício) | `services/auth.py` |
| S2 | Visitante trava a persona de todos | o atraso conta por (origem, usuário), então quem erra só atrasa a si mesmo; as falhas recentes do usuário somam até 20 pontos de risco às sessões dele, sem bloquear | `LoginThrottle` |
| S3 | Reuso de código TOTP interceptado | cada passo de 30 s vale uma vez (`totp_last_step`) | `security.verify_totp` |
| S4 | Roubo de sessão por XSS | cookie HttpOnly; CSP sem `unsafe-inline`; DOM montado sem `innerHTML` | `middleware.py`, `core.js` |
| S5 | IP forjado para parecer "rede corporativa" | `X-Forwarded-For` ignorado sem `ZEHUT_TRUST_PROXY`; uvicorn só lê cabeçalhos de proxy quando configurado | `__main__.py`, `deps.client_ip` |
| T1 | Alterar a trilha direto no banco | cadeia de hash + HMAC; verificação aponta o primeiro evento inválido | `audit.py` |
| T2 | Trocar o ciphertext de um segredo por outro | id do segredo como dado associado do GCM | `security.Cipher` |
| T3 | Política maliciosa ou quebrada | validação contra o esquema antes de entrar no ar; só `admin-iam` edita; histórico e restauração | `services/policies.py` |
| T4 | Gravação de sessão adulterada | SHA-256 da gravação entra na trilha encadeada ao fechar | `services/pam.py` |
| R1 | "Não fui eu" | toda ação e toda negação relevante viram evento com ator, IP, dispositivo e rede | `Runtime.record` |
| I1 | Ver dados de outra pessoa pela API | toda rota passa pelo Guard; listagens filtram pelo que a sessão pode ver | `services/guard.py` |
| I2 | Feed ao vivo vazar eventos | filtro por audiência no servidor, não no navegador | `events.visible_to` |
| I3 | Senha do cofre exposta no celular | guarda `guarda-segredo-fora-do-celular` | `guardas.cedar` |
| I4 | Token de sessão vazado do banco | só o SHA-256 do token é gravado | `services/auth.py` |
| D1 | Consulta pesada no alvo SQL | *progress handler* interrompe a consulta; no máximo 50 linhas por resposta | `services/sandbox.py` |
| D2 | Inundar a trilha com negações | capacidades do console são avaliadas em modo silencioso; o feed guarda histórico limitado | `Guard.capabilities`, `EventBus` |
| D3 | Container consumir o host | `mem_limit`, `pids_limit`, raiz só leitura | `docker-compose.yml` |
| E1 | Escrever no banco pelo nível leitura | SQLite aberto com `mode=ro` e *authorizer* que nega escrita | `sandbox.SqlHandle` |
| E2 | Um visitante estragar o banco do outro no nível admin | cópia em memória exclusiva por sessão | `sandbox.SqlHandle` |
| E3 | Executar comando no servidor pelo terminal | shell simulado: conjunto fechado de comandos, nada chega ao sistema operacional | `sandbox.ShellHandle` |
| E4 | CSRF | cabeçalho `X-Requested-With: zehut` obrigatório e `Origin` igual ao host; cookie SameSite=Lax | `middleware.py` |
| E5 | Aprovar o próprio pedido | guarda `guarda-sem-autoaprovacao` e `abac-aprovador-designado` | `guardas.cedar`, `abac.cedar` |
| E6 | Escapar do container | usuário 10001 sem shell, `cap_drop: ALL`, `no-new-privileges` | `Dockerfile`, compose |

## Riscos aceitos

- **Sementes TOTP públicas.** É o que permite a qualquer visitante passar pelo MFA. Em produção cada pessoa cadastra a sua e ela nunca sai do servidor.
- **Senha única das personas, publicada no README.** Mesma razão. O atraso de login ainda vale, para o recurso não ser usado como alvo de força bruta.
- **Dados mudados por visitantes.** A restauração automática (6 h no Render) e a semente nova a cada subida limitam o efeito.
- **Um processo só.** Sem alta disponibilidade e com barramento em memória; aceitável para a demonstração ([ADR 0002](adr/0002-processo-unico-sqlite-e-barramento-em-memoria.md)).
- **`/api/docs`.** O Swagger UI fica fora da CSP estrita porque carrega recursos próprios; a API que ele chama tem os mesmos controles.

## Cadeia de suprimentos

Dependências de runtime fixadas em `requirements.txt` e auditadas pelo `pip-audit`; gitleaks no histórico inteiro; Trivy na imagem e no Dockerfile; CodeQL em Python e JavaScript; imagem de release assinada com cosign e com atestados de SBOM e proveniência SLSA; Dependabot semanal para pip, Actions e imagem base.
