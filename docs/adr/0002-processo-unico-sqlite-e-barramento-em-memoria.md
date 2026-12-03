# ADR 0002: Processo único, SQLite e barramento em memória

- Situação: aceita
- Data: 2026-12-03

## Contexto

O objetivo é que qualquer pessoa clone o repositório e tenha tudo funcionando com `docker compose up`, e que a demonstração pública rode no plano gratuito do Render (512 MB, sem disco persistente, dorme sem visita). Um perfil "completo" com Keycloak, OpenBao, PostgreSQL e um broker de mensagens mostraria integração com peças conhecidas, mas exigiria vários gigabytes de RAM, tempo de subida longo e não caberia no plano gratuito.

## Decisão

Perfil de demonstração em **um processo**: FastAPI + uvicorn com um worker, **SQLite** no diretório de dados e um **barramento de eventos em memória** alimentando o SSE. Autenticação, cofre e alvos privilegiados são implementados no próprio zehut com primitivas padrão (scrypt, TOTP, AES-GCM, HMAC).

## Consequências

- Sobe em segundos, cabe em 512 MB e não depende de nenhum outro serviço.
- Sem alta disponibilidade e sem escala horizontal: dois workers não compartilhariam o feed ao vivo.
- Os pontos de troca são explícitos (`ZEHUT_DATABASE_URL`, interface do barramento, chaves por variável) e estão listados em [arquitetura](../arquitetura.md#do-perfil-de-demonstração-para-produção).
- O SQLite usa WAL; escritas concorrentes são serializadas pelo próprio banco, suficiente para o volume de uma demonstração.
