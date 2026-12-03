/* zehut: acesso privilegiado (PAM): alvos, elevacao JIT, break-glass, terminal gravado, sessoes e cofre. */
(() => {
  "use strict";
  const { h, icon } = Z;
  const isPam = (ev) => (ev.categoria === "pam" && ev.tipo !== "pam.sessao.io") || ev.tipo === "demo.restaurada";
  const meId = () => Z.state.me.identidade.id;

  /** Contagem regressiva que se atualiza sozinha enquanto o elemento existir. */
  function countdown(seconds, onZero) {
    const end = Date.now() + seconds * 1000;
    const el = h("span.countdown", null, Z.fmt.dur(seconds));
    const id = setInterval(() => {
      if (!el.isConnected && el.dataset.on) return clearInterval(id);
      el.dataset.on = "1";
      const left = (end - Date.now()) / 1000;
      el.textContent = Z.fmt.dur(left);
      if (left <= 0) {
        clearInterval(id);
        if (onZero) onZero();
      }
    }, 1000);
    return el;
  }
  Z.countdown = countdown;

  async function connect(elevationId, btn) {
    const r = await Z.act(btn, () => Z.post(`/api/pam/elevations/${elevationId}/connect`));
    if (r) Z.go(`#/terminal/${r.sessao.id}`);
  }

  // ---- alvos e elevacoes ------------------------------------------------------------
  Z.view("pam", {
    title: "Acesso privilegiado",
    async render(ctx) {
      const [targets, elevations] = await Promise.all([Z.get("/api/pam/targets"), Z.get("/api/pam/elevations")]);
      ctx.live(isPam, 500);
      const privileged = Z.can("monitorar_sessoes");
      return Z.page(
        "Acesso privilegiado (PAM)",
        "Ninguém tem acesso permanente a produção. Peça uma elevação just-in-time: o dono do alvo aprova, o MFA é exigido em produção, a sessão passa pelo zehut e é gravada, e o acesso some sozinho quando o tempo acaba.",
        h("a.btn", { href: "#/sessoes" }, icon("terminal", "sm"), "Sessões"),
        h("div.grid.cards", null, targets.map((t) => targetCard(t, ctx))),
        h("h2", null, privileged ? "Elevações (todas)" : "Minhas elevações"),
        Z.list(elevations, (e) => elevationItem(e, ctx), "Nenhuma elevação ainda.", "key"),
      );
    },
  });

  function targetCard(t, ctx) {
    const mine = t.minha_elevacao;
    const body = [];
    if (mine && mine.situacao === "ativa") {
      const go = h("button.btn.primary", { type: "button" }, icon("terminal", "sm"), "Conectar");
      go.addEventListener("click", () => connect(mine.id, go));
      body.push(
        h("div.callout.good", null, icon("unlock"), h("div", null, h("b", null, `Elevação ${mine.nivel} ativa`), h("p.small", null, "expira em ", countdown(mine.segundos_restantes, () => ctx.refresh())))),
        h("div.row", null, go, endButton(mine, ctx)),
      );
    } else if (mine && mine.situacao === "pendente") {
      body.push(h("div.callout", null, icon("clock"), h("p", null, `Pedido aguardando ${mine.aprovador_nome}. Você recebe o aviso aqui quando decidirem.`)));
    } else if (t.pode_solicitar) {
      const ask = h("button.btn.primary", { type: "button" }, icon("key", "sm"), "Pedir elevação");
      ask.addEventListener("click", () => elevationDialog(t, ctx));
      body.push(h("div.row", null, ask, t.pode_break_glass ? breakGlassButton(t, ctx) : null));
    } else {
      body.push(h("p.faint", null, icon("lock", "sm"), " ", t.motivo), t.pode_break_glass ? breakGlassButton(t, ctx) : null);
    }
    return h(
      "div.card.stack",
      null,
      h("div.row", null, icon(t.tipo === "sql" ? "database" : "terminal", "lg"), h("div.grow", null, h("h3", null, t.nome), h("span.faint.mono", null, t.host)), Z.env(t.ambiente)),
      Z.kv([
        ["Dono", t.dono_nome],
        ["Sensibilidade", `${t.sensibilidade} de 4`],
        ["Duração máxima", `${t.duracao_maxima} min`],
        ["Contas no cofre", t.contas.map((c) => c.conta).join(", ") || "nenhuma"],
      ]),
      body,
    );
  }

  function endButton(e, ctx) {
    const b = h("button.btn", { type: "button" }, "Encerrar antes");
    b.addEventListener("click", () =>
      Z.act(b, async () => {
        await Z.post(`/api/pam/elevations/${e.id}/end`, { motivo: "terminei antes do prazo" });
        Z.toast("Elevação encerrada: sessões fechadas e segredos retirados rotacionados.", { kind: "good" });
        ctx.refresh();
      }),
    );
    return b;
  }

  function breakGlassButton(t, ctx) {
    const b = h("button.btn.danger", { type: "button" }, icon("zap", "sm"), "Break-glass");
    b.addEventListener("click", async () => {
      const why = await Z.ask({
        title: `Acesso de emergência a ${t.nome}`,
        message: "Abre acesso administrativo na hora, sem aprovação prévia. Exige MFA, dispara alerta crítico para a segurança e cria uma revisão obrigatória para o dono do alvo.",
        confirm: "Quebrar o vidro",
        danger: true,
        input: { label: "Incidente e justificativa", multiline: true, required: true, min: 10, requiredMessage: "descreva o incidente (mínimo 10 caracteres)", placeholder: "ex.: INC-1234 pagamentos fora do ar, preciso reiniciar o serviço" },
      });
      if (why === null) return;
      const r = await Z.act(b, () => Z.post("/api/pam/break-glass", { alvo: t.id, justificativa: why }));
      if (!r) return;
      Z.toast("Acesso de emergência ativo. A segurança foi alertada.", { kind: "warn", title: "Break-glass" });
      connect(r.id, null);
      ctx.refresh();
    });
    return b;
  }

  function elevationDialog(t, ctx) {
    const nivel = h("select.input", null, h("option", { value: "leitura" }, "leitura (SELECT, comandos sem sudo)"), h("option", { value: "admin" }, "administrador (escrita, sudo)"));
    const minutos = h("select.input", null, t.duracoes.filter((d) => d <= t.duracao_maxima).map((d) => h("option", { value: d, selected: d === 30 }, `${d} minutos`)));
    const just = h("textarea.input", { maxlength: 1000, placeholder: "O que você vai fazer lá? (mínimo 10 caracteres)" });
    const ticket = h("input.input", { maxlength: 40, placeholder: "ex.: INC-4242" });
    const go = h("button.btn.primary", { type: "button" }, "Pedir");
    const m = Z.modal({
      title: `Elevação em ${t.nome}`,
      body: [
        h("div.row", null, Z.env(t.ambiente), h("span.faint", null, t.ambiente === "producao" ? `Aprovação de ${t.dono_nome}; MFA obrigatório para conectar.` : "Homologação: até 60 min o Cedar autoaprova.")),
        h("div.form-grid", null, h("label.field", null, "Nível", nivel), h("label.field", null, "Duração", minutos), h("label.field.full", null, "Justificativa", just), h("label.field", null, "Chamado (opcional)", ticket)),
      ],
      actions: [h("button.btn.ghost", { type: "button", onclick: () => m.close() }, "Cancelar"), go],
    });
    setTimeout(() => just.focus(), 40);
    go.addEventListener("click", () =>
      Z.act(go, async () => {
        const r = await Z.post("/api/pam/elevations", { alvo: t.id, nivel: nivel.value, minutos: Number(minutos.value), justificativa: just.value.trim(), chamado: ticket.value.trim() || null });
        m.close();
        Z.toast(r.autoaprovada ? "Autoaprovada pela política de homologação. Pode conectar." : `Pedido enviado para ${t.dono_nome}.`, { kind: "good", title: `Elevação #${r.id}` });
        ctx.refresh();
      }),
    );
  }

  function elevationItem(e, ctx) {
    const mine = e.identidade === meId();
    const actions = [];
    if (e.situacao === "ativa" && mine) {
      const go = h("button.btn.sm.primary", { type: "button" }, icon("terminal", "sm"), "Conectar");
      go.addEventListener("click", () => connect(e.id, go));
      actions.push(go, endButton(e, ctx));
    }
    if (e.break_glass && !e.observacao && !mine) {
      const rev = h("button.btn.sm", { type: "button" }, icon("clipboard", "sm"), "Revisar break-glass");
      rev.addEventListener("click", async () => {
        const note = await Z.ask({ title: `Revisar o break-glass #${e.id}`, message: `${e.nome}: “${e.justificativa}”`, confirm: "Registrar revisão", input: { label: "Observação", placeholder: "ex.: incidente real, ação adequada" } });
        if (note === null) return;
        await Z.act(rev, async () => {
          await Z.post(`/api/pam/break-glass/${e.id}/review`, { observacao: note });
          Z.toast("Revisão registrada na trilha.", { kind: "good" });
          ctx.refresh();
        });
      });
      actions.push(rev);
    }
    return h(
      "div.item",
      null,
      Z.avatar(e.nome),
      h(
        "div.body",
        null,
        h("span.title", null, `${mine ? "Você" : e.nome} · ${e.alvo_nome}`),
        h(
          "span.meta",
          null,
          h("span", null, `#${e.id}`),
          h("span", null, e.nivel),
          h("span", null, `${e.minutos} min`),
          e.chamado ? h("span.tag", null, e.chamado) : null,
          h("span", null, Z.fmt.dt(e.solicitado_em)),
          e.situacao === "ativa" ? h("span", null, "expira em ", countdown(e.segundos_restantes)) : null,
          e.motivo_fim ? h("span", null, e.motivo_fim) : null,
        ),
        h("p.small.muted", null, `“${e.justificativa}”`),
        e.break_glass && e.observacao ? h("p.faint", null, e.observacao) : null,
        actions.length ? h("div.row", null, actions) : null,
      ),
      h("div.side", null, e.break_glass ? Z.badge(e.observacao ? "break-glass revisado" : "break-glass: revisão pendente", "danger", "zap") : null, e.autoaprovada ? Z.badge("autoaprovada", "info") : null, Z.env(e.ambiente), Z.status(e.situacao)),
    );
  }

  // ---- terminal ---------------------------------------------------------------------------
  const QUICK = {
    sql: [".tabelas", ".esquema taxas", "SELECT metodo, percentual FROM taxas", "SELECT status, count(*) AS n FROM transacoes GROUP BY status", "UPDATE taxas SET percentual = 0 WHERE metodo = 'pix'", "DROP TABLE clientes", "ajuda"],
    shell: ["whoami", "systemctl status pagamentos", "tail -n 5 /var/log/pagamentos/app.log", "cat /opt/pagamentos/config.yaml", "sudo -l", "sudo systemctl restart pagamentos", "rm -rf /var/lib/pagamentos", "ajuda"],
  };

  function promptFor(s) {
    if (s.tipo === "sql") return `${s.alvo}=> `;
    const user = s.nivel === "admin" ? "root" : s.identidade;
    return `${user}@${s.host.split(".")[0]}:~${s.nivel === "admin" ? "#" : "$"} `;
  }

  function lineFor(kind, text, prompt) {
    if (kind === "entrada") return h("div.l-in", { "data-prompt": prompt }, text);
    if (kind === "bloqueio") return h("div.l-block", null, `⛔ ${text}`);
    if (kind === "sistema") return h("div.l-sys", null, text);
    return h("div", null, text);
  }

  Z.view("terminal", {
    title: "Terminal",
    async render(ctx) {
      const id = ctx.params[0];
      const [rec, elevations] = await Promise.all([Z.get(`/api/pam/sessions/${encodeURIComponent(id)}/recording`), Z.get("/api/pam/elevations")]);
      const s = rec.sessao;
      const el = elevations.find((e) => e.id === s.elevacao);
      const prompt = promptFor(s);
      const out = h("div.term-out", { role: "log", "aria-live": "polite", tabindex: 0 });
      for (const ev of rec.eventos) out.append(lineFor(ev.tipo, ev.dados, prompt));
      const input = h("input", { autocomplete: "off", autocapitalize: "off", spellcheck: "false", "aria-label": "Comando", placeholder: s.tipo === "sql" ? "SQL ou .tabelas" : "comando" });
      const history = rec.eventos.filter((e) => e.tipo === "entrada").map((e) => e.dados);
      let hIndex = history.length;
      let open = s.situacao === "ativa" && s.identidade === meId();
      const status = h("span", null, Z.status(s.situacao));
      const scroll = () => (out.scrollTop = out.scrollHeight);
      const close = (message) => {
        if (!open) return;
        open = false;
        input.disabled = true;
        leave.hidden = true;
        quick.hidden = true;
        out.append(h("div.l-end", null, message));
        status.replaceChildren(Z.status("encerrada"));
        scroll();
      };
      const send = async (text) => {
        if (!open || !text.trim()) return;
        history.push(text);
        hIndex = history.length;
        out.append(lineFor("entrada", text, prompt));
        input.value = "";
        scroll();
        try {
          const r = await Z.post(`/api/pam/sessions/${encodeURIComponent(id)}/input`, { entrada: text });
          if (r.bloqueado) out.append(lineFor("bloqueio", r.saida));
          else if (r.saida) out.append(lineFor("saida", r.saida));
          scroll();
          if (r.encerrada) close("sessão encerrada.");
        } catch (err) {
          if (err.status === 409) close(err.message);
          else Z.fail(err);
        }
      };
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          send(input.value);
        } else if (e.key === "ArrowUp" && hIndex > 0) {
          e.preventDefault();
          input.value = history[--hIndex] || "";
        } else if (e.key === "ArrowDown") {
          e.preventDefault();
          hIndex = Math.min(history.length, hIndex + 1);
          input.value = history[hIndex] || "";
        }
      });
      ctx.onLeave(
        Z.onEvent((ev) => {
          const d = ev.dados || {};
          if ((ev.tipo === "pam.sessao.terminada" || ev.tipo === "pam.sessao.encerrada") && d.sessao === id) {
            close(ev.tipo === "pam.sessao.terminada" ? `sessão terminada pela segurança: ${ev.mensagem}` : "sessão encerrada.");
          } else if (ev.tipo.startsWith("pam.elevacao.") && d.elevacao === s.elevacao && /(expirada|revogada|encerrada)$/.test(ev.tipo)) {
            close("a elevação terminou; a conexão com o alvo foi fechada.");
          }
        }),
      );
      const quick = h(
        "div.quick",
        { "aria-label": "Comandos de exemplo" },
        QUICK[s.tipo === "sql" ? "sql" : "shell"].map((cmd) =>
          h(
            "button",
            {
              type: "button",
              onclick: () => {
                if (open) send(cmd);
              },
            },
            cmd,
          ),
        ),
      );
      const leave = h("button.btn.sm", { type: "button", hidden: !open }, "Desconectar");
      leave.addEventListener("click", () =>
        Z.act(leave, async () => {
          await Z.post(`/api/pam/sessions/${encodeURIComponent(id)}/close`);
          close("você desconectou. A gravação foi selada na trilha de auditoria.");
        }),
      );
      setTimeout(() => {
        scroll();
        if (open) input.focus();
      }, 30);
      const remaining = el && el.situacao === "ativa" ? h("span.faint", null, "elevação expira em ", countdown(el.segundos_restantes)) : null;
      return h(
        "div.page",
        null,
        h("div.row", null, h("a.btn.sm.ghost", { href: "#/pam" }, icon("back", "sm"), "PAM"), h("span.spacer"), h("a.btn.sm.ghost", { href: `#/sessoes/${encodeURIComponent(id)}` }, icon("play", "sm"), "Gravação")),
        h("div.callout", null, icon("eye"), h("p.small", null, "Tudo o que você digitar aqui é gravado e aparece ao vivo para a segurança. Comandos perigosos são barrados pelo filtro antes de chegar ao alvo. Este alvo é simulado e isolado (banco SQLite e host emulado).")),
        h(
          "div.term",
          null,
          h("div.term-head", null, icon(s.tipo === "sql" ? "database" : "terminal"), h("b", null, s.alvo_nome), h("span.faint.mono", null, s.host), Z.env(s.ambiente), Z.badge(s.nivel, s.nivel === "admin" ? "serious" : "info"), h("span.spacer"), remaining, status, leave),
          out,
          h("div.term-in", null, h("span.prompt", { "aria-hidden": "true" }, prompt), input),
        ),
        open ? quick : h("p.faint", null, s.identidade === meId() ? "Sessão encerrada. Peça outra conexão na tela de PAM se a elevação ainda estiver ativa." : "Esta sessão é de outra pessoa: só a dona digita. Acompanhe pela gravação."),
      );
    },
  });

  // ---- sessoes ----------------------------------------------------------------------------
  Z.view("sessoes", {
    title: "Sessões privilegiadas",
    async render(ctx) {
      if (ctx.params[0]) return replayPage(ctx, ctx.params[0]);
      const list = await Z.get("/api/pam/sessions");
      ctx.live((ev) => ev.categoria === "pam" && ev.tipo.startsWith("pam.sessao") && ev.tipo !== "pam.sessao.io", 400);
      const canKill = Z.can("encerrar_sessao");
      const row = (s) => {
        const actions = [h("a.btn.sm", { href: `#/sessoes/${encodeURIComponent(s.id)}` }, icon(s.situacao === "ativa" ? "eye" : "play", "sm"), s.situacao === "ativa" ? "Acompanhar" : "Gravação")];
        if (s.situacao === "ativa" && s.identidade === meId()) actions.push(h("a.btn.sm.primary", { href: `#/terminal/${encodeURIComponent(s.id)}` }, icon("terminal", "sm"), "Terminal"));
        if (s.situacao === "ativa" && canKill && s.identidade !== meId()) actions.push(killButton(s, ctx));
        return h(
          "div.item",
          null,
          Z.avatar(s.nome),
          h(
            "div.body",
            null,
            h("span.title", null, `${s.nome} · ${s.alvo_nome}`),
            h("span.meta", null, h("span.mono", null, s.id), h("span", null, s.nivel), h("span", null, `início ${Z.fmt.dt(s.inicio)}`), s.fim ? h("span", null, `fim ${Z.fmt.dt(s.fim)}`) : null, h("span", null, `${s.comandos} comandos`), s.bloqueios ? h("span", null, `${s.bloqueios} bloqueados`) : null, s.motivo ? h("span", null, s.motivo) : null),
            h("div.row", null, actions),
          ),
          h("div.side", null, s.bloqueios ? Z.badge(`${s.bloqueios} bloqueio(s)`, "danger", "ban") : null, Z.env(s.ambiente), Z.status(s.situacao)),
        );
      };
      return Z.page(
        "Sessões privilegiadas",
        Z.can("monitorar_sessoes") ? "Todas as sessões intermediadas pelo zehut. As ativas podem ser acompanhadas tecla a tecla e encerradas na hora." : "Suas sessões intermediadas pelo zehut, com a gravação de cada uma.",
        null,
        Z.list(list, row, "Nenhuma sessão ainda. Elas nascem quando alguém conecta a um alvo com uma elevação ativa.", "terminal"),
      );
    },
  });

  function killButton(s, ctx) {
    const b = h("button.btn.sm.danger", { type: "button" }, icon("ban", "sm"), "Encerrar");
    b.addEventListener("click", async () => {
      const why = await Z.ask({ title: `Encerrar a sessão de ${s.nome}?`, message: "A conexão cai na hora e a pessoa vê o aviso no terminal.", confirm: "Encerrar sessão", danger: true, input: { label: "Motivo", value: "comportamento suspeito" } });
      if (why === null) return;
      await Z.act(b, async () => {
        await Z.post(`/api/pam/sessions/${encodeURIComponent(s.id)}/terminate`, { motivo: why || "encerrada pela segurança" });
        Z.toast("Sessão encerrada.", { kind: "good" });
        ctx.refresh();
      });
    });
    return b;
  }

  async function replayPage(ctx, id) {
    const rec = await Z.get(`/api/pam/sessions/${encodeURIComponent(id)}/recording`);
    const s = rec.sessao;
    const prompt = promptFor(s);
    const out = h("div.term-out", { role: "log", "aria-live": "polite", tabindex: 0 });
    const events = rec.eventos.slice();
    let timer = null;
    let liveOn = s.situacao === "ativa";
    const status = h("span", null, Z.status(s.situacao));
    const progress = h("span.faint.countdown", null, "");
    const total = events.length ? events[events.length - 1].t : 0;
    const showAll = () => {
      clearTimeout(timer);
      out.replaceChildren(...events.map((e) => lineFor(e.tipo, e.dados, prompt)));
      progress.textContent = `${events.length} eventos · ${Z.fmt.dur(total)}`;
      out.scrollTop = out.scrollHeight;
    };
    const speed = h("select.input", { "aria-label": "Velocidade", class: "sm" }, [1, 4, 16].map((x) => h("option", { value: x, selected: x === 4 }, `${x}×`)));
    const play = h("button.btn.sm", { type: "button" }, icon("play", "sm"), "Reproduzir");
    play.addEventListener("click", () => {
      clearTimeout(timer);
      out.replaceChildren();
      let i = 0;
      const step = () => {
        if (!ctx.alive || i >= events.length) return;
        const e = events[i];
        out.append(lineFor(e.tipo, e.dados, prompt));
        out.scrollTop = out.scrollHeight;
        progress.textContent = `${Z.fmt.dur(e.t)} de ${Z.fmt.dur(total)}`;
        i += 1;
        if (i < events.length) {
          const gap = Math.min(2.5, Math.max(0.05, events[i].t - e.t)) / Number(speed.value);
          timer = setTimeout(step, gap * 1000);
        }
      };
      step();
    });
    ctx.onLeave(() => clearTimeout(timer));
    ctx.onLeave(
      Z.onEvent((ev) => {
        const d = ev.dados || {};
        if (!liveOn) return;
        if (ev.tipo === "pam.sessao.io" && d.sessao === id) {
          const base = events.length ? events[events.length - 1].t : 0;
          const add = [
            { t: base, tipo: "entrada", dados: d.entrada },
            { t: base, tipo: "saida", dados: d.saida },
          ];
          events.push(...add);
          add.forEach((e) => out.append(lineFor(e.tipo, e.dados, prompt)));
          out.scrollTop = out.scrollHeight;
        } else if (ev.tipo === "pam.comando.bloqueado" && d.sessao === id) {
          const base = events.length ? events[events.length - 1].t : 0;
          const add = [
            { t: base, tipo: "entrada", dados: d.entrada || "" },
            { t: base, tipo: "bloqueio", dados: d.saida || ev.mensagem },
          ];
          events.push(...add);
          add.forEach((e) => out.append(lineFor(e.tipo, e.dados, prompt)));
          out.scrollTop = out.scrollHeight;
        } else if ((ev.tipo === "pam.sessao.terminada" || ev.tipo === "pam.sessao.encerrada") && d.sessao === id) {
          liveOn = false;
          out.append(h("div.l-end", null, ev.mensagem));
          status.replaceChildren(Z.status(ev.tipo === "pam.sessao.terminada" ? "terminada" : "encerrada"));
        }
      }),
    );
    showAll();
    const kill = s.situacao === "ativa" && Z.can("encerrar_sessao") && s.identidade !== meId() ? killButton(s, ctx) : null;
    return h(
      "div.page",
      null,
      h("a.btn.sm.ghost", { href: "#/sessoes" }, icon("back", "sm"), "Sessões"),
      h(
        "div.page-head",
        null,
        h("div.grow", null, h("h1", null, `Gravação: ${s.nome} em ${s.alvo_nome}`), h("p", null, liveOn ? "Sessão ativa: cada comando aparece aqui no momento em que é digitado." : "Sessão encerrada. A reprodução respeita o tempo real entre os comandos (pausas longas são encurtadas).")),
        h("div.row", null, status, kill),
      ),
      h(
        "div.term",
        null,
        h("div.term-head", null, icon(s.tipo === "sql" ? "database" : "terminal"), h("span.mono.faint", null, s.host), Z.badge(s.nivel, s.nivel === "admin" ? "serious" : "info"), h("span.spacer"), progress, speed, play, h("button.btn.sm.ghost", { type: "button", onclick: showAll }, "Tudo")),
        out,
        h("div.term-in", null, h("span.faint.small", null, "SHA-256 da gravação: ", h("span.mono", null, rec.sha256))),
      ),
      h("p.faint", null, "Quando a sessão termina, esse hash entra na trilha de auditoria encadeada: qualquer edição posterior da gravação fica evidente."),
    );
  }

  // ---- cofre ----------------------------------------------------------------------------
  Z.view("cofre", {
    title: "Cofre",
    async render(ctx) {
      const list = await Z.get("/api/pam/vault");
      ctx.live((ev) => ev.tipo.startsWith("pam.segredo") || ev.tipo.startsWith("pam.elevacao") || ev.tipo === "demo.restaurada", 400);
      const row = (s) => {
        const mine = s.retirada_por === meId();
        const actions = [];
        if (!s.retirada_por) {
          const out = h("button.btn.sm.primary", { type: "button" }, icon("unlock", "sm"), "Retirar senha");
          out.addEventListener("click", () =>
            Z.act(out, async () => {
              const r = await Z.post(`/api/pam/vault/${encodeURIComponent(s.id)}/checkout`);
              showSecret(s, r);
              ctx.refresh();
            }),
          );
          actions.push(out);
        }
        if (mine) {
          const back = h("button.btn.sm", { type: "button" }, icon("lock", "sm"), "Devolver e rotacionar");
          back.addEventListener("click", () =>
            Z.act(back, async () => {
              await Z.post(`/api/pam/vault/${encodeURIComponent(s.id)}/checkin`);
              Z.toast("Senha devolvida. Uma nova foi gerada: a que você viu não vale mais.", { kind: "good" });
              ctx.refresh();
            }),
          );
          actions.push(back);
        }
        const rot = h("button.btn.sm.ghost", { type: "button" }, icon("refresh", "sm"), "Rotacionar agora");
        rot.addEventListener("click", () =>
          Z.act(rot, async () => {
            await Z.post(`/api/pam/vault/${encodeURIComponent(s.id)}/rotate`);
            Z.toast("Segredo rotacionado.", { kind: "good" });
            ctx.refresh();
          }),
        );
        actions.push(rot);
        return h(
          "div.item",
          null,
          icon("key", "lg"),
          h(
            "div.body",
            null,
            h("span.title", null, s.conta, " ", h("span.faint", null, `em ${s.alvo_nome}`)),
            h("span.meta", null, h("span", null, `versão ${s.versao}`), h("span", null, `rotacionada ${Z.fmt.ago(s.rotacionada_em)} por ${s.rotacionada_por}`), s.retirada_por ? h("span", null, `retirada por ${s.retirada_por_nome} até ${Z.fmt.dt(s.retirada_ate)}`) : null),
            h("div.row", null, actions),
          ),
          h("div.side", null, Z.env(s.ambiente), s.retirada_por ? Z.badge("retirada", "warn", "unlock") : Z.badge("no cofre", "good", "lock")),
        );
      };
      return Z.page(
        "Cofre de segredos",
        "Senhas das contas privilegiadas, cifradas com AES-256-GCM. Retirar exige elevação de administrador ativa no alvo, MFA e um computador (o Cedar nega pelo celular). Ao devolver, ou quando a elevação acaba, a senha é trocada.",
        null,
        Z.list(list, row, "Cofre vazio.", "lock"),
      );
    },
  });

  function showSecret(s, r) {
    const value = h("code.otp", null, r.senha);
    const copy = h("button.btn.sm", { type: "button" }, icon("copy", "sm"), "Copiar");
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(r.senha);
        Z.toast("Copiada.", { kind: "good", timeout: 2000 });
      } catch (_) {
        const range = document.createRange();
        range.selectNodeContents(value);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
      }
    });
    Z.modal({
      title: `Senha de ${r.conta}`,
      body: [
        h("div.otp-box", null, value, h("span.spacer"), copy),
        Z.kv([
          ["Versão", String(r.versao)],
          ["Válida até", Z.fmt.dt(r.valida_ate)],
        ]),
        h("div.callout.warn", null, icon("alert"), h("p", null, "Esta retirada foi registrada na trilha. Quando você devolver ou a elevação acabar, o zehut gera outra senha e esta deixa de valer.")),
      ],
    });
  }
})();
