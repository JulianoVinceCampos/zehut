# Mudanças

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [0.1.0] - 2026-12-03

Primeira versão pública.

### Adicionado

- IAM: diretório com 27 identidades fictícias, login scrypt, MFA TOTP com proteção contra replay, sessão com dispositivo, rede e risco.
- Autorização com Cedar: 20 políticas em 4 módulos (RBAC, ABAC, PAM, guardas), esquema validado, editor com histórico, simulador e matriz RBAC × ABAC.
- IGA: catálogo, pedidos com cadeia gestor → dono → segurança, SoD preventiva e detectiva, campanhas de revisão, reconciliação de contas.
- JML: admissão, movimentação e desligamento com revogação em cascata e rotação de segredos.
- PAM: elevação just-in-time, autoaprovação em homologação, break-glass, terminal gravado com filtro de comandos, acompanhamento e encerramento ao vivo, cofre com AES-256-GCM.
- Trilha de auditoria encadeada com HMAC-SHA256, verificação e exportação JSONL.
- Feed ao vivo por SSE filtrado por audiência.
- Console web responsivo e PWA, sem framework, com CSP estrita.
- Configuração padrão em `docker/` validada no build; `docker compose up` sobe tudo.
- CI com lint, tipos, testes em 3 versões de Python, e2e, pip-audit, gitleaks, Trivy, SBOM, `compose up` e CodeQL; release assinada com proveniência.
- Blueprint do Render para a demonstração pública.
