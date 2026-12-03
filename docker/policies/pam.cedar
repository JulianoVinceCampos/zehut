// PAM: elevacao sob demanda (JIT), sessoes privilegiadas, cofre e break-glass.

@id("pam-solicitar-elevacao")
@descricao("Pede elevação quem é do departamento do alvo ou do time de SRE.")
permit (
  principal,
  action == Action::"solicitar_elevacao",
  resource
)
when { principal.departamento == resource.departamento || principal in Papel::"sre" };

@id("pam-aprovar-elevacao")
@descricao("Aprova a elevação o dono do alvo designado no pedido.")
permit (
  principal,
  action == Action::"aprovar_elevacao",
  resource
)
when { context.designado };

@id("pam-autoaprovar-homologacao")
@descricao("Homologação por até 60 minutos dispensa aprovação humana.")
permit (
  principal,
  action == Action::"autoaprovar_elevacao",
  resource
)
when { resource.ambiente == "homologacao" && context.duracao_min <= 60 };

@id("pam-conectar")
@descricao("Sessão privilegiada só com elevação ativa para o alvo.")
permit (
  principal,
  action == Action::"conectar",
  resource
)
when { context.elevacao_ativa };

@id("pam-retirar-segredo")
@descricao("Retirar a senha do cofre exige elevação de nível admin.")
permit (
  principal,
  action == Action::"retirar_segredo",
  resource
)
when { context.elevacao_ativa && context.nivel_elevacao == "admin" };

@id("pam-break-glass")
@descricao("Plantonista abre acesso de emergência, com alerta crítico e revisão depois.")
permit (
  principal in Papel::"plantonista",
  action == Action::"break_glass",
  resource
);
