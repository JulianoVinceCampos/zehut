/* zehut: politicas Cedar (editor com recarga a quente), simulador, matriz RBAC x ABAC e trilha de auditoria. */
(() => {
  "use strict";
  const { h, icon } = Z;

  // ---- politicas -----------------------------------------------------------------------
  Z.view("politicas", {
    title: "Políticas",
    async render(ctx) {
      const data = await Z.get("/api/policies");
      ctx.live((ev) => ev.categoria === "politica" || ev.tipo === "demo.restaurada", 400);
      const editable = data.pode_editar;
      let currentId = ctx.q.modulo && data.modulos.some((m) => m.id === ctx.q.modulo) ? ctx.q.modulo : data.modulos[0].id;
      const panel = h("div");
      const tabs = h("div.tabs", { role: "tablist" });
      const paintTabs = () =>
        tabs.replaceChildren(
          ...data.modulos.map((m) => h("button", { type: "button", role: "tab", class: m.id === currentId ? "on" : null, "aria-selected": String(m.id === currentId), onclick: () => select(m.id) }, m.nome)),
          h("button", { type: "button", role: "tab", class: currentId === "_esquema" ? "on" : null, "aria-selected": String(currentId === "_esquema"), onclick: () => select("_esquema") }, "Esquema"),
        );
      const select = (id) => {
        currentId = id;
        paintTabs();
        panel.replaceChildren(id === "_esquema" ? schemaPanel(data.esquema) : modulePanel(data.modulos.find((m) => m.id === id), editable, ctx));
      };
      select(currentId);
      const restore = editable
        ? h(
            "button.btn",
            {
              type: "button",
              onclick: async (e) => {
                const btn = e.currentTarget;
                const ok = await Z.ask({ title: "Restaurar as políticas do repositório?", message: "Os quatro módulos voltam ao texto de docker/policies. As versões editadas ficam no histórico.", confirm: "Restaurar", danger: true });
                if (ok === null) return;
                await Z.act(btn, async () => {
                  const r = await Z.post("/api/policies/restore");
                  Z.toast(`${r.modulos_restaurados} módulo(s) restaurado(s) e recarregado(s).`, { kind: "good" });
                  ctx.refresh();
                });
              },
            },
            icon("refresh", "sm"),
            "Restaurar padrão",
          )
        : null;
      return Z.page(
        "Políticas Cedar",
        "O motor de autorização é o Cedar (o mesmo do Amazon Verified Permissions). Toda política é validada contra o esquema antes de entrar no ar, e a troca é a quente: a próxima decisão já usa o texto novo.",
        [h("a.btn", { href: "#/simulador" }, icon("flask", "sm"), "Simulador"), restore],
        h("div.callout", null, icon("info"), h("div", null, h("p", null, "Regras do jogo: sem política que permita, a resposta é negar; um forbid vence qualquer permit; e cada política tem um @id que aparece na explicação de toda decisão."), editable ? null : h("p.faint", null, "Você pode ler e simular; editar é da administração de IAM."))),
        tabs,
        panel,
      );
    },
  });

  function schemaPanel(text) {
    return h("div.card.stack", null, h("p.muted", null, "Tipos de entidade, atributos e ações. É contra isto que cada política é validada."), h("pre.json", null, text));
  }

  function modulePanel(mod, editable, ctx) {
    const area = h("textarea", { spellcheck: "false", "aria-label": `Texto do módulo ${mod.nome}`, readonly: !editable, wrap: "off" });
    area.value = mod.texto;
    const gutter = h("div.gutter", { "aria-hidden": "true" });
    const lines = () => (gutter.textContent = Array.from({ length: area.value.split("\n").length }, (_, i) => i + 1).join("\n"));
    area.addEventListener("input", lines);
    area.addEventListener("scroll", () => (gutter.scrollTop = area.scrollTop));
    area.addEventListener("keydown", (e) => {
      if (e.key === "Tab" && editable) {
        e.preventDefault();
        const { selectionStart: a, selectionEnd: b } = area;
        area.setRangeText("  ", a, b, "end");
        lines();
      }
    });
    lines();
    const result = h("div");
    const showResult = (r) =>
      result.replaceChildren(r.valida ? h("div.callout.good", null, icon("check"), h("p", null, "Válida contra o esquema. Nenhum erro.")) : h("div.callout.danger", null, icon("alert"), h("div", null, h("b", null, "O Cedar recusou o texto"), r.erros.map((e) => h("p.small.mono", null, e)))));
    const validate = h("button.btn", { type: "button" }, icon("check", "sm"), "Validar");
    validate.addEventListener("click", () =>
      Z.act(validate, async () => {
        showResult(await Z.post(`/api/policies/${mod.id}/validate`, { texto: area.value }));
      }),
    );
    const note = h("input.input", { placeholder: "nota da versão (opcional)", maxlength: 300, "aria-label": "Nota da versão" });
    const save = h("button.btn.primary", { type: "button" }, "Salvar e recarregar");
    save.addEventListener("click", () =>
      Z.act(save, async () => {
        try {
          const r = await Z.put(`/api/policies/${mod.id}`, { texto: area.value, nota: note.value.trim() });
          Z.toast(`Versão ${r.versao} no ar. Veja o efeito no simulador ou nas telas.`, { kind: "good", title: "Política recarregada" });
          ctx.refresh();
        } catch (err) {
          if (err.data && err.data.erros) showResult({ valida: false, erros: err.data.erros });
          throw err;
        }
      }),
    );
    const history = h("button.btn.ghost", { type: "button" }, icon("clock", "sm"), "Histórico");
    history.addEventListener("click", () =>
      Z.act(history, async () => {
        const versions = await Z.get(`/api/policies/${mod.id}/history`);
        const m = Z.modal({
          title: `Histórico de ${mod.nome}`,
          wide: true,
          body: versions.map((v) =>
            h(
              "details.more",
              null,
              h("summary", null, h("b", null, `v${v.versao}`), ` · ${v.autor} · ${Z.fmt.dt(v.em)}${v.nota ? ` · ${v.nota}` : ""}`),
              h("pre.json", null, v.texto),
              editable
                ? h(
                    "button.btn.sm",
                    {
                      type: "button",
                      onclick: () => {
                        area.value = v.texto;
                        lines();
                        m.close();
                        Z.toast(`v${v.versao} carregada no editor. Valide e salve para colocar no ar.`, { kind: "info" });
                      },
                    },
                    "Carregar no editor",
                  )
                : null,
            ),
          ),
        });
      }),
    );
    return h(
      "div.split-2",
      null,
      h(
        "div.stack",
        null,
        h("div.row", null, h("span.faint", null, `v${mod.versao} · ${mod.origem === "padrao" ? "padrão do repositório" : "editada"} · ${mod.atualizado_por} · ${Z.fmt.dt(mod.atualizado_em)}`), h("span.spacer"), history),
        h("div.editor", null, gutter, area),
        result,
        editable ? h("div.row", null, validate, h("div.grow", null, note), save) : h("div.row", null, validate),
      ),
      h(
        "div.card.flush",
        null,
        h("div.card-head.pad", null, h("div.grow", null, h("h2", null, `${mod.politicas.length} políticas neste módulo`))),
        h(
          "div.list",
          null,
          mod.politicas.map((p) =>
            h(
              "div.item",
              null,
              h("div.body", null, h("span.title.mono", null, p.id), h("span.small.muted", null, p.description || "")),
              h("div.side", null, p.effect === "forbid" ? Z.badge("forbid", "danger", "ban") : Z.badge("permit", "info", "check")),
            ),
          ),
        ),
      ),
    );
  }

  // ---- simulador --------------------------------------------------------------------------------
  const PRESETS = [
    ["Ana e o sistema de pagamentos", { principal: "ana.ribeiro", acao: "acessar_aplicacao", tipo: "Aplicacao", recurso: "pagamentos", contexto: { mfa: true, rede: "corporativa", hora: 10 } }],
    ["Bruno retirando senha pelo celular", { principal: "bruno.costa", acao: "retirar_segredo", tipo: "AlvoPrivilegiado", recurso: "db-pagamentos-prod", contexto: { mfa: true, dispositivo: "celular", elevacao_ativa: true, nivel_elevacao: "admin" } }],
    ["Prestador às 23h", { principal: "gustavo.nunes", acao: "acessar_aplicacao", tipo: "Aplicacao", recurso: "github", contexto: { mfa: true, hora: 23 } }],
    ["Produção sem MFA", { principal: "bruno.costa", acao: "conectar", tipo: "AlvoPrivilegiado", recurso: "db-pagamentos-prod", contexto: { mfa: false, elevacao_ativa: true, nivel_elevacao: "leitura" } }],
    ["Risco alto (85)", { principal: "elisa.rocha", acao: "ver_auditoria", tipo: "Console", recurso: "zehut", contexto: { mfa: true, risco: 85 } }],
    ["Aprovar o próprio pedido", { principal: "carla.mendes", acao: "aprovar_solicitacao", tipo: "Console", recurso: "zehut", contexto: { mfa: true, designado: true, proprio_beneficiario: true } }],
  ];
  const parseRef = (ref) => {
    const m = /^(\w+)::"(.*)"$/.exec(ref || "");
    return m ? { type: m[1], id: m[2] } : null;
  };
  const DIAS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];

  Z.view("simulador", {
    title: "Simulador",
    async render() {
      const opts = await Z.get("/api/authz/options");
      const me = Z.state.me.identidade.id;
      const free = Z.can("ver_identidades");
      const people = free ? opts.pessoas : opts.pessoas.filter((p) => p.id === me);
      const principal = h("select.input", { disabled: !free }, people.map((p) => h("option", { value: p.id }, `${p.nome}${p.situacao !== "ativo" ? ` (${p.situacao})` : ""}`)));
      principal.value = me;
      const action = h(
        "select.input",
        null,
        Object.entries(opts.acoes).map(([type, acts]) => h("optgroup", { label: type }, acts.map((a) => h("option", { value: a, dataset: { type } }, a)))),
      );
      const resource = h("select.input");
      const fillResources = (keep) => {
        const type = action.selectedOptions[0].dataset.type;
        const src = type === "Aplicacao" ? opts.aplicacoes : type === "AlvoPrivilegiado" ? opts.alvos : [{ id: "zehut", nome: "Console do zehut" }];
        resource.replaceChildren(...src.map((r) => h("option", { value: r.id }, r.nome)));
        if (keep && src.some((r) => r.id === keep)) resource.value = keep;
      };
      action.value = "acessar_aplicacao";
      fillResources("pagamentos");
      const ctxFields = {};
      const field = (key, el, label) => {
        ctxFields[key] = el;
        return h("label.field", null, label, el);
      };
      const checkbox = (key, label) => {
        const el = h("input", { type: "checkbox" });
        ctxFields[key] = el;
        return h("label.check", null, el, label);
      };
      const options = (list) => list.map(([v, l]) => h("option", { value: v }, l));
      const riskOut = h("b", null, "0");
      const riskInput = h("input", { type: "range", min: 0, max: 100, step: 5, "aria-label": "Risco" });
      riskInput.addEventListener("input", () => (riskOut.textContent = riskInput.value));
      ctxFields.risco = riskInput;
      const ctxBox = h(
        "div.ctx-grid",
        null,
        checkbox("mfa", "MFA validado"),
        field("mfa_idade_min", h("input.input", { type: "number", min: 0, max: 10000 }), "Idade do MFA (min)"),
        field("hora", h("select.input", null, Array.from({ length: 24 }, (_, i) => h("option", { value: i }, `${String(i).padStart(2, "0")}h`))), "Hora"),
        field("dia_semana", h("select.input", null, options(DIAS.map((d, i) => [i, d]))), "Dia da semana"),
        field("dispositivo", h("select.input", null, options([["desktop", "computador"], ["celular", "celular"]])), "Dispositivo"),
        field("rede", h("select.input", null, options([["corporativa", "corporativa"], ["externa", "externa"]])), "Rede"),
        h("label.field", null, h("span.row.tight", null, "Risco ", riskOut), riskInput),
        checkbox("elevacao_ativa", "Elevação ativa"),
        field("nivel_elevacao", h("select.input", null, options([["", "nenhum"], ["leitura", "leitura"], ["admin", "admin"]])), "Nível da elevação"),
        field("duracao_min", h("input.input", { type: "number", min: 0, max: 480 }), "Duração pedida (min)"),
        checkbox("designado", "É o aprovador designado"),
        checkbox("proprio_beneficiario", "Aprovando para si"),
      );
      const setContext = (c) => {
        const all = { ...opts.contexto_padrao, ...c };
        for (const [k, el] of Object.entries(ctxFields)) {
          if (!(k in all)) continue;
          if (el.type === "checkbox") el.checked = Boolean(all[k]);
          else el.value = String(all[k]);
        }
        riskOut.textContent = String(all.risco || 0);
      };
      const readContext = () => {
        const c = {};
        for (const [k, el] of Object.entries(ctxFields)) {
          if (el.type === "checkbox") c[k] = el.checked;
          else if (["mfa_idade_min", "hora", "dia_semana", "risco", "duracao_min"].includes(k)) c[k] = Number(el.value || 0);
          else c[k] = el.value;
        }
        return c;
      };
      setContext({});
      const apply = (p) => {
        if (free && people.some((x) => x.id === p.principal)) principal.value = p.principal;
        action.value = p.acao;
        fillResources(p.recurso);
        setContext(p.contexto || {});
        run();
      };
      const verdict = h("div.stack");
      let timer = null;
      let seq = 0;
      const run = () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          const mine = ++seq;
          const body = { principal: principal.value, acao: action.value, recurso_tipo: action.selectedOptions[0].dataset.type, recurso_id: resource.value, contexto: readContext() };
          try {
            const r = await Z.post("/api/authz/evaluate", body);
            if (mine === seq) verdict.replaceChildren(...verdictView(r));
          } catch (err) {
            if (mine === seq) verdict.replaceChildren(h("div.callout.danger", null, icon("alert"), h("p", null, err.message)));
          }
        }, 220);
      };
      [principal, action, resource].forEach((el) => el.addEventListener("change", run));
      action.addEventListener("change", () => fillResources());
      ctxBox.addEventListener("input", run);
      ctxBox.addEventListener("change", run);
      const pre = Z.state.prefill;
      Z.state.prefill = null;
      if (pre) {
        const pr = parseRef(pre.principal);
        const ac = parseRef(pre.acao);
        const rs = parseRef(pre.recurso);
        apply({ principal: pr && pr.id, acao: ac ? ac.id : "ver_painel", recurso: rs && rs.id, contexto: pre.contexto || {} });
      } else run();
      return Z.page(
        "Simulador de decisões",
        "Monte uma requisição Cedar (quem, o quê, em qual recurso e em que contexto) e veja a decisão do motor que está no ar, com a política que decidiu. Mude um campo e a resposta muda na hora.",
        null,
        h("div.row.tight", null, h("span.faint", null, "Cenários:"), PRESETS.filter(([, p]) => free || p.principal === me).map(([label, p]) => h("button.btn.sm", { type: "button", onclick: () => apply(p) }, label))),
        h(
          "div.split-2",
          null,
          h(
            "div.card.stack",
            null,
            h("div.form-grid", null, h("label.field", null, "Quem (principal)", principal), h("label.field", null, "Ação", action), h("label.field.full", null, "Recurso", resource)),
            free ? null : h("p.faint", null, "Sem o papel de auditoria ou IAM você simula só para si."),
            h("h3", null, "Contexto"),
            ctxBox,
          ),
          h("div.card.stack", { "aria-live": "polite" }, verdict),
        ),
      );
    },
  });

  function verdictView(r) {
    return [
      h(`div.verdict.${r.permitido ? "allow" : "deny"}`, null, icon(r.permitido ? "check-circle" : "ban", "lg"), h("div", null, h("div.big", null, r.permitido ? "PERMITIDO" : "NEGADO"), h("p.muted", null, r.explicacao)), h("span.spacer"), h("span.faint.mono", null, `${r.microssegundos} µs`)),
      r.politicas.length
        ? h(
            "div.stack.tight",
            null,
            h("span.faint", null, r.permitido ? "Políticas que permitiram" : "Políticas que negaram"),
            r.politicas.map((p) => h("div.row.tight", null, p.effect === "forbid" ? Z.badge("forbid", "danger", "ban") : Z.badge("permit", "info", "check"), h("span.mono.small", null, p.id), h("span.faint", null, p.description || ""))),
          )
        : h("p.faint", null, "Nenhuma política se aplicou: negação padrão."),
      r.erros && r.erros.length ? h("div.callout.warn", null, icon("alert"), h("div", null, r.erros.map((e) => h("p.small", null, e)))) : null,
      h("details.more", null, h("summary", null, "Requisição enviada ao Cedar"), Z.json({ principal: r.principal, action: r.acao, resource: r.recurso, context: r.contexto })),
    ];
  }

  // ---- matriz ------------------------------------------------------------------------
  Z.view("matriz", {
    title: "Matriz de acesso",
    cap: "ver_identidades",
    async render(ctx) {
      const m = await Z.get("/api/authz/matrix");
      ctx.live((ev) => ev.categoria === "politica" || ev.tipo.startsWith("iga.acesso") || ev.categoria === "jml", 800);
      const counts = { allow: 0, abac: 0, blocked: 0 };
      const state = (c) => (c.permitido && c.tem_direito ? "allow" : c.permitido ? "abac" : c.tem_direito ? "blocked" : "none");
      const LABEL = { allow: "permitido pelo direito", abac: "permitido pelo ABAC sem direito explícito", blocked: "tem o direito, mas o ABAC ou uma guarda nega", none: "sem acesso" };
      const ICON = { allow: "check", abac: "shield", blocked: "alert" };
      const table = h(
        "table.matrix",
        null,
        h("thead", null, h("tr", null, h("th", { scope: "col" }, "Pessoa"), m.aplicacoes.map((a) => h("th", { scope: "col", title: `sensibilidade ${a.sensibilidade}` }, a.nome)))),
        h(
          "tbody",
          null,
          m.linhas.map((row) =>
            h(
              "tr",
              null,
              h("th", { scope: "row" }, h("a", { href: `#/pessoas/${encodeURIComponent(row.identidade)}` }, row.nome), row.situacao !== "ativo" ? h("span.faint", null, ` (${row.situacao})`) : null),
              row.celulas.map((c) => {
                const st = state(c);
                if (st !== "none") counts[st] += 1;
                const app = m.aplicacoes.find((a) => a.id === c.aplicacao);
                const label = `${row.nome} × ${app ? app.nome : c.aplicacao}: ${LABEL[st]}${c.politicas.length ? ` (${c.politicas.join(", ")})` : ""}`;
                return h(
                  "td",
                  null,
                  h(
                    `div.cell.${st}`,
                    {
                      title: label,
                      role: "button",
                      tabindex: 0,
                      "aria-label": label,
                      onclick: () => {
                        Z.state.prefill = { principal: `Usuario::"${row.identidade}"`, acao: 'Action::"acessar_aplicacao"', recurso: `Aplicacao::"${c.aplicacao}"`, contexto: m.contexto };
                        Z.go("#/simulador");
                      },
                    },
                    ICON[st] ? icon(ICON[st]) : "·",
                  ),
                );
              }),
            ),
          ),
        ),
      );
      return Z.page(
        "Matriz RBAC × ABAC",
        "Cada célula é uma decisão real do Cedar para acessar a aplicação, num contexto fixo (10h de quarta, rede corporativa, com MFA). A diferença entre ter o direito e poder usar é o que o ABAC acrescenta ao RBAC. Clique numa célula para abrir no simulador.",
        null,
        h(
          "div.legend",
          null,
          h("span.key", null, h("span.cell.allow", null, icon("check")), `${LABEL.allow} (${counts.allow})`),
          h("span.key", null, h("span.cell.abac", null, icon("shield")), `${LABEL.abac} (${counts.abac})`),
          h("span.key", null, h("span.cell.blocked", null, icon("alert")), `${LABEL.blocked} (${counts.blocked})`),
          h("span.key", null, h("span.cell.none", null, "·"), LABEL.none),
        ),
        h("div.card.flush", null, h("div.scroll-x", null, table)),
      );
    },
  });

  // ---- auditoria ------------------------------------------------------------------------
  const AUDIT_CATS = [
    ["", "todas as categorias"],
    ["autenticacao", "autenticação"],
    ["autorizacao", "autorização"],
    ["iga", "IGA"],
    ["pam", "PAM"],
    ["jml", "ciclo de vida"],
    ["politica", "políticas"],
    ["auditoria", "auditoria"],
    ["sistema", "sistema"],
  ];
  Z.view("auditoria", {
    title: "Auditoria",
    async render(ctx) {
      const cat = ctx.q.categoria || "";
      const q = ctx.q.q || "";
      const first = await Z.get(`/api/audit?${Z.qs({ categoria: cat, q, limite: 60 })}`);
      ctx.live((ev) => ev.dados && ev.dados.seq, 900);
      const events = first.eventos.slice();
      const listBox = h("div.card.flush", null, h("div.list"));
      const list = listBox.firstChild;
      const append = (items) => list.append(...items.map(auditRow));
      if (events.length) append(events);
      else list.append(Z.empty("Nenhum evento com esse filtro.", "scroll"));
      const more = h("button.btn", { type: "button", hidden: events.length < 60 }, "Carregar mais");
      more.addEventListener("click", () =>
        Z.act(more, async () => {
          const last = events[events.length - 1];
          const r = await Z.get(`/api/audit?${Z.qs({ categoria: cat, q, limite: 60, antes: last.seq })}`);
          events.push(...r.eventos);
          append(r.eventos);
          more.hidden = r.eventos.length < 60;
        }),
      );
      const category = h("select.input", { "aria-label": "Categoria" }, AUDIT_CATS.map(([v, l]) => h("option", { value: v, selected: v === cat }, l)));
      const search = h("input.input", { type: "search", placeholder: "Buscar na mensagem, autor ou alvo…", value: q, "aria-label": "Buscar na trilha" });
      const apply = () => Z.go(`#/auditoria?${Z.qs({ categoria: category.value, q: search.value.trim() })}`);
      category.addEventListener("change", apply);
      search.addEventListener("keydown", (e) => {
        if (e.key === "Enter") apply();
      });
      const result = h("div");
      const actions = [];
      if (Z.can("ver_auditoria")) {
        const verify = h("button.btn.primary", { type: "button" }, icon("shield", "sm"), "Verificar integridade");
        verify.addEventListener("click", () =>
          Z.act(verify, async () => {
            const r = await Z.get("/api/audit/verify");
            result.replaceChildren(
              r.integra
                ? h("div.callout.good", null, icon("check"), h("div", null, h("b", null, `Trilha íntegra: ${r.eventos} eventos encadeados.`), h("p.small.mono", null, `último hash ${r.ultimo_hash}`)))
                : h("div.callout.danger", null, icon("alert"), h("div", null, h("b", null, `Trilha adulterada no evento #${r.quebra_em}`), h("p.small", null, r.motivo || "o hash não confere com o conteúdo"))),
            );
          }),
        );
        actions.push(verify, h("a.btn", { href: "/api/audit/export", download: "zehut-auditoria.jsonl" }, icon("download", "sm"), "Exportar JSONL"));
      }
      return Z.page(
        "Trilha de auditoria",
        first.escopo === "completa"
          ? "Cada evento guarda o hash do anterior e é selado com HMAC-SHA256. Alterar, apagar ou reordenar uma linha quebra a corrente, e a verificação aponta onde."
          : "Você vê os seus próprios eventos. A trilha completa é da auditoria e da segurança.",
        actions,
        result,
        h("div.row", null, h("div.search", null, icon("search"), search), category),
        listBox,
        h("div.row", null, more),
      );
    },
  });

  function auditRow(e) {
    const details = h("div", { hidden: true });
    const row = h(
      "div.item.link",
      { tabindex: 0, role: "button", "aria-expanded": "false" },
      h("span", { class: `sev ${e.severidade}`, title: Z.sevLabel[e.severidade] || e.severidade }),
      h(
        "div.body",
        null,
        h("span.title", null, e.mensagem),
        h("span.meta", null, h("span.mono", null, `#${e.seq}`), h("span", null, Z.fmt.dt(e.em)), h("span.tag", null, e.acao), h("span", null, e.ator), e.alvo ? h("span", null, `→ ${e.alvo}`) : null),
        details,
      ),
      h("div.side", null, Z.badge(e.resultado, e.resultado === "negado" || e.resultado === "falha" ? "danger" : e.resultado === "sucesso" ? "good" : "")),
    );
    const toggle = () => {
      if (!details.childElementCount) {
        details.append(Z.json(e.detalhes || {}), h("p.faint.small.mono", null, `anterior ${e.anterior}`), h("p.faint.small.mono", null, `hash     ${e.hash}`));
      }
      details.hidden = !details.hidden;
      row.setAttribute("aria-expanded", String(!details.hidden));
    };
    row.addEventListener("click", (ev) => {
      if (ev.target.closest("pre")) return;
      toggle();
    });
    row.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        toggle();
      }
    });
    return row;
  }
})();
