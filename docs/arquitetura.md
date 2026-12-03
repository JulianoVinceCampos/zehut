# Arquitetura

Um processo Python serve a API, o console e o feed ao vivo. O estado fica num SQLite; a configuração padrão vem de `docker/`. A escolha por um processo só é deliberada para a demonstração (veja o [ADR 0002](adr/0002-processo-unico-sqlite-e-barramento-em-memoria.md)); os pontos de troca para um perfil de produção estão no fim.

```mermaid
flowchart TB
  subgraph web[src/zehut/web]
    HTML[index.html + sw.js<br/>PWA, CSP estrita]
    JS[core.js · views-*.js · main.js<br/>roteador por hash, DOM sem innerHTML]
  end
  subgraph api[src/zehut/api]
    MW[SecurityMiddleware<br/>CSP, CSRF, cabeçalhos]
    R[routes_core · routes_iga<br/>routes_pam · routes_admin]
    DEP[deps: sessão, IP, Guard]
  end
  subgraph core[src/zehut]
    RT[Runtime<br/>config, chaves, motor, barramento]
    G[services/guard.py<br/>Principal, risco, contexto]
    PDP[authz.py<br/>PolicyEngine sobre cedarpy]
    SVC[services/<br/>auth · directory · iga · jml · pam · policies]
    SB[services/sandbox.py<br/>alvos SQLite e shell simulado]
    AUD[audit.py<br/>cadeia HMAC]
    BUS[events.py<br/>EventBus + SSE]
    M[services/maintenance.py<br/>a cada 5 s]
  end
  DB[(SQLite)]
  CFG[[docker/seed + docker/policies]]

  JS -->|fetch + X-Requested-With| MW --> R --> DEP --> G --> PDP
  R --> SVC --> G
  SVC --> AUD --> DB
  SVC --> DB
  SVC --> SB
  SVC --> BUS -->|SSE filtrado| JS
  M --> SVC
  CFG -->|seed.py valida e carrega| RT
  RT --> PDP
```

## Caminho de uma requisição

1. **Middleware** (`api/middleware.py`): em métodos que mudam estado sob `/api/`, exige o cabeçalho `X-Requested-With: zehut` e, se houver `Origin`, que ele seja o próprio host. Aplica CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `Permissions-Policy`, `Cache-Control: no-store` na API e, com cookies seguros, HSTS.
2. **Sessão** (`api/deps.py`): lê o cookie, busca a sessão pelo SHA-256 do token, confere expiração e se a identidade continua ativa. Monta o `Principal`.
3. **Guard** (`services/guard.py`): calcula o risco da sessão, junta os atributos (MFA e idade, hora no fuso da empresa, dia, dispositivo, rede, risco) com o que a rota acrescenta (`designado`, `elevacao_ativa`, `nivel_elevacao`…) e pergunta ao Cedar.
4. **Cedar** (`authz.py`): monta as entidades (usuário com papéis e grupos de aplicação como pais, aplicação, alvo privilegiado), avalia e devolve a decisão com as políticas determinantes. Negações vão para a trilha e para o feed.
5. **Serviço**: faz o trabalho dentro de uma transação, registra na trilha e publica o evento.
6. **Resposta**: em caso de negação, `403` com `decisao.politicas`, que o console mostra com o link para o simulador.

## Autorização

- **Esquema** (`docker/policies/esquema.cedarschema`): tipos `Usuario` (in `Papel`, `GrupoAplicacao`), `Aplicacao`, `AlvoPrivilegiado`, `Console`, e o registro `Contexto`. As políticas são validadas contra ele antes de entrar no ar.
- **Módulos**: `rbac`, `abac`, `pam`, `guardas`. Cada política tem `@id` e `@descricao`, obrigatórios.
- **Versionamento**: o texto de cada módulo fica no banco com versão, autor e nota. Salvar valida, grava a versão nova, recarrega o motor e publica `politica.alterada`. *Restaurar padrão* relê `docker/policies/`.
- **Capacidades do console**: `/api/me` devolve o que a sessão pode fazer (`pode`), calculado pelo Cedar contra `Console::"zehut"`. O menu do console é filtrado por isso, mas é só conveniência: a API decide de novo em cada chamada.

