# ADR 0003: Trilha de auditoria encadeada com HMAC

- Situação: aceita
- Data: 2026-12-03

## Contexto

Uma trilha numa tabela comum pode ser editada por quem tem acesso ao banco, e ninguém percebe. Para governança de acesso, a trilha precisa ao menos **evidenciar** adulteração. Armazenamento WORM (S3 Object Lock, ledger databases) resolve, mas foge do perfil de demonstração.

## Decisão

Cada evento guarda o hash do evento anterior e um selo `HMAC-SHA256(chave_de_assinatura, JSON canônico do evento)`. O primeiro evento aponta para 64 zeros. A gravação é serializada por um lock para a sequência não ter buracos. `verify` percorre a cadeia e devolve o primeiro evento cujo elo ou selo não confere. A gravação de cada sessão privilegiada recebe um SHA-256 que entra na cadeia quando a sessão fecha.

## Consequências

- Alterar, remover ou reordenar uma linha é detectado e localizado; a tela de auditoria e `zehut verify-audit` mostram onde.
- Sem a chave de assinatura não dá para recalcular os selos; por isso ela fica fora do banco (variável de ambiente ou `chaves.json` 0600).
- Quem tem a chave **e** o banco consegue reescrever a cadeia inteira. A mitigação em produção é exportar continuamente (JSONL) para um destino imutável, fora do alcance de quem opera o zehut.
- A escrita serializada limita a taxa de eventos, irrelevante na escala da demonstração.
