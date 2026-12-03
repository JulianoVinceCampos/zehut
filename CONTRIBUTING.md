# Como contribuir

## Ambiente

```bash
make install        # .venv com as dependências de desenvolvimento (Python 3.11+)
make serve          # http://localhost:8080, dados em .data/
make ci             # ruff, mypy estrito, pytest (cobertura >= 80%) e zehut check
```

Com Docker: `make up` sobe o compose e roda o teste de ponta a ponta.

## Onde mexer

| Quero… | Arquivo |
|---|---|
| mudar pessoas, papéis, aplicações, SoD, alvos | `docker/seed/*.yaml` e depois `make check` |
| mudar uma regra de acesso | `docker/policies/*.cedar` (cada política com `@id` e `@descricao`) |
| acrescentar um atributo ao contexto | `docker/policies/esquema.cedarschema`, `authz.CONTEXT_DEFAULTS` e `services/guard.py` |
| criar uma tela | `src/zehut/web/static/js/views-*.js` (registre com `Z.view`) |
| criar uma rota | `src/zehut/api/routes_*.py`, sempre passando pelo `Guard` |

## Regras

- **Toda decisão de acesso passa pelo Cedar.** Nada de `if papel == ...` em rota ou serviço.
- **Toda mudança de estado vira evento na trilha** (`rt.record`) e, se outra pessoa precisa ver, no barramento.
- **Nada de `innerHTML`, atributo `style` ou `<script>` inline.** Monte o DOM com `Z.h()`; a CSP não libera inline.
- **Dados fictícios.** Nenhum nome, e-mail, documento ou segredo real em seed, teste, print ou commit.
- Textos da interface e da documentação em português; nomes de código seguem o que já existe.
- Teste novo para cada comportamento novo. O CI exige cobertura mínima de 80%.

## Commits e PRs

Mensagens no imperativo, curtas, explicando o porquê quando não for óbvio. O PR passa pelo [CI](.github/workflows/ci.yml) inteiro, inclusive `docker compose up` e o smoke.
