# Conceitos

Identidade e acesso costuma ser explicado em siglas soltas. No zehut cada sigla é uma tela, um serviço e um conjunto de políticas, e todas conversam. Este guia diz o que cada uma resolve e onde vê-la funcionando.

## IAM: quem é você e esta sessão é confiável

*Identity and Access Management.* Guarda as identidades e autentica.

- **Diretório** (`docker/seed/identidades.yaml`, tela *Pessoas*): 55 pessoas em 11 departamentos, com gestor, vínculo (empregado ou prestador), nível de acesso e situação (ativo, afastado, desligado).
- **Autenticação**: senha com scrypt (N=2¹⁴, r=8, p=1) e segundo fator TOTP (RFC 6238). O mesmo código de 30 s não vale duas vezes (proteção contra replay por passo de tempo).
- **Sessão**: token opaco em cookie HttpOnly; o banco guarda só o SHA-256 do token. A sessão sabe o dispositivo, a rede (corporativa se o IP está em `redes_corporativas`) e quando o MFA foi validado.
- **Risco**: cada sessão tem uma pontuação de 0 a 100 somada de fatores visíveis (rede externa, fora do horário, prestador, sem MFA, falhas de login recentes, conflito de SoD). O número entra no contexto de toda decisão; acima de 80 a guarda `guarda-risco-alto` nega quase tudo.

## RBAC: o que o seu papel permite

*Role-Based Access Control.* Direitos agrupados em papéis (`docker/seed/papeis.yaml`).

- 19 papéis. Cada um lista direitos em aplicações (`crm:consultar-cliente`, `pagamentos:estornar-transacao`…).
- **Acesso de nascimento** (*birthright*): o papel vem sozinho por regra. `colaborador` para todo ativo, `atendimento` para quem é do departamento, `gestor` para quem tem subordinados. Uma movimentação recalcula tudo.
- No Cedar, o papel vira hierarquia de entidades: quem tem o papel está `in Papel::"sre"`, e as políticas de `rbac.cedar` falam em papéis, não em pessoas.

## ABAC: o contexto também decide

*Attribute-Based Access Control.* Atributos da pessoa, do recurso e do momento.

- O RBAC diz *pode*; o ABAC diz *pode agora, daqui, assim*. Ter o direito de abrir a Plataforma de Pagamentos não basta se a sessão está sem MFA, se o nível de acesso da pessoa é menor que a sensibilidade da aplicação, ou se é um prestador às 23h.
- Atributos usados: MFA e idade do MFA, hora, dia da semana, rede, dispositivo, risco, vínculo, nível de acesso, departamento, sensibilidade e ambiente do recurso.
- A **matriz RBAC × ABAC** mostra a diferença: célula com ✓ (tem o direito e passa), ⚠ (tem o direito, mas o contexto nega) e escudo (passa sem direito explícito, por atributo).

## Cedar: a decisão explicável

Todas as decisões de acesso passam por um único ponto, o motor [Cedar](https://www.cedarpolicy.com/) (o mesmo do Amazon Verified Permissions), embutido no processo.

- 20 políticas em 4 módulos: `rbac`, `abac`, `pam` e `guardas`. As guardas são `forbid` e vencem qualquer `permit`.
- Negar é o padrão: sem política que permita, a resposta é não.
- Toda decisão volta com as políticas que decidiram (`@id` e `@descricao`). A tela de erro mostra isso e oferece abrir a mesma pergunta no **simulador**.
- As políticas são editáveis no console (*Políticas Cedar*), validadas contra o esquema antes de entrar no ar, versionadas e com histórico. A próxima decisão já usa o texto novo.

## IGA: quem deveria ter acesso, e por quanto tempo

*Identity Governance and Administration.* O ciclo do pedido à revisão.

- **Catálogo e pedidos**: a pessoa pede um papel ou um direito com justificativa e prazo opcional. A prévia mostra a cadeia de aprovação antes de enviar.
- **Cadeia de aprovação**: gestor → dono da aplicação (quando a aplicação é sensível ou o direito é privilegiado) → segurança (quando há conflito de SoD). Ninguém aprova o próprio pedido; só o aprovador designado da etapa decide (política `abac-aprovador-designado`).
- **SoD** (*segregation of duties*, `sod.yaml`): pares de direitos que uma pessoa não deve acumular, como criar fornecedor e aprovar pagamento. Preventiva no pedido (sobe o risco e acrescenta a etapa de segurança) e detectiva na tela *Segregação*.
- **Campanhas de revisão**: certificação periódica. Cada atribuição vai para um revisor (o gestor da pessoa ou, na falta dele, o dono da aplicação), que mantém ou revoga. Revogar remove o acesso na hora.
- **Reconciliação de contas**: compara as contas nas aplicações com o que o diretório diz e aponta **órfãs** (sem identidade dona ou com o dono desligado), **dormentes** (sem uso além do prazo de dormência) e **excedentes** (conta sem direito que a justifique).

## JML: admissão, movimentação e desligamento

*Joiner, Mover, Leaver.* O acesso acompanha a vida da pessoa na empresa.

- **Admissão**: cria a identidade, concede o acesso de nascimento, provisiona as contas e gera credencial e semente TOTP iniciais.
- **Movimentação**: troca de departamento recalcula o nascimento; o que vinha da área antiga sai sozinho.
- **Desligamento**: encerra sessões e sessões privilegiadas, revoga elevações e atribuições, desativa contas, cancela pedidos, realoca a equipe para o gestor acima e **rotaciona os segredos do cofre que a pessoa retirou**.
- Prestadores com contrato vencido são desligados pela manutenção periódica.

## PAM: acesso privilegiado sem acesso permanente

*Privileged Access Management.* Ninguém tem produção por padrão.

- **Elevação just-in-time**: pede-se nível (leitura ou admin), duração e chamado. O dono do alvo aprova; em homologação, leitura de até 60 min é autoaprovada pela política. A elevação expira sozinha.
- **MFA no momento do uso**: conectar a produção exige MFA validado na sessão (guarda `guarda-producao-exige-mfa`).
- **Sessão intermediada e gravada**: o terminal passa pelo zehut. Cada entrada e saída é gravada; ao fechar, a gravação recebe um SHA-256 que entra na trilha. A segurança acompanha ao vivo e pode encerrar.
- **Filtro de comandos** (`pam.yaml`): `DROP`, `TRUNCATE`, `rm -rf /`, leitura de `/etc/shadow`… são barrados antes de chegar ao alvo, gravados e avisados.
- **Break-glass**: plantonista abre acesso de emergência sem aprovação prévia; a elevação nasce marcada e exige revisão posterior.
- **Cofre**: senhas de contas de serviço cifradas com AES-256-GCM. Retirar exige elevação ativa de nível admin no alvo (em produção, também MFA) e não é permitido pelo celular; devolver ou deixar expirar rotaciona a senha.

## Auditoria: a prova de que aconteceu

- Cada evento (login, decisão negada, pedido, aprovação, elevação, comando bloqueado, política alterada…) leva o hash do anterior e é selado com HMAC-SHA256.
- Alterar, apagar ou reordenar uma linha no banco quebra a cadeia, e a verificação aponta o primeiro evento inválido.
- Exportável em JSONL para um SIEM.

## Tempo real

Tudo que muda publica um evento. O console recebe por SSE só o que a pessoa pode ver: eventos públicos para todos, os do próprio pedido para quem pediu e aprovou, e o restante para quem pode monitorar (IAM e auditoria). As telas abertas se atualizam sozinhas; se a pessoa está digitando, aparece um aviso em vez de redesenhar por cima.
