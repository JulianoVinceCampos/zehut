// RBAC: o que cada papel pode fazer no console.
// Cada politica precisa de @id unico; @descricao aparece na tela quando a
// politica decide um pedido.

@id("rbac-colaborador-base")
@descricao("Todo colaborador vê o painel e o catálogo e pode pedir acesso.")
permit (
  principal in Papel::"colaborador",
  action in [Action::"ver_painel", Action::"ver_catalogo", Action::"solicitar_acesso"],
  resource
);

@id("rbac-admin-iam")
@descricao("Administração de IAM opera o console inteiro.")
permit (
  principal in Papel::"admin-iam",
  action in [
    Action::"ver_identidades", Action::"gerenciar_campanhas", Action::"executar_jml",
    Action::"reconciliar_contas", Action::"gerenciar_politicas", Action::"ver_auditoria",
    Action::"monitorar_sessoes", Action::"encerrar_sessao", Action::"restaurar_demo"
  ],
  resource
);

@id("rbac-auditor")
@descricao("Auditoria lê identidades, a trilha e as sessões gravadas, sem alterar nada.")
permit (
  principal in Papel::"auditor",
  action in [Action::"ver_identidades", Action::"ver_auditoria", Action::"monitorar_sessoes"],
  resource
);

@id("rbac-gestor-equipe")
@descricao("Gestores consultam as identidades da própria equipe.")
permit (
  principal in Papel::"gestor",
  action == Action::"ver_identidades",
  resource
);
