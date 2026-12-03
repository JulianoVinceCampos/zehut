# Mudanças

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado

- Tela de entrada em 3D: globo de identidades em canvas (pacotes permitidos atravessam o escudo, negados ricocheteiam), cartão de vidro com inclinação, credenciais padrão preenchidas e copiáveis, carrossel 3D das personas com arraste, setas e teclado.
- Zé, o instrutor animado: tour de boas-vindas depois do login, tour de cada tela, balões de dica sobre cada parte e sugestão na primeira visita; lembra o que já foi visto, respeita `prefers-reduced-motion` e funciona por teclado e leitor de tela.
- Empresa maior: 55 identidades em 11 departamentos (Dados, Prevenção a Fraudes e Jurídico novos), 12 aplicações (Kubernetes, antifraude, data warehouse, contratos e Jira), 19 papéis, 6 regras de SoD e mais contas órfãs e dormentes para reconciliar.
- Cenário inicial (`docker/seed/cenario.yaml`): pedidos em várias etapas da cadeia, elevações pendentes, sessões gravadas com comandos bloqueados, break-glass esperando revisão e duas campanhas (uma encerrada, uma aberta). O cenário é validado com o resto do seed e passa pelas regras do próprio console.
- Novos alvos do PAM: banco da folha de pagamento (`db-folha-prod`, com um ajuste salarial lançado e aprovado pela mesma pessoa) e servidor do motor antifraude (`srv-antifraude-01`).
- Personas Helena (financeiro), Paula (desenvolvimento) e Larissa (pessoas), cada uma com trabalho esperando no login.

### Corrigido

- Break-glass agora aparece para o dono do alvo, que faz a revisão posterior.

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