## Tempo real

- `EventBus` em memória com histórico curto. Serviços rodam em threads (rotas síncronas do FastAPI) e publicam com segurança para o loop asyncio.
- `/api/stream` (SSE) reenvia os eventos recentes ao conectar, manda `: ping` depois de 20 s sem eventos e filtra cada evento por audiência: `todos`, `privilegiado` (quem pode monitorar sessões) e a lista `para` (beneficiário, aprovadores, a pessoa afetada).
- O console deduplica por id, mostra toasts "Para você" e redesenha a tela aberta quando um evento relevante chega, sem perder rolagem nem o que está sendo digitado.

## PAM

- **Alvos** (`docker/seed/pam.yaml`): banco de pagamentos de produção e de homologação (SQLite com dados fictícios) e um servidor Linux simulado.
- **Conexão**: exige elevação ativa para o alvo. A sessão nasce com id aleatório, grava cada entrada e saída com tempo relativo, e fecha quando a pessoa sai, a elevação expira ou a segurança encerra.
- **Filtro**: expressões regulares por tipo de alvo, avaliadas antes do alvo. O bloqueio vira evento crítico.
- **Isolamento**: nível leitura abre o arquivo com `mode=ro` e um *authorizer* do SQLite nega toda escrita; nível admin recebe uma cópia em memória exclusiva; cada consulta tem tempo máximo e limite de linhas. O shell responde a um conjunto fechado de comandos sem tocar o sistema operacional.
- **Cofre**: segredo cifrado com AES-256-GCM usando o id do segredo como dado associado (um ciphertext não pode ser trocado de linha). Retirada tem validade; devolução ou expiração rotaciona.

## Auditoria

`audit.py` serializa cada evento em JSON canônico (seq, horário, ator, ação, categoria, alvo, resultado, severidade, mensagem, detalhes, hash anterior) e grava `HMAC-SHA256(chave, canônico)`. A verificação percorre a cadeia e para no primeiro evento cujo elo ou selo não confere. Um lock serializa a escrita para a sequência não ter buracos.

## Configuração e semente

`seed.py` lê os YAML e as políticas, valida tudo de uma vez (referências cruzadas, CIDRs, base32 das sementes, esquema e políticas do Cedar) e calcula uma impressão digital do conjunto. Na primeira subida, ou com `ZEHUT_RESET_ON_BOOT`, ou se a chave mestra mudou (segredos antigos ilegíveis), o banco é recriado a partir da semente. `Restaurar demonstração` faz o mesmo sob demanda, sem derrubar as sessões das personas.

## Frontend

JavaScript sem framework e sem etapa de build. `core.js` define o namespace `Z` com o construtor de DOM `h()` (nó a nó, sem `innerHTML`), cliente da API com tratamento de 401/403/MFA, TOTP em JS puro (para a demo calcular o código), roteador e contexto de tela. Cada `views-*.js` registra telas. O servidor injeta no HTML e no service worker um hash do conteúdo dos arquivos, então um deploy novo invalida o cache sozinho. O service worker guarda só a casca estática; nada de `/api` vai para cache.

## Do perfil de demonstração para produção

| Peça | Hoje | Troca |
|---|---|---|
| Banco | SQLite | PostgreSQL (`ZEHUT_DATABASE_URL`, extra `postgres`) |
| Barramento | memória, um processo | Redis Streams ou NATS para vários workers |
| Chaves | arquivo 0600 ou variável | cofre (Vault/OpenBao, KMS) injetando `ZEHUT_*_KEY` |
| Autenticação | senha + TOTP local | OIDC/SAML de um IdP (Keycloak, Entra ID) mantendo o MFA por passo |
| Alvos do PAM | simulados | proxy real (SSH/PostgreSQL) com a mesma gravação e filtro |
| Trilha | tabela no banco | envio contínuo para um armazenamento WORM ou SIEM |
