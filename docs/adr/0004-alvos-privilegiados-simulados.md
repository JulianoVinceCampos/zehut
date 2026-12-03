# ADR 0004: Alvos privilegiados simulados e isolados

- Situação: aceita
- Data: 2026-12-03

## Contexto

O PAM só convence se a sessão privilegiada for real: comandos de verdade, saída de verdade, gravação e bloqueio. Mas numa demonstração pública, dar shell ou banco reais a qualquer visitante é abrir o servidor.

## Decisão

Dois tipos de alvo, ambos dentro do processo e sem acesso ao sistema operacional:

- **SQL**: bancos SQLite com dados fictícios. As consultas rodam de verdade. No nível *leitura* a conexão abre o arquivo com `mode=ro` e um *authorizer* do SQLite nega qualquer escrita ou DDL. No nível *admin* a sessão recebe uma **cópia em memória exclusiva**, então um visitante pode até apagar tabelas sem afetar ninguém. Toda consulta tem limite de tempo (*progress handler*) e de linhas.
- **Shell**: host simulado com sistema de arquivos e processos fictícios, que responde a um conjunto fechado de comandos. Nada é executado no servidor.

Antes de chegar ao alvo, cada comando passa pelo filtro de `pam.yaml`; o que casa é barrado, gravado e vira evento crítico.

## Consequências

- O visitante vê o PAM inteiro funcionando (elevação, MFA, terminal, filtro, gravação, encerramento pela segurança) sem risco para o host.
- O filtro é demonstrativo: listas de bloqueio por expressão regular são contornáveis, então ele é uma camada a mais, não a principal. A defesa real do PAM está no menor privilégio da elevação (leitura x admin), no tempo limitado, na gravação e no acompanhamento.
- Para produção, o mesmo contrato (`Handle.execute`) pode ser implementado por um proxy SSH ou PostgreSQL de verdade.
