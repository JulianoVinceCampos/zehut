/* zehut: governanca (IGA): catalogo, pedidos, aprovacoes, revisoes, campanhas, SoD e contas. */
(() => {
  "use strict";
  const { h, icon } = Z;
  const isIga = (ev) => ev.categoria === "iga" || ev.categoria === "jml" || ev.tipo === "demo.restaurada";

  const STEP_LABEL = { gestor: "gestor", dono: "dono da aplicação", seguranca: "segurança (SoD)" };
  function steps(list, currentStep) {
    return h(
      "div.steps",
      null,
      list.map((s, i) => {
        const state = s.situacao === "aprovado" ? "done" : s.situacao === "negado" ? "denied" : s.etapa === currentStep || s.situacao === "aguardando" ? "current" : "";
        const ico = state === "done" ? "check" : state === "denied" ? "ban" : "clock";
        return [
          i ? h("span.step-sep", { "aria-hidden": "true" }, "›") : null,
          h(`span.step${state ? "." + state : ""}`, { title: s.comentario || "" }, icon(ico), `${STEP_LABEL[s.tipo] || s.tipo}: ${s.aprovador_nome || s.aprovador}`),
        ];
      }),
    );
  }
  Z.steps = steps;

  const sodBox = (sod) =>
    sod && sod.length
      ? h(
          "div.callout.warn",
          null,
          icon("split"),
          h("div", null, h("b", null, "Conflito de segregação de funções"), sod.map((s) => h("p.small", null, `${s.nome || s.regra}: ${s.risco || ""}`)), h("p.faint", null, "Por isso a segurança entra como etapa extra de aprovação.")),
        )
      : null;

  // ---- catalogo ---------------------------------------------------------------
  Z.view("catalogo", {
    title: "Catálogo",
    cap: "ver_catalogo",
    async render(ctx) {
      const items = await Z.get("/api/catalog");
      ctx.live((ev) => ev.tipo === "iga.acesso.concedido" && (ev.para || []).includes(Z.state.me.identidade.id), 600);
      let text = "";
      let kind = "";
      const box = h("div.grid.cards");
      const paint = () => {
        const t = text.toLowerCase();
        const list = items.filter((i) => {
          if (t && !`${i.nome} ${i.id} ${i.descricao} ${i.aplicacoes.join(" ")}`.toLowerCase().includes(t)) return false;
          if (kind === "papel" || kind === "direito") return i.tipo === kind;
          if (kind === "priv") return i.privilegiado;
          return true;
        });
        box.replaceChildren(...(list.length ? list.map(catalogCard) : [Z.empty("Nada com esse filtro.", "grid")]));
      };
      const search = h("input.input", { type: "search", placeholder: "Buscar papel, direito ou aplicação…", "aria-label": "Buscar no catálogo" });
      search.addEventListener("input", () => {
        text = search.value.trim();
        paint();
      });
      paint();
      return Z.page(
        "Catálogo de acesso",
        "Peça um papel (conjunto de direitos) ou um direito avulso. A cadeia de aprovação é montada na hora: gestor, dono da aplicação e, se houver conflito de SoD, a segurança.",
        h("a.btn", { href: "#/pedidos" }, icon("inbox", "sm"), "Meus pedidos"),
        h(
          "div.row",
          null,
          h("div.search", null, icon("search"), search),
          Z.segmented(
            [
              ["", "Tudo"],
              ["papel", "Papéis"],
              ["direito", "Direitos"],
              ["priv", "Privilegiados"],
            ],
            "",
            (k) => {
              kind = k;
              paint();
            },
          ),
        ),
        box,
      );
    },
  });

  function catalogCard(i) {
    const ask = h("button.btn.sm.primary", { type: "button", disabled: i.ja_possui || !Z.can("solicitar_acesso") }, i.ja_possui ? "Você já tem" : "Solicitar");
    ask.addEventListener("click", () => requestDialog(i, ask));
    return h(
      "div.card.stack",
      null,
      h("div.row", null, h("h3.grow", null, i.nome), Z.badge(i.tipo, i.tipo === "papel" ? "info" : "")),
      h("p.muted.small", null, i.descricao || ""),
      h("div.row.tight", null, i.aplicacoes.map((a) => h("span.tag", null, a))),
      i.tipo === "papel" && i.direitos.length ? h("p.faint", null, `Direitos: ${i.direitos.map((d) => d.nome).join(", ")}`) : null,
      h("div.row", null, i.privilegiado ? Z.badge("privilegiado", "serious", "key") : null, Z.badge(`risco ${i.risco} de 5`, i.risco >= 4 ? "warn" : ""), h("span.spacer"), ask),
    );
  }

  async function requestDialog(item, btn) {
    const preview = await Z.act(btn, () => Z.get(`/api/requests/preview?${Z.qs({ tipo: item.tipo, id: item.id })}`));
    if (!preview) return;
    const just = h("textarea.input", { maxlength: 1000, placeholder: "Por que você precisa? (mínimo 10 caracteres)" });
    const dur = h("select.input", null, h("option", { value: "" }, "sem prazo"), [7, 30, 90].map((d) => h("option", { value: d, selected: item.privilegiado && d === 30 }, `${d} dias`)));
    const go = h("button.btn.primary", { type: "button" }, "Enviar pedido");
    const m = Z.modal({
      title: `Solicitar ${item.nome}`,
      body: [
        h("div.stack.tight", null, h("span.faint", null, "Quem vai aprovar, nesta ordem"), steps(preview.etapas.map((e, i) => ({ ...e, etapa: i + 1, situacao: "" })), 0)),
        sodBox(preview.sod),
        h("div.row", null, Z.risk(preview.risco), h("span.faint", null, "risco calculado pelo zehut a partir da sensibilidade, privilégio e SoD")),
        h("label.field", null, "Justificativa", just),
        h("label.field", null, "Duração do acesso", dur),
      ],
      actions: [h("button.btn.ghost", { type: "button", onclick: () => m.close() }, "Cancelar"), go],
    });
    setTimeout(() => just.focus(), 40);
    go.addEventListener("click", () =>
      Z.act(go, async () => {
        const r = await Z.post("/api/requests", { tipo: item.tipo, id: item.id, justificativa: just.value.trim(), duracao_dias: dur.value ? Number(dur.value) : null });
        m.close();
        Z.toast(`Pedido #${r.id} enviado para ${r.etapas[0].aprovador_nome}. Você vê cada etapa mudar ao vivo em Meus pedidos.`, { kind: "good", title: "Pedido criado" });
      }),
    );
  }

  // ---- meus pedidos -------------------------------------------------------------
  Z.view("pedidos", {
    title: "Meus pedidos",
    cap: "solicitar_acesso",
    async render(ctx) {
      const list = await Z.get("/api/requests");
      ctx.live(isIga, 400);
      return Z.page(
        "Meus pedidos",
        "Cada etapa muda aqui na hora em que o aprovador decide, sem recarregar a página.",
        h("a.btn.primary", { href: "#/catalogo" }, icon("plus", "sm"), "Novo pedido"),
        Z.list(list, (r) => requestItem(r, ctx), "Você ainda não pediu nada. Comece pelo catálogo.", "inbox"),
      );
    },
  });

  function requestItem(r, ctx, extra) {
    return h(
      "div.item",
      null,
      h(
        "div.body",
        null,
        h("span.title", null, r.alvo_nome, " ", h("span.tag", null, r.alvo)),
        h("span.meta", null, h("span", null, `#${r.id}`), h("span", null, r.tipo), h("span", null, `pedido ${Z.fmt.ago(r.criado_em)}`), r.duracao_dias ? h("span", null, `por ${r.duracao_dias} dias`) : h("span", null, "sem prazo"), r.beneficiario !== Z.state.me.identidade.id ? h("span", null, `para ${r.beneficiario_nome}`) : null),
        h("p.small.muted", null, `“${r.justificativa}”`),
        steps(r.etapas, r.etapa_atual),
        sodBox(r.sod),
        extra || null,
      ),
      h(
        "div.side",
        null,
        Z.risk(r.risco),
        Z.status(r.situacao),
        r.situacao === "pendente" && r.beneficiario === Z.state.me.identidade.id && ctx
          ? h(
              "button.btn.sm.ghost",
              {
                type: "button",
                onclick: (e) =>
                  Z.act(e.currentTarget, async () => {
                    await Z.post(`/api/requests/${r.id}/cancel`);
                    ctx.refresh();
                  }),
              },
              "Cancelar",
            )
          : null,
      ),
    );
  }

  // ---- aprovacoes -------------------------------------------------------------------
  Z.view("aprovacoes", {
    title: "Aprovações",
    async render(ctx) {
      const data = await Z.get("/api/approvals");
      ctx.live((ev) => isIga(ev) || (ev.categoria === "pam" && ev.tipo.startsWith("pam.elevacao")), 400);
      const decideAccess = (a) => {
        const comment = h("input.input", { placeholder: "comentário (opcional)", maxlength: 500, "aria-label": "Comentário" });
        const yes = h("button.btn.sm.good", { type: "button" }, icon("check", "sm"), "Aprovar");
        const no = h("button.btn.sm.danger", { type: "button" }, icon("ban", "sm"), "Negar");
        const send = (aprovar, btn) =>
          Z.act(btn, async () => {
            const r = await Z.post(`/api/approvals/${a.aprovacao}`, { aprovar, comentario: comment.value.trim() });
            Z.toast(r.situacao === "aprovado" ? "Acesso concedido e contas provisionadas." : r.situacao === "negado" ? "Pedido negado." : "Etapa aprovada; seguiu para a próxima.", { kind: aprovar ? "good" : "warn" });
            ctx.refresh();
          });
        yes.addEventListener("click", () => send(true, yes));
        no.addEventListener("click", () => send(false, no));
        return requestItem(a, null, h("div.row", null, h("span.faint", null, `Você aprova como ${STEP_LABEL[a.etapa] || a.etapa}.`), h("div.grow", null, comment), yes, no));
      };
      const decideElevation = (e) => {
        const note = h("input.input", { placeholder: "observação (opcional)", maxlength: 500, "aria-label": "Observação" });
        const yes = h("button.btn.sm.good", { type: "button" }, icon("check", "sm"), "Aprovar");
        const no = h("button.btn.sm.danger", { type: "button" }, icon("ban", "sm"), "Negar");
        const send = (aprovar, btn) =>
          Z.act(btn, async () => {
            await Z.post(`/api/pam/elevations/${e.id}/decision`, { aprovar, observacao: note.value.trim() });
            Z.toast(aprovar ? `Elevação ativa por ${e.minutos} min. ${e.nome} já pode conectar.` : "Elevação negada.", { kind: aprovar ? "good" : "warn" });
            ctx.refresh();
          });
        yes.addEventListener("click", () => send(true, yes));
        no.addEventListener("click", () => send(false, no));
        return h(
          "div.item",
          null,
          Z.avatar(e.nome),
          h(
            "div.body",
            null,
            h("span.title", null, `${e.nome} quer acesso ${e.nivel === "admin" ? "de administrador" : "de leitura"} a ${e.alvo_nome}`),
            h("span.meta", null, Z.env(e.ambiente), h("span", null, `${e.minutos} min`), e.chamado ? h("span.tag", null, e.chamado) : null, h("span", null, Z.fmt.ago(e.solicitado_em))),
            h("p.small.muted", null, `“${e.justificativa}”`),
            h("div.row", null, h("div.grow", null, note), yes, no),
          ),
        );
      };
      const total = data.acessos.length + data.elevacoes.length;
      return Z.page(
        "Aprovações",
        "Pedidos de acesso e de elevação privilegiada que esperam por você. O Cedar confere se você é mesmo o aprovador designado e se não está aprovando para si.",
        null,
        total ? null : h("div.callout", null, icon("info"), h("p", null, "Nada esperando por você agora. Quando alguém pedir, o item aparece aqui sozinho.")),
        h("h2", null, `Acessos (${data.acessos.length})`),
        Z.list(data.acessos, decideAccess, "Nenhum pedido de acesso pendente.", "check-circle"),
        h("h2", null, `Elevações privilegiadas (${data.elevacoes.length})`),
        Z.list(data.elevacoes, decideElevation, "Nenhuma elevação pendente.", "key"),
      );
    },
  });

  // ---- revisoes de acesso ----------------------------------------------------------------
  const SIGNAL_KIND = { privilegiado: "serious", "conta dormente": "warn", "conflito de SoD": "danger", "fora do departamento": "warn", "sem uso": "warn" };
  Z.view("revisoes", {
    title: "Revisões",
    async render(ctx) {
      const items = await Z.get("/api/reviews");
      ctx.live(isIga, 500);
      const byCampaign = new Map();
      for (const it of items) {
        if (!byCampaign.has(it.campanha)) byCampaign.set(it.campanha, []);
        byCampaign.get(it.campanha).push(it);
      }
      const reviewItem = (it) => {
        const comment = h("input.input", { placeholder: "comentário (opcional)", maxlength: 500, "aria-label": "Comentário" });
        const keep = h("button.btn.sm", { type: "button" }, icon("check", "sm"), "Manter");
        const revoke = h("button.btn.sm.danger", { type: "button", disabled: it.protegido, title: it.protegido ? "acesso protegido na demonstração pública" : null }, icon("x", "sm"), "Revogar");
        const send = (decisao, btn) =>
          Z.act(btn, async () => {
            await Z.post(`/api/reviews/${it.id}`, { decisao, comentario: comment.value.trim() });
            Z.toast(decisao === "revogar" ? `Acesso de ${it.nome} revogado na hora.` : "Acesso mantido.", { kind: decisao === "revogar" ? "warn" : "good" });
            ctx.refresh();
          });
        keep.addEventListener("click", () => send("manter", keep));
        revoke.addEventListener("click", () => send("revogar", revoke));
        return h(
          "div.item",
          null,
          Z.avatar(it.nome),
          h(
            "div.body",
            null,
            h("span.title", null, `${it.nome}: ${it.acesso_nome}`, " ", h("span.tag", null, it.acesso)),
            h("span.meta", null, h("span", null, `concedido ${Z.fmt.date(it.concedido_em)}`), h("span", null, `origem ${it.origem}`), it.motivo_original ? h("span", null, `“${it.motivo_original}”`) : null),
            h("div.row.tight", null, it.sinais.map((s) => Z.badge(s, SIGNAL_KIND[s] || "", "alert"))),
            h("div.row", null, h("div.grow", null, comment), keep, revoke),
            it.protegido ? h("p.faint", null, "Protegido: a persona precisa deste acesso para o roteiro da demonstração.") : null,
          ),
          h("div.side", null, Z.risk(it.risco)),
        );
      };
      return Z.page(
        "Revisões de acesso",
        "Certificação periódica: você confirma ou revoga o acesso de quem está sob sua responsabilidade. Os sinais de risco (privilégio, conta dormente, SoD) vêm de dados reais da reconciliação.",
        Z.can("gerenciar_campanhas") ? h("a.btn", { href: "#/campanhas" }, icon("flag", "sm"), "Campanhas") : null,
        items.length
          ? [...byCampaign.entries()].map(([cid, list]) => h("div.stack", null, h("h2", null, `Campanha #${cid}`), Z.list(list, reviewItem)))
          : h("div.card", null, Z.empty(Z.can("gerenciar_campanhas") ? "Nenhuma revisão com você. Abra uma campanha e os itens vão para os gestores." : "Nenhuma revisão com você agora.", "clipboard")),
      );
    },
  });

  // ---- campanhas ---------------------------------------------------------------------------
  Z.view("campanhas", {
    title: "Campanhas",
    cap: "gerenciar_campanhas",
    async render(ctx) {
      const [list, opts, authz] = await Promise.all([Z.get("/api/campaigns"), Z.get("/api/jml/options").catch(() => ({ departamentos: [] })), Z.get("/api/authz/options")]);
      ctx.live(isIga, 700);
      const nome = h("input.input", { maxlength: 160, placeholder: "ex.: Revisão trimestral de privilegiados" });
      const escopo = h("select.input", null, h("option", { value: "privilegiados" }, "acessos privilegiados"), h("option", { value: "departamento" }, "um departamento"), h("option", { value: "aplicacao" }, "uma aplicação"), h("option", { value: "todos" }, "todos os acessos"));
      const valor = h("select.input");
      const valorField = h("label.field", { hidden: true }, "Qual", valor);
      escopo.addEventListener("change", () => {
        const src = escopo.value === "departamento" ? opts.departamentos : escopo.value === "aplicacao" ? authz.aplicacoes : [];
        valor.replaceChildren(...src.map((o) => h("option", { value: o.id }, o.nome)));
        valorField.hidden = !src.length;
      });
      const prazo = h("select.input", null, [7, 14, 30].map((d) => h("option", { value: d, selected: d === 14 }, `${d} dias`)));
      const go = h("button.btn.primary", { type: "submit" }, icon("flag", "sm"), "Abrir campanha");
      const form = h(
        "form.card.stack",
        {
          onsubmit: (e) => {
            e.preventDefault();
            Z.act(go, async () => {
              const r = await Z.post("/api/campaigns", { nome: nome.value.trim(), escopo: escopo.value, valor: valorField.hidden ? null : valor.value, prazo_dias: Number(prazo.value) });
              Z.toast(`Campanha #${r.id} aberta. Cada gestor já vê os itens em Revisões.`, { kind: "good" });
              ctx.refresh();
            });
          },
        },
        h("h2", null, "Nova campanha"),
        h("div.form-grid", null, h("label.field.full", null, "Nome", nome), h("label.field", null, "Escopo", escopo), valorField, h("label.field", null, "Prazo", prazo)),
        h("div.row", null, go),
      );
      const campaignItem = (c) => {
        const done = c.mantidos + c.revogados;
        const bar = h("div.progress", { role: "img", "aria-label": `${c.mantidos} mantidos, ${c.revogados} revogados, ${c.pendentes} pendentes` });
        if (c.itens) {
          const keep = h("span.p-keep");
          keep.style.width = `${(100 * c.mantidos) / c.itens}%`;
          const rev = h("span.p-revoke");
          rev.style.width = `${(100 * c.revogados) / c.itens}%`;
          bar.append(keep, rev);
        }
        const itemsBox = h("div", { hidden: true });
        const toggle = h("button.btn.sm.ghost", { type: "button" }, icon("eye", "sm"), "Itens");
        toggle.addEventListener("click", () =>
          Z.act(toggle, async () => {
            if (itemsBox.hidden && !itemsBox.childElementCount) {
              const items = await Z.get(`/api/campaigns/${c.id}/items`);
              itemsBox.append(
                h(
                  "div.list",
                  null,
                  items.map((it) =>
                    h(
                      "div.item",
                      null,
                      h("div.body", null, h("span", null, `${it.nome}: ${it.acesso_nome}`), h("span.meta", null, h("span", null, `revisor ${it.revisor_nome}`), it.sinais.map((s) => Z.badge(s, SIGNAL_KIND[s] || "")))),
                      h("div.side", null, Z.risk(it.risco), Z.status(it.decisao)),
                    ),
                  ),
                ),
              );
            }
            itemsBox.hidden = !itemsBox.hidden;
          }),
        );
        const close =
          c.situacao === "aberta"
            ? h(
                "button.btn.sm",
                {
                  type: "button",
                  onclick: (e) =>
                    Z.act(e.currentTarget, async () => {
                      await Z.post(`/api/campaigns/${c.id}/close`);
                      ctx.refresh();
                    }),
                },
                "Encerrar",
              )
            : null;
        return h(
          "div.item",
          null,
          h(
            "div.body",
            null,
            h("span.title", null, c.nome),
            h("span.meta", null, h("span", null, `#${c.id}`), h("span", null, c.escopo + (c.valor ? `: ${c.valor}` : "")), h("span", null, `por ${c.criada_por}`), h("span", null, `prazo ${Z.fmt.date(c.prazo)}`)),
            bar,
            h("span.faint", null, `${done} de ${c.itens} decididos · ${c.mantidos} mantidos · ${c.revogados} revogados`),
            itemsBox,
          ),
          h("div.side", null, Z.status(c.situacao), toggle, close),
        );
      };
      return Z.page(
        "Campanhas de revisão",
        "Abra uma certificação de acessos: o zehut gera um item por atribuição, calcula sinais de risco e manda cada item para o gestor da pessoa (ou para o dono, quando quem revisa seria o próprio beneficiário).",
        null,
        h("div.split-2", null, h("div.stack", null, h("h2", null, "Campanhas"), Z.list(list, campaignItem, "Nenhuma campanha ainda.", "flag")), form),
      );
    },
  });

  // ---- SoD -------------------------------------------------------------------------
  const SEV = { alta: "danger", media: "warn", baixa: "" };
  Z.view("sod", {
    title: "Segregação de funções",
    cap: "ver_identidades",
    async render(ctx) {
      const d = await Z.get("/api/sod");
      ctx.live(isIga, 700);
      const via = (side) => side.map((s) => h("span.row.tight", null, h("span", null, s.nome), s.via.map((v) => Z.badge(v.papel ? `via ${v.papel}` : "direto", "", v.protegido ? "lock" : null))));
      return Z.page(
        "Segregação de funções (SoD)",
        "Regras de combinações tóxicas. O controle é preventivo (pedido com conflito exige a segurança) e detectivo (esta lista mostra quem já está em conflito hoje).",
        null,
        h("h2", null, `Violações agora (${d.violacoes.length})`),
        Z.list(
          d.violacoes,
          (v) =>
            h(
              "div.item",
              null,
              Z.avatar(v.nome),
              h(
                "div.body",
                null,
                h("span.title", null, h("a", { href: `#/pessoas/${encodeURIComponent(v.identidade)}` }, v.nome), ` · ${v.regra_nome}`),
                h("p.small.muted", null, v.risco),
                h("div.grid.two", null, h("div.stack.tight", null, h("span.faint", null, "Lado A"), via(v.lado_a)), h("div.stack.tight", null, h("span.faint", null, "Lado B"), via(v.lado_b))),
              ),
              h("div.side", null, Z.badge(v.severidade, SEV[v.severidade] || "", "alert"), v.situacao !== "ativo" ? Z.status(v.situacao) : null),
            ),
          "Nenhuma violação: ninguém acumula funções incompatíveis.",
          "shield",
        ),
        h("h2", null, "Regras"),
        Z.list(d.regras, (r) =>
          h(
            "div.item",
            null,
            h("div.body", null, h("span.title", null, r.nome, " ", h("span.tag", null, r.id)), h("p.small.muted", null, r.risco), h("span.meta", null, h("span", null, `A: ${r.lado_a.join(", ")}`), h("span", null, `B: ${r.lado_b.join(", ")}`))),
            h("div.side", null, Z.badge(r.severidade, SEV[r.severidade] || "", "alert")),
          ),
        ),
      );
    },
  });

  // ---- contas (reconciliacao) --------------------------------------------------------------
  Z.view("contas", {
    title: "Contas",
    cap: "ver_identidades",
    async render(ctx) {
      const d = await Z.get("/api/accounts/reconciliation");
      ctx.live(isIga, 700);
      const canDisable = Z.can("reconciliar_contas");
      const row = (a) =>
        h(
          "div.item",
          null,
          h(
            "div.body",
            null,
            h("span.title", null, a.aplicacao_nome, " ", h("span.tag", null, a.usuario)),
            h("span.meta", null, h("span", null, a.motivo), a.nome ? h("a", { href: `#/pessoas/${encodeURIComponent(a.identidade)}` }, a.nome) : h("span", null, "sem dono"), h("span", null, `último uso ${Z.fmt.ago(a.ultimo_uso)}`), a.observacao ? h("span", null, a.observacao) : null),
          ),
          h(
            "div.side",
            null,
            a.dormente ? Z.badge(`${a.dias_sem_uso} dias sem uso`, "warn", "clock") : null,
            canDisable
              ? h(
                  "button.btn.sm.danger",
                  {
                    type: "button",
                    onclick: async (e) => {
                      const btn = e.currentTarget;
                      const motivo = await Z.ask({ title: `Desativar ${a.usuario} em ${a.aplicacao_nome}?`, confirm: "Desativar", danger: true, input: { label: "Motivo", value: a.motivo, max: 300 } });
                      if (motivo === null) return;
                      await Z.act(btn, async () => {
                        await Z.post(`/api/accounts/${a.id}/disable`, { motivo: motivo || a.motivo });
                        Z.toast("Conta desativada.", { kind: "good" });
                        ctx.refresh();
                      });
                    },
                  },
                  "Desativar",
                )
              : null,
          ),
        );
      return Z.page(
        "Reconciliação de contas",
        `Compara as contas que existem em cada aplicação com quem deveria tê-las: contas órfãs (sem dono ou de gente desligada), dormentes (sem uso há mais de ${d.dormencia_dias} dias) e excedentes (sem direito que justifique).`,
        null,
        h("div.grid.tiles", null, tile("Órfãs", d.orfas.length), tile("Dormentes", d.dormentes.length), tile("Excedentes", d.excedentes.length)),
        h("h2", null, "Órfãs"),
        Z.list(d.orfas, row, "Nenhuma conta órfã.", "shield"),
        h("h2", null, "Dormentes"),
        Z.list(d.dormentes, row, "Nenhuma conta dormente.", "shield"),
        h("h2", null, "Excedentes"),
        Z.list(d.excedentes, row, "Nenhuma conta excedente.", "shield"),
      );
    },
  });
  const tile = (label, n) => h("div.tile", { class: n ? "alert" : null }, h("span.label", null, label), h("span.value", null, String(n)));
})();
