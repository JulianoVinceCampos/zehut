// ABAC: decisoes que dependem de atributo da pessoa, do recurso ou do contexto.

@id("abac-aplicacao-por-direito")
@descricao("Quem tem algum direito na aplicação entra no grupo de acesso dela.")
permit (
  principal,
  action == Action::"acessar_aplicacao",
  resource
)
when { principal in resource.grupo_acesso };

@id("abac-aplicacao-do-departamento")
@descricao("Aplicação de sensibilidade até interna fica aberta ao próprio departamento.")
permit (
  principal,
  action == Action::"acessar_aplicacao",
  resource
)
when { principal.departamento == resource.departamento && resource.sensibilidade <= 2 };

@id("abac-aprovador-designado")
@descricao("Só aprova ou revisa quem o fluxo designou para aquela etapa.")
permit (
  principal,
  action in [Action::"aprovar_solicitacao", Action::"revisar_acesso"],
  resource
)
when { context.designado };
