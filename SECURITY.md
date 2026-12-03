# Segurança

## Relatar uma vulnerabilidade

Use o **[relato privado de vulnerabilidade do GitHub](https://github.com/JulianoVinceCampos/zehut/security/advisories/new)**. Não abra issue pública para falhas que ainda não foram corrigidas.

Inclua o que for possível: versão ou commit, passos para reproduzir, impacto esperado e, se tiver, uma prova de conceito. A resposta inicial sai em até 7 dias.

## Escopo

Dentro:

- o código deste repositório (API, console, políticas padrão, imagem e workflows);
- desvios dos controles que o zehut afirma ter: uma decisão do Cedar contornada, escrita no alvo pelo nível leitura, quebra da trilha sem detecção, sessão de outra persona, execução de comando no host.

Fora:

- as sementes TOTP e a senha das personas, públicas de propósito (veja o [modelo de ameaças](docs/modelo-de-ameacas.md#riscos-aceitos));
- contornar o **filtro** de comandos do PAM por expressão regular, documentado como camada extra ([ADR 0004](docs/adr/0004-alvos-privilegiados-simulados.md));
- negação de serviço por volume contra a instância gratuita do Render;
- engenharia social e ataques à infraestrutura do GitHub ou do Render.

Não teste contra a demonstração pública de um jeito que atrapalhe outros visitantes: rode `docker compose up` e teste na sua máquina.

## Versões suportadas

Só a última versão da `main` e a última tag recebem correção.
