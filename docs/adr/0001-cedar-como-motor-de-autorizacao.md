# ADR 0001: Cedar como motor de autorização

- Situação: aceita
- Data: 2026-12-03

## Contexto

O zehut mostra RBAC e ABAC juntos e precisa responder, em cada negação, *por que* foi negado. As regras mudam com frequência (é o que a Elisa demonstra) e precisam ser auditáveis. Opções consideradas:

1. **Regras em código Python.** Rápido de começar, mas a regra fica espalhada pelas rotas, não é editável em tempo de execução e não explica a decisão.
2. **OPA com Rego.** Maduro e muito usado em Kubernetes. Rego é uma linguagem de consulta geral: poderoso, porém mais difícil de ler para quem audita, e "por que negou" exige instrumentação própria. Rodaria como processo separado ou via WASM.
3. **Cedar.** Linguagem específica para autorização (principal, ação, recurso, contexto), com esquema tipado, validação estática, `forbid` que sempre vence `permit`, negação por padrão e resposta que lista as políticas determinantes. É o motor do Amazon Verified Permissions. Disponível embutido em Python pelo `cedarpy`.

## Decisão

Cedar, embutido no processo via `cedarpy`. Políticas em quatro módulos (RBAC, ABAC, PAM, guardas), cada uma com `@id` e `@descricao`, validadas contra um esquema antes de entrar no ar. Toda decisão de acesso do sistema, inclusive o que o menu do console mostra, passa por ele.

## Consequências

- A tela de negação mostra a política exata e leva ao simulador com a mesma pergunta preenchida.
- Editar uma política no console tem efeito na próxima decisão, com versão, histórico e validação.
- As guardas `forbid` expressam invariantes (identidade inativa, autoaprovação, produção sem MFA) que nenhum `permit` futuro consegue furar.
- Dependência de um pacote nativo (`cedarpy`, Rust). Há wheels para Linux amd64/arm64, macOS e Windows, de Python 3.10 a 3.14.
- Decisões custam microssegundos; o contexto é montado a cada chamada, sem cache de decisão.
