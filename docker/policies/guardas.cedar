// Guardas: proibicoes (forbid). No Cedar um forbid vence qualquer permit, entao
// estas regras valem por cima de papel, dono ou elevacao.

@id("guarda-identidade-inativa")
@descricao("Identidade afastada ou desligada não faz nada.")
forbid (principal, action, resource)
unless { principal.situacao == "ativo" };

@id("guarda-sem-autoaprovacao")
@descricao("Ninguém aprova nem revisa o próprio acesso.")
forbid (
  principal,
  action in [Action::"aprovar_solicitacao", Action::"aprovar_elevacao", Action::"revisar_acesso"],
  resource
)
when { context.proprio_beneficiario };

@id("guarda-producao-exige-mfa")
@descricao("Produção exige MFA validado na sessão.")
forbid (
  principal,
  action in [Action::"conectar", Action::"retirar_segredo", Action::"break_glass"],
  resource
)
when { resource.ambiente == "producao" && !context.mfa };

@id("guarda-prestador-fora-do-horario")
@descricao("Prestador não acessa produção fora do horário comercial (8h às 19h).")
forbid (
  principal,
  action in [Action::"conectar", Action::"retirar_segredo", Action::"solicitar_elevacao"],
  resource
)
when {
  principal.vinculo == "prestador" &&
  resource.ambiente == "producao" &&
  (context.hora < 8 || context.hora >= 19)
};

@id("guarda-segredo-fora-do-celular")
@descricao("Senha privilegiada não é revelada em celular.")
forbid (
  principal,
  action == Action::"retirar_segredo",
  resource
)
when { context.dispositivo == "celular" };

@id("guarda-nivel-de-acesso")
@descricao("Dado mais sensível que o nível de acesso da pessoa fica fechado, mesmo com direito concedido.")
forbid (
  principal,
  action == Action::"acessar_aplicacao",
  resource
)
when { principal.nivel_acesso < resource.sensibilidade };

@id("guarda-risco-alto")
@descricao("Sessão com risco 80 ou mais só vê o painel.")
forbid (principal, action, resource)
when { context.risco >= 80 }
unless { action == Action::"ver_painel" };
