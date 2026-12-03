# zehut

**Identidade e acesso de ponta a ponta, em tempo real.** IAM, IGA e PAM no mesmo console: RBAC e ABAC avaliados pelo [Cedar](https://www.cedarpolicy.com/) a cada clique, pedidos com aprovação em cadeia, segregação de funções, revisões de acesso, admissão e desligamento, elevação just-in-time com sessão gravada, cofre de senhas e trilha de auditoria encadeada por hash. Funciona no navegador e no celular.

[![ci](https://github.com/JulianoVinceCampos/zehut/actions/workflows/ci.yml/badge.svg)](https://github.com/JulianoVinceCampos/zehut/actions/workflows/ci.yml)
[![codeql](https://github.com/JulianoVinceCampos/zehut/actions/workflows/codeql.yml/badge.svg)](https://github.com/JulianoVinceCampos/zehut/actions/workflows/codeql.yml)
[![licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)

> *Zehut* (זהות) é "identidade" em hebraico.

**Demo ao vivo:** https://zehut.onrender.com
Senha de todas as personas: `zehut-2026`. O código do segundo fator aparece na própria tela.
No plano gratuito a primeira visita pode levar cerca de um minuto para acordar a instância.

A empresa (Vértice Pay, uma fintech de pagamentos), as pessoas, as contas e os dados são fictícios. O que é real é o sistema: login com scrypt, MFA TOTP (RFC 6238), sessões em cookie HttpOnly, decisões do Cedar, consultas SQL de verdade nos alvos do PAM, cifragem AES-256-GCM no cofre e a cadeia HMAC da auditoria.

---

## Em 5 minutos

Abra o console em **duas janelas** (uma anônima) ou no computador e no celular. Tudo o que uma persona faz aparece na hora para a outra.

A tela de entrada já traz usuário e senha da demonstração preenchidos; gire o carrossel 3D para escolher outra persona. Depois do login, o **Zé**, o instrutor do zehut, faz um tour guiado do painel. Em qualquer tela, clique nele (ou no **?** da barra do topo) para ver o tour daquela tela ou espalhar balões de dica sobre cada parte.

1. **Ana** (atendimento) pede o papel *Suporte a pagamentos* no catálogo. **Marcos**, o gestor dela, aprova pelo celular; como a aplicação é sensível, o pedido segue para **Diego**, o dono. Ana vê cada etapa andar ao vivo e o acesso aparece no perfil dela na hora.
2. **Ana** tenta abrir a Plataforma de Pagamentos e o ABAC barra: a tela mostra qual política do Cedar negou e um link para abrir a mesma decisão no simulador.
3. **Bruno** (SRE) pede elevação ao banco de produção. Carla aprova, o zehut exige MFA, e Bruno abre um terminal gravado: `SELECT` funciona, `DROP TABLE` é barrado pelo filtro antes de chegar ao banco.
4. **Elisa** (IAM) acompanha a sessão do Bruno tecla a tecla e pode encerrá-la. Depois edita uma política Cedar; a próxima decisão já usa o texto novo.
5. **Fábio** (auditoria) verifica a integridade da trilha: qualquer linha alterada no banco quebra a cadeia e a verificação aponta onde.

| Persona | Cargo | O que testar |
|---|---|---|
| `ana.ribeiro` | Analista de Atendimento N2 | pedir acesso, ser barrada pelo ABAC |
| `marcos.teixeira` | Coordenador de Atendimento | gestor da Ana: aprova pedidos e revisa o acesso da equipe |
| `bruno.costa` | Engenheiro SRE Sênior | elevação JIT, MFA, terminal gravado, break-glass |
| `carla.mendes` | Gerente de SRE e Plataforma | aprovar pedidos e elevações, dona dos alvos de produção |
| `diego.alves` | Head de Produto Pagamentos | dono da aplicação, etapa de dono nas aprovações |
| `elisa.rocha` | Especialista em IAM | políticas Cedar, campanhas, admissão e desligamento, sessões |
| `fabio.lima` | Auditor Interno | trilha de auditoria, gravações, quem acessa o quê |
| `gustavo.nunes` | Desenvolvedor (prestador) | guarda de horário e vínculo terceirizado |
| `helena.campos` | Diretora Financeira | pedido com conflito de SoD que ainda passa pela segurança, revisão de acessos com conflito |
| `paula.souza` | Gerente de Desenvolvimento | dona do GitHub e do Jira: aprova a equipe, revisa administradores da organização |
| `larissa.dias` | Gerente de Pessoas | dona da folha: decide a elevação ao banco da folha, revisa quem altera salários |

### A empresa já está funcionando

A demonstração não abre vazia. O [`cenario.yaml`](docker/seed/cenario.yaml) põe trabalho em andamento na mesa de cada persona, e tudo passa pelas mesmas regras do console: a cadeia de aprovação, o conflito de SoD e o risco de cada pedido são calculados pelo zehut, e os comandos das sessões gravadas rodam de verdade no alvo simulado, com o filtro do PAM.

- **Pedidos esperando decisão**: Marcos tem três da equipe dele; Diego decide a etapa de dono de um pedido que o gestor já aprovou; Helena, Carla e Paula também têm os seus; Elisa decide a etapa de segurança de um pedido com conflito de SoD.
- **Elevações pendentes**: um DBA pede admin no banco de pagamentos, um analista de fraudes pede leitura no servidor antifraude e um analista de RH pede leitura no banco da folha.
- **Histórico para investigar**: sessões gravadas com comandos bloqueados (um `DELETE` em produção, uma leitura de `/etc/shadow` que fez a Carla encerrar a sessão), um break-glass esperando a revisão da dona do alvo, pedidos aprovados e negados, uma campanha antiga mantida em lote sem análise.
- **Uma campanha de revisão aberta** só com o que um visitante consegue decidir: os itens que sobram estão com revisores que têm login.
- **Casos plantados para achar**: um desligado com acesso ao CRM, um afastado administrando o data warehouse, um acesso de produção sem uso há meses, um prestador com dados pessoais e, dentro do banco da folha, um ajuste salarial lançado e aprovado pela mesma pessoa.

Restaurar a demonstração (Elisa, ou sozinha a cada 6 horas no Render) volta tudo a este ponto, com os horários contados a partir dali.

## Rodar na sua máquina

Só precisa de Docker:

```bash
git clone https://github.com/JulianoVinceCampos/zehut.git
cd zehut
docker compose up --build
```

Abra http://localhost:8080. Na primeira subida o zehut lê a pasta [`docker/`](docker/) (pessoas, papéis, aplicações, políticas Cedar, alvos do PAM), valida tudo, gera as chaves e semeia o banco. Nenhuma variável precisa ser definida.

- **No celular pela rede local:** `ZEHUT_BIND=0.0.0.0 docker compose up --build` e abra `http://<ip-do-computador>:8080`.
- **Teste de ponta a ponta:** `make up` sobe e roda [`scripts/smoke.py`](scripts/smoke.py) (login, MFA, elevação, terminal, feed ao vivo, Cedar, trilha).
- **Sem Docker** (Python 3.11+): `make install && make serve`.
- **Voltar ao padrão:** menu da conta → *Restaurar demonstração* (como Elisa), ou `make reset`.

Todas as variáveis opcionais estão em [`.env.example`](.env.example).

## O que tem dentro

| Área | No zehut |
|---|---|
| **IAM** | diretório com 55 identidades em 11 departamentos, login scrypt, MFA TOTP com proteção contra replay, sessão com dispositivo, rede e pontuação de risco |
| **RBAC** | 19 papéis com direitos em 12 aplicações, acesso de nascimento por departamento e por ter subordinados |
| **ABAC** | contexto em toda decisão: MFA e idade do MFA, horário, dia da semana, rede, dispositivo, risco, vínculo, nível de acesso, sensibilidade do recurso |
| **Autorização** | 20 políticas Cedar em 4 módulos (RBAC, ABAC, PAM, guardas) com esquema validado; editor com validação, histórico e simulador; matriz RBAC × ABAC |
| **IGA** | catálogo, pedidos com cadeia gestor → dono → segurança, SoD preventiva e detectiva, campanhas de revisão, reconciliação de contas órfãs, dormentes e excedentes |
| **Ciclo de vida** | admissão, movimentação e desligamento (JML) com revogação em cascata e rotação dos segredos que a pessoa viu |
| **PAM** | elevação just-in-time com aprovação, autoaprovação em homologação, break-glass com revisão posterior, sessões gravadas com SHA-256, filtro de comandos, cofre com retirada, devolução e rotação |
| **Auditoria** | cada evento leva o hash do anterior e é selado com HMAC-SHA256; verificação e exportação em JSONL |
| **Tempo real** | feed SSE filtrado por quem pode ver cada evento; telas se atualizam sozinhas |
| **Web e celular** | console responsivo com barra inferior no celular, PWA instalável, sem framework e sem nada inline (CSP estrita) |

## Arquitetura

```mermaid
flowchart LR
  subgraph cliente[Navegador ou celular]
    UI[Console PWA<br/>JS sem framework]
  end
  subgraph zehut[Processo zehut]
    API[FastAPI<br/>CSRF, CSP, cookies]
    G[Guard<br/>risco + contexto]
    C[(Cedar<br/>políticas + esquema)]
    S[Serviços<br/>IAM · IGA · JML · PAM]
    A[Trilha<br/>HMAC encadeado]
    B[Barramento<br/>de eventos]
    X[Alvos simulados<br/>SQLite + shell]
  end
  D[(SQLite<br/>estado)]
  CFG[[docker/<br/>seed + políticas]]
  UI -- REST --> API
  API -- SSE --> UI
  API --> G --> C
  API --> S
  S --> G
  S --> A --> D
  S --> D
  S --> X
  S --> B --> API
  CFG -- semente e restauração --> S
```

Toda rota passa pelo **Guard**, que monta o contexto (MFA, rede, horário, risco) e pergunta ao Cedar. A resposta volta com as políticas que decidiram, e é isso que a tela mostra quando nega algo. Detalhes em [docs/arquitetura.md](docs/arquitetura.md); o porquê das escolhas nos [ADRs](docs/adr/).

## Configuração padrão em `docker/`

```
docker/
├── seed/
│   ├── organizacao.yaml   empresa, departamentos, redes corporativas, horário
│   ├── identidades.yaml   55 pessoas, gestores, vínculo, nível de acesso
│   ├── aplicacoes.yaml    12 aplicações, donos, sensibilidade, direitos
│   ├── papeis.yaml        19 papéis e o acesso de nascimento
│   ├── atribuicoes.yaml   quem já tem o quê (inclusive conflitos de SoD de propósito)
│   ├── contas.yaml        contas nas aplicações (órfãs e dormentes para a reconciliação)
│   ├── sod.yaml           6 regras de segregação de funções
│   ├── pam.yaml           5 alvos privilegiados, cofre e filtros de comando
│   ├── personas.yaml      quem tem login na demonstração
│   └── cenario.yaml       o trabalho em andamento quando a demonstração abre
└── policies/
    ├── esquema.cedarschema
    ├── rbac.cedar  abac.cedar  pam.cedar  guardas.cedar
```

Edite um YAML ou uma política e confira antes de subir:

```bash
make check     # ou: docker compose run --rm zehut check
```

O `check` valida referências cruzadas (gestor existe, direito existe, dono existe…), o esquema e as políticas do Cedar, e falha dizendo o arquivo e o campo. O build da imagem roda o mesmo `check` e não termina se a configuração estiver inválida.

## Segurança

- Sem framework de front-end e sem `innerHTML`: o DOM é montado nó a nó, e a CSP não libera `unsafe-inline`.
- Cookie de sessão HttpOnly e SameSite; token guardado só como hash no banco; CSRF por cabeçalho próprio mais conferência de `Origin`.
- Tentativas de login com atraso exponencial por origem e usuário (um visitante não consegue travar a persona dos outros).
- Cabeçalhos `X-Forwarded-*` só valem com `ZEHUT_TRUST_PROXY=true`: sem proxy, o cliente não escolhe o próprio IP (e com ele a "rede corporativa").
- Alvos do PAM isolados: o nível leitura abre o SQLite só leitura e um *authorizer* recusa escrita; o nível admin recebe uma cópia em memória só daquela sessão; o shell é simulado e nada executa no sistema operacional.
- Container sem root, raiz só leitura, sem capacidades.

Modelo de ameaças em [docs/modelo-de-ameacas.md](docs/modelo-de-ameacas.md). Para relatar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Qualidade

O [CI](.github/workflows/ci.yml) roda em todo push: ruff, mypy estrito, pytest com cobertura mínima de 80% em Python 3.11, 3.12 e 3.13, validação de `docker/`, teste de ponta a ponta sem Docker, pip-audit, gitleaks no histórico inteiro, build da imagem com smoke endurecido (sem root, só leitura, sem capacidades), Trivy na imagem e no Dockerfile, SBOM SPDX e o caminho exato de quem clona: `docker compose up --wait` seguido do smoke. CodeQL analisa Python e JavaScript. Tags `v*` publicam a imagem multi-arquitetura no GHCR, assinada com cosign e com atestados de SBOM e proveniência SLSA.

## Deploy

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/JulianoVinceCampos/zehut)

O [`render.yaml`](render.yaml) sobe a demonstração no plano gratuito do Render com chaves geradas pela plataforma, cookies `Secure`, restauração automática a cada 6 horas e semente nova a cada subida. Outras opções e todas as variáveis em [docs/operacao.md](docs/operacao.md).

## Documentação

- [Conceitos](docs/conceitos.md): IAM, IGA, PAM, RBAC, ABAC e onde cada um aparece no zehut
- [Arquitetura](docs/arquitetura.md)
- [Modelo de ameaças](docs/modelo-de-ameacas.md)
- [Operação](docs/operacao.md): variáveis, comandos, deploy, backup
- [Decisões de arquitetura](docs/adr/)
- [Como contribuir](CONTRIBUTING.md) · [Mudanças](CHANGELOG.md)

## Licença

[MIT](LICENSE) © Juliano Vince de Campos
