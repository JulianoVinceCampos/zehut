/* zehut: entrada, painel, feed ao vivo, pessoas e ciclo de vida (JML). */
(() => {
  "use strict";
  const { h, icon } = Z;
  const REPO = "https://github.com/JulianoVinceCampos/zehut";

  // ---- entrar ---------------------------------------------------------------
  async function signIn(usuario, senha, btn) {
    return Z.act(btn, async () => {
      await Z.post("/api/auth/login", { usuario, senha }, { allow401: true });
      await Z.refreshMe();
      Z.state.seen.clear();
      Z.state.events = [];
      document.getElementById("toasts").replaceChildren(); // avisos da sessao anterior ja nao valem
      Z.stream.start();
      Z.go("#/painel");
      if (Z.guide) Z.guide.afterLogin();
    });
  }

  const firstName = (nome) => String(nome || "").split(" ")[0];
  const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /** Copia um texto e avisa; sem a API de area de transferencia, seleciona para o Ctrl+C. */
  async function copyText(text, label, field) {
    try {
      await navigator.clipboard.writeText(text);
      Z.toast(`${label} copiado.`, { kind: "good", timeout: 2500 });
    } catch (_) {
      if (field) {
        field.focus();
        field.select();
      }
      Z.toast(`Use Ctrl+C para copiar: ${text}`, { kind: "info", timeout: 5000 });
    }
  }

  Z.view("entrar", {
    public: true,
    title: "Entrar",
    async render(ctx) {
      const meta = Z.state.meta || (Z.state.meta = await Z.get("/api/meta"));
      const personas = meta.personas;
      const n = personas.length;
      const reduced = reducedMotion();
      let idx = 0;

      // ---- formulario com as credenciais padrao ja preenchidas ----
      const user = h("input.input", { id: "login-user", autocomplete: "username", autocapitalize: "none", spellcheck: "false", value: personas[0] ? personas[0].usuario : "" });
      const pass = h("input.input", { id: "login-pass", type: "password", autocomplete: "current-password", value: meta.senha_demo });
      const eye = h("button.icon-btn.eye", { type: "button", "aria-label": "Mostrar a senha", "aria-pressed": "false" }, icon("eye"));
      eye.addEventListener("click", () => {
        const show = pass.type === "password";
        pass.type = show ? "text" : "password";
        eye.setAttribute("aria-pressed", String(show));
        eye.setAttribute("aria-label", show ? "Esconder a senha" : "Mostrar a senha");
      });
      const goLabel = h("span", null, "Entrar");
      const go = h("button.btn-3d", { type: "submit" }, icon("unlock", "sm"), goLabel);
      const userCode = h("code", null, user.value);
      const syncLabel = () => {
        const p = personas.find((x) => x.usuario === user.value.trim());
        goLabel.textContent = p ? `Entrar como ${firstName(p.nome)}` : "Entrar";
      };
      user.addEventListener("input", syncLabel);
      syncLabel();
      const credRow = (label, code, value, field) =>
        h(
          "div.cred",
          null,
          h("span.cred-k", null, label),
          code,
          h("button.icon-btn.sm-btn", { type: "button", "aria-label": `Copiar ${label.toLowerCase()}`, title: `Copiar ${label.toLowerCase()}`, onclick: () => copyText(value(), label, field) }, icon("copy", "sm")),
        );
      const form = h(
        "form.login-form",
        {
          onsubmit: (e) => {
            e.preventDefault();
            signIn(user.value.trim(), pass.value, go);
          },
        },
        h("label.field", { for: "login-user" }, "Usuário", user),
        h("label.field", { for: "login-pass" }, "Senha", h("span.pass-wrap", null, pass, eye)),
        go,
      );
      const card = h(
        "section.tilt",
        { "aria-labelledby": "login-title" },
        h(
          "div.glass",
          null,
          h("span.glare", { "aria-hidden": "true" }),
          emblem(),
          h("h2", { id: "login-title" }, `Entrar na ${meta.empresa}`),
          h("p.muted.small", null, "As credenciais padrão já estão preenchidas. É só entrar, ou escolha outra persona no carrossel."),
          h(
            "div.demo-creds",
            null,
            h("div.demo-creds-head", null, icon("key", "sm"), h("b", null, "Acesso padrão da demonstração")),
            credRow("Usuário", userCode, () => user.value.trim(), user),
            credRow("Senha", h("code", null, meta.senha_demo), () => meta.senha_demo, pass),
          ),
          form,
          h("p.faint.small.mfa-hint", null, icon("shield", "sm"), "Ações sensíveis pedem MFA: o código TOTP aparece na própria tela."),
        ),
      );

      // ---- carrossel 3D das personas ----
      const ring = h("div.ring", { role: "group", "aria-label": "Personas da demonstração" });
      ring.style.setProperty("--step", `${360 / Math.max(1, n)}deg`);
      const counter = h("span.ring-count", { "aria-live": "polite" });
      const tourText = h("p.ring-tour", { "aria-live": "polite" });
      let rot = 0;
      let dragged = false;
      const cards = personas.map((p, i) => {
        const el = h(
          "button.p3d",
          { type: "button", tabindex: i === 0 ? 0 : -1, dataset: { hue: String(i % 8) }, "aria-label": `${p.nome}, ${p.cargo}. Persona ${i + 1} de ${n}.` },
          h("span.p3d-avatar", { "aria-hidden": "true" }, Z.initials(p.nome)),
          h("b", null, p.nome),
          h("span.p3d-role", null, p.cargo),
          h("span.p3d-dept", null, p.departamento),
          p.vinculo === "prestador" ? Z.badge("prestador", "warn", "clock") : null,
          h("span.p3d-go", null, "Entrar", icon("chevron", "sm")),
        );
        el.style.setProperty("--i", String(i));
        el.addEventListener("click", () => {
          if (dragged) return;
          if (i === idx) signIn(p.usuario, meta.senha_demo, el);
          else select(i);
        });
        return el;
      });
      ring.append(...cards);
      const mod = (v) => ((v % n) + n) % n;
      const paintRing = () => {
        ring.style.setProperty("--a", `${-rot * (360 / n)}deg`);
        cards.forEach((el, i) => {
          const d = Math.min(Math.abs(i - idx), n - Math.abs(i - idx));
          el.dataset.d = String(Math.min(d, 3));
          el.tabIndex = i === idx ? 0 : -1;
          el.setAttribute("aria-current", i === idx ? "true" : "false");
        });
      };
      function select(i, focus = false) {
        const target = mod(i);
        let delta = target - idx;
        if (delta > n / 2) delta -= n;
        if (delta < -n / 2) delta += n;
        rot += delta; // o caminho mais curto: o anel nunca da uma volta inteira a toa
        idx = target;
        apply(focus);
      }
      function apply(focus) {
        const p = personas[idx];
        user.value = p.usuario;
        userCode.textContent = p.usuario;
        syncLabel();
        counter.textContent = `${idx + 1} de ${n} · ${p.nome}`;
        tourText.textContent = p.roteiro || "";
        paintRing();
        if (focus) cards[idx].focus({ preventScroll: true });
      }
      ring.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowDown") {
          e.preventDefault();
          select(idx + 1, true);
        } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
          e.preventDefault();
          select(idx - 1, true);
        }
      });
      const stage = h("div.carousel", null, ring);
      // arrastar para girar (mouse ou dedo); um toque curto continua sendo clique
      let startX = 0;
      let startRot = 0;
      let pointer = null;
      stage.addEventListener("pointerdown", (e) => {
        if (e.button !== 0) return;
        pointer = e.pointerId;
        startX = e.clientX;
        startRot = rot;
        dragged = false;
      });
      stage.addEventListener("pointermove", (e) => {
        if (pointer !== e.pointerId) return;
        const dx = e.clientX - startX;
        if (!dragged && Math.abs(dx) < 8) return;
        if (!dragged) {
          dragged = true;
          stage.classList.add("dragging");
          stage.setPointerCapture(e.pointerId);
        }
        rot = startRot - dx / (cards[0].offsetWidth || 200);
        ring.style.setProperty("--a", `${-rot * (360 / n)}deg`);
      });
      const endDrag = (e) => {
        if (pointer !== e.pointerId) return;
        pointer = null;
        stage.classList.remove("dragging");
        if (!dragged) return;
        rot = Math.round(rot);
        idx = mod(rot);
        apply(false);
        setTimeout(() => (dragged = false), 0);
      };
      stage.addEventListener("pointerup", endDrag);
      stage.addEventListener("pointercancel", endDrag);
      const sizeRing = () => {
        const cw = cards[0] ? cards[0].offsetWidth : 200;
        const radius = Math.round(cw / 2 / Math.tan(Math.PI / Math.max(3, n)) + cw * 0.12);
        stage.style.setProperty("--r", `${radius}px`);
      };

      // ---- cena, inclinacao do cartao e medidas: so depois de a tela estar no DOM ----
      const canvas = h("canvas.login-scene", { "aria-hidden": "true" });
      requestAnimationFrame(() => {
        if (!ctx.alive) return;
        sizeRing();
        select(0);
        const stop = Z.scene3d ? Z.scene3d(canvas, { reduced }) : () => {};
        ctx.onLeave(stop);
        const onResize = () => sizeRing();
        window.addEventListener("resize", onResize);
        ctx.onLeave(() => window.removeEventListener("resize", onResize));
        if (!reduced && window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
          let raf = 0;
          const onMove = (e) => {
            cancelAnimationFrame(raf);
            raf = requestAnimationFrame(() => {
              const r = card.getBoundingClientRect();
              const dx = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / (r.width / 1.2)));
              const dy = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / (r.height / 1.2)));
              card.style.setProperty("--ry", `${(dx * 7).toFixed(2)}deg`);
              card.style.setProperty("--rx", `${(-dy * 6).toFixed(2)}deg`);
              card.style.setProperty("--gx", `${((dx + 1) * 50).toFixed(1)}%`);
              card.style.setProperty("--gy", `${((dy + 1) * 50).toFixed(1)}%`);
            });
          };
          const onOut = (e) => {
            if (e.relatedTarget) return;
            card.style.setProperty("--ry", "0deg");
            card.style.setProperty("--rx", "0deg");
          };
          window.addEventListener("pointermove", onMove, { passive: true });
          document.addEventListener("pointerout", onOut);
          ctx.onLeave(() => {
            cancelAnimationFrame(raf);
            window.removeEventListener("pointermove", onMove);
            document.removeEventListener("pointerout", onOut);
          });
        }
      });

      return h(
        "div.login3d",
        null,
        canvas,
        h("div.login-vignette", { "aria-hidden": "true" }),
        h(
          "header.login-top",
          null,
          h("div.brand", null, Z.logo(), "zehut"),
          h("span.spacer"),
          h("a.chip-btn", { href: REPO, target: "_blank", rel: "noopener" }, icon("github", "sm"), h("span.hide-xs", null, "código no GitHub")),
        ),
        h(
          "div.login-stage",
          null,
          h(
            "section.login-copy",
            null,
            h("span.eyebrow", null, "IAM · IGA · PAM · RBAC · ABAC · Cedar"),
            h("h1", null, "Identidade e acesso ", h("span.grad", null, "de ponta a ponta, em tempo real.")),
            h("p.lead", null, "Um console de verdade para uma empresa fictícia: cada clique passa pelo Cedar, pedidos seguem aprovação em cadeia, o acesso privilegiado é temporário e gravado, e a trilha de auditoria é encadeada por hash."),
            h(
              "div.facets",
              null,
              facet("shield", "Autorização explicável", "Toda decisão mostra a política Cedar que decidiu."),
              facet("check-circle", "Governança (IGA)", "Catálogo, aprovação em cadeia, SoD, revisões e JML."),
              facet("key", "PAM just-in-time", "Elevação com prazo, MFA, sessão gravada e cofre."),
              facet("pulse", "Tudo ao vivo", "Duas personas em dois navegadores: uma tela reage à outra."),
            ),
          ),
          card,
        ),
        h(
          "section.login-personas",
          { "aria-labelledby": "personas-title" },
          h("div.personas-head", null, h("h2", { id: "personas-title" }, "Ou escolha quem você quer ser"), h("p.muted", null, "Cada persona tem um papel e um roteiro. Gire o carrossel (arraste ou use as setas) e clique na pessoa da frente para entrar.")),
          stage,
          h(
            "div.ring-ctrl",
            null,
            h("button.icon-btn.round", { type: "button", "aria-label": "Persona anterior", onclick: () => select(idx - 1, true) }, icon("back")),
            counter,
            h("button.icon-btn.round", { type: "button", "aria-label": "Próxima persona", onclick: () => select(idx + 1, true) }, icon("chevron")),
          ),
          tourText,
        ),
        h("footer.login-foot", null, h("p", null, meta.aviso), h("p", null, `zehut ${meta.versao} · `, h("a", { href: REPO, target: "_blank", rel: "noopener" }, "código-fonte"), " · licença MIT")),
      );
    },
  });

  function facet(ico, title, text) {
    return h("div.facet", null, h("span.facet-ico", null, icon(ico)), h("div", null, h("b", null, title), h("span", null, text)));
  }

  /** O escudo do zehut em 3D: camadas empilhadas em profundidade, girando devagar. */
  function emblem() {
    const layers = Array.from({ length: 9 }, (_, i) => {
      const s = Z.logo();
      s.classList.add("layer");
      s.style.setProperty("--z", String(i));
      return s;
    });
    return h("div.emblem", { "aria-hidden": "true" }, h("span.orbit"), h("span.orbit.o2"), h("div.emblem-spin", null, layers));
  }

  // ---- painel ---------------------------------------------------------------
  const KPIS = [
    ["identidades_ativas", "Identidades ativas", "#/pessoas", "ver_identidades"],
    ["online", "Pessoas online", "#/ao-vivo"],
    ["pedidos_pendentes", "Pedidos pendentes", "#/aprovacoes"],
    ["elevacoes_ativas", "Elevações ativas", "#/pam"],
    ["sessoes_privilegiadas", "Sessões privilegiadas", "#/sessoes"],
    ["violacoes_sod", "Violações de SoD", "#/sod", "ver_identidades", true],
    ["contas_orfas", "Contas órfãs", "#/contas", "ver_identidades", true],
    ["contas_dormentes", "Contas dormentes", "#/contas", "ver_identidades", true],
    ["campanhas_abertas", "Campanhas abertas", "#/campanhas", "gerenciar_campanhas"],
    ["segredos_retirados", "Segredos retirados", "#/cofre"],
    ["eventos_auditoria", "Eventos na trilha", "#/auditoria"],
  ];

  Z.view("painel", {
    title: "Painel",
    cap: "ver_painel",
    async render(ctx) {
      const [d, online] = await Promise.all([Z.get("/api/dashboard"), Z.get("/api/online")]);
      const me = Z.state.me;
      ctx.live((ev) => ev.tipo !== "pam.sessao.io", 2500);
      const tasks = d.minhas_tarefas;
      const first = me.identidade.nome.split(" ")[0];
      return Z.page(
        `Olá, ${first}`,
        `${me.identidade.cargo} · ${me.identidade.departamento_nome}. Papéis: ${me.papeis.join(", ")}.`,
        null,
        h(
          "div.split-2",
          null,
          h(
            "div.stack",
            null,
            d.roteiro ? h("div.callout", { "data-tour": "roteiro" }, icon("info"), h("div", null, h("b", null, "Seu roteiro nesta demonstração"), h("p.muted", null, d.roteiro))) : null,
            h(
              "div.grid.tiles",
              { "data-tour": "tarefas" },
              taskTile("Pedidos para aprovar", tasks.aprovacoes, "#/aprovacoes"),
              taskTile("Elevações para aprovar", tasks.elevacoes, "#/aprovacoes"),
              taskTile("Revisões de acesso", tasks.revisoes, "#/revisoes"),
            ),
          ),
          sessionCard(me, d.meu_risco),
        ),
        h("h2", null, "A organização agora"),
        h(
          "div.grid.tiles",
          { "data-tour": "kpis" },
          KPIS.map(([key, label, href, cap, alert]) => {
            const value = d.kpis[key] ?? 0;
            const linked = !cap || Z.can(cap);
            return h(linked ? "a.tile" : "div.tile", { href: linked ? href : null, class: alert && value ? "alert" : null }, h("span.label", null, label), h("span.value", null, Z.fmt.num(value)));
          }),
        ),
        decisionsChart(d.decisoes),
        h(
          "div.card",
          { "data-tour": "online" },
          h("div.card-head", null, h("div.grow", null, h("h2", null, "Quem está online"), h("p", null, "Sessões web ativas agora. Abra outro navegador com outra persona e ela aparece aqui."))),
          online.length
            ? h(
                "div.row",
                null,
                online.map((o) =>
                  h(
                    "span.chip-btn",
                    { title: o.mfa ? "MFA validado" : "sem MFA" },
                    Z.avatar(o.nome),
                    o.nome,
                    o.dispositivos.map((dv) => icon(dv === "celular" ? "phone" : "monitor", "sm")),
                    o.mfa ? icon("shield", "sm") : null,
                  ),
                ),
              )
            : Z.empty("Ninguém online."),
        ),
      );
    },
  });

  function taskTile(label, n, href) {
    return h("a.tile", { href, class: n ? "alert" : null }, h("span.label", null, label), h("span.value", null, String(n)), h("span.hint", null, n ? "esperando você" : "nada pendente"));
  }

  function sessionCard(me, risk) {
    const s = me.sessao;
    const pts = risk.pontos;
    const meterKind = pts >= 80 ? "danger" : pts >= 40 ? "warn" : "";
    const bar = h("span");
    bar.style.width = `${Math.min(100, pts)}%`;
    return h(
      "div.card",
      { "data-tour": "sessao" },
      h("div.card-head", null, h("div.grow", null, h("h2", null, "Sua sessão e seu risco"), h("p", null, "O risco entra no contexto de toda decisão do Cedar; com 80 ou mais quase tudo é negado."))),
      h("div.row", null, h("span.big-num", null, String(pts)), h("div.grow.stack.tight", null, h(`div.meter${meterKind ? "." + meterKind : ""}`, { role: "meter", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": pts, "aria-label": "Pontuação de risco" }, bar), h("span.faint", null, "0 a 100"))),
      risk.fatores.length ? h("ul.stack.tight.small", null, risk.fatores.map((f) => h("li.row", null, h("span.grow", null, f.fator), h("b", null, `+${f.pontos}`)))) : h("p.faint", null, "Nenhum fator de risco agora."),
      h("div.divider"),
      Z.kv([
        ["MFA", s.mfa ? h("span.row.tight", null, Z.badge("validado", "good", "shield"), h("span.faint", null, Z.fmt.ago(s.mfa_em))) : h("button.btn.sm", { onclick: () => Z.mfaPrompt() }, icon("shield", "sm"), "Validar agora")],
        ["Dispositivo", s.dispositivo],
        ["Rede", s.rede === "corporativa" ? "corporativa" : "externa (fora da VPN)"],
        ["Expira", Z.fmt.dt(s.expira_em)],
      ]),
    );
  }

  /** Colunas empilhadas: permitido x negado por minuto (cores validadas para daltonismo). */
  function decisionsChart(series) {
    const W = 640, H = 200, L = 34, R = 8, T = 10, B = 26;
    const n = series.length;
    const totals = series.map((p) => p.permitido + p.negado);
    const max = Math.max(1, ...totals);
    const nice = niceMax(max);
    const slot = (W - L - R) / n;
    const bw = Math.min(16, slot - 3);
    const y = (v) => T + (H - T - B) * (1 - v / nice);
    const sum = series.reduce((a, p) => [a[0] + p.permitido, a[1] + p.negado], [0, 0]);
    const svg = Z.svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Decisões por minuto: ${sum[0]} permitidas e ${sum[1]} negadas nos últimos 30 minutos` });
    for (const v of [0, nice / 2, nice]) {
      svg.append(Z.svg("line", { class: v === 0 ? "baseline" : "gridline", x1: L, x2: W - R, y1: y(v), y2: y(v) }));
      svg.append(Z.svg("text", { class: "tick", x: L - 8, y: y(v) + 4, "text-anchor": "end" }, Z.fmt.num(v)));
    }
    const tip = h("div.tooltip", { hidden: true });
    const wrap = h("div.chart", null, svg, tip);
    series.forEach((p, i) => {
      const x = L + i * slot + (slot - bw) / 2;
      const band = Z.svg("rect", { class: "hover-band", x: L + i * slot, y: T, width: slot, height: H - T - B });
      svg.append(band);
      const allowH = (H - T - B) * (p.permitido / nice);
      const denyH = (H - T - B) * (p.negado / nice);
      const base = H - B;
      if (p.permitido) svg.append(Z.svg("path", { class: "bar-allow", d: column(x, base - allowH, bw, allowH, !p.negado) }));
      if (p.negado) {
        const gap = p.permitido ? 2 : 0;
        svg.append(Z.svg("path", { class: "bar-deny", d: column(x, base - allowH - gap - denyH, bw, denyH, true) }));
      }
      if (i % 10 === 0 || i === n - 1) svg.append(Z.svg("text", { class: "tick", x: L + i * slot + slot / 2, y: H - 8, "text-anchor": "middle" }, Z.fmt.dt(p.minuto).slice(-5)));
      const hit = Z.svg("rect", { class: "hit", x: L + i * slot, y: T, width: slot, height: H - T - B });
      hit.addEventListener("pointerenter", () => {
        band.classList.add("on");
        tip.replaceChildren(
          h("span.t-head", null, Z.fmt.dt(p.minuto)),
          h("span.t-row", null, h("span.sw.allow"), "permitidas", h("b", null, String(p.permitido))),
          h("span.t-row", null, h("span.sw.deny"), "negadas", h("b", null, String(p.negado))),
        );
        tip.hidden = false;
        const box = wrap.getBoundingClientRect();
        const r = hit.getBoundingClientRect();
        const left = r.left - box.left + r.width / 2;
        tip.style.left = `${Math.min(Math.max(0, left - 75), box.width - 160)}px`;
        tip.style.top = "0px";
      });
      hit.addEventListener("pointerleave", () => {
        band.classList.remove("on");
        tip.hidden = true;
      });
      svg.append(hit);
    });
    const table = h(
      "div.scroll-x",
      { hidden: true },
      h(
        "table.data",
        null,
        h("thead", null, h("tr", null, h("th", null, "Minuto"), h("th.num", null, "Permitidas"), h("th.num", null, "Negadas"))),
        h("tbody", null, series.filter((p) => p.permitido || p.negado).map((p) => h("tr", null, h("td", null, Z.fmt.dt(p.minuto)), h("td.num", null, String(p.permitido)), h("td.num", null, String(p.negado))))),
      ),
    );
    const toggle = h("button.btn.sm.ghost", { type: "button" }, icon("table", "sm"), "Ver tabela");
    toggle.addEventListener("click", () => {
      table.hidden = !table.hidden;
      wrap.hidden = !table.hidden;
      toggle.lastChild.textContent = table.hidden ? "Ver tabela" : "Ver gráfico";
    });
    return h(
      "div.card",
      { "data-tour": "decisoes" },
      h(
        "div.card-head",
        null,
        h("div.grow", null, h("h2", null, "Decisões do Cedar nos últimos 30 minutos"), h("p", null, "Cada barra é um minuto; conta as decisões publicadas no feed ao vivo.")),
        h("div.legend", null, h("span.key", null, h("span.sw.allow"), `Permitidas (${sum[0]})`), h("span.key", null, h("span.sw.deny"), `Negadas (${sum[1]})`)),
        toggle,
      ),
      wrap,
      table,
    );
  }
  function niceMax(v) {
    const p = 10 ** Math.floor(Math.log10(v));
    for (const m of [1, 2, 5, 10]) if (m * p >= v) return Math.max(2, m * p);
    return v;
  }
  function column(x, y, w, hgt, roundTop) {
    if (hgt <= 0) return "";
    const r = roundTop ? Math.min(4, hgt, w / 2) : 0;
    return `M${x},${y + hgt}V${y + r}${r ? `Q${x},${y} ${x + r},${y}` : ""}H${x + w - r}${r ? `Q${x + w},${y} ${x + w},${y + r}` : ""}V${y + hgt}Z`;
  }

  // ---- ao vivo --------------------------------------------------------------
  const CATS = [
    ["", "Tudo"],
    ["autorizacao", "Autorização"],
    ["autenticacao", "Autenticação"],
    ["iga", "IGA"],
    ["pam", "PAM"],
    ["jml", "Ciclo de vida"],
    ["politica", "Políticas"],
    ["sistema", "Sistema"],
  ];
  Z.view("ao-vivo", {
    title: "Ao vivo",
    render(ctx) {
      let filter = "";
      let onlyDenied = false;
      let paused = false;
      const listEl = h("div.list.feed");
      const card = h("div.card.flush", null, listEl);
      const counter = h("span.faint");
      const matches = (ev) => (!filter || ev.categoria === filter || (filter === "sistema" && ev.categoria === "auditoria")) && (!onlyDenied || ev.resultado === "negado");
      const paint = () => {
        const items = Z.state.events.filter(matches).slice(-150).reverse();
        listEl.replaceChildren(...items.map(eventRow));
        if (!items.length) listEl.append(Z.empty("Nenhum evento ainda. Faça algo em outra aba (ou peça para alguém) e ele aparece aqui na hora.", "pulse"));
        const decisions = Z.state.events.filter((e) => e.tipo === "authz.decisao");
        counter.textContent = `${Z.state.events.length} eventos nesta sessão · ${decisions.filter((e) => e.resultado === "permitido").length} permitidos · ${decisions.filter((e) => e.resultado === "negado").length} negados`;
      };
      const seg = h(
        "div.seg",
        { role: "group", "aria-label": "Filtrar por categoria" },
        CATS.map(([key, label]) => {
          const b = h("button", { type: "button", class: key === filter ? "on" : null, "aria-pressed": String(key === filter) }, label);
          b.addEventListener("click", () => {
            filter = key;
            seg.querySelectorAll("button").forEach((x) => {
              x.classList.toggle("on", x === b);
              x.setAttribute("aria-pressed", String(x === b));
            });
            paint();
          });
          return b;
        }),
      );
      const denied = h("input", { type: "checkbox" });
      denied.addEventListener("change", () => {
        onlyDenied = denied.checked;
        paint();
      });
      const pause = h("button.btn.sm", { type: "button" }, icon("pause", "sm"), "Pausar");
      pause.addEventListener("click", () => {
        paused = pause.classList.toggle("primary");
        pause.replaceChildren(icon(paused ? "play" : "pause", "sm"), paused ? "Retomar" : "Pausar");
        if (!paused) paint();
      });
      ctx.onLeave(
        Z.onEvent((ev) => {
          if (paused || !matches(ev)) return;
          const empty = listEl.querySelector(".empty");
          if (empty) empty.remove();
          listEl.prepend(eventRow(ev));
          while (listEl.children.length > 150) listEl.lastElementChild.remove();
          const decisions = Z.state.events.filter((e) => e.tipo === "authz.decisao");
          counter.textContent = `${Z.state.events.length} eventos nesta sessão · ${decisions.filter((e) => e.resultado === "permitido").length} permitidos · ${decisions.filter((e) => e.resultado === "negado").length} negados`;
        }),
      );
      paint();
      return Z.page(
        "Ao vivo",
        "Eventos publicados pelo servidor por Server-Sent Events: decisões do Cedar, logins, pedidos, aprovações, sessões privilegiadas. Quem não é da segurança vê só os eventos públicos e os que são para si.",
        h("span.live", { "data-live": "" , class: Z.state.live ? "on" : null }, h("span.dot"), h("span", { "data-live-label": "" }, Z.state.live ? "ao vivo" : "reconectando")),
        h("div.row", null, seg, h("span.spacer"), h("label.check", null, denied, "Só negações"), pause),
        counter,
        card,
      );
    },
  });

  function eventRow(ev) {
    const details = h("div", { hidden: true });
    const d = ev.dados || {};
    const row = h(
      "div.item.link",
      { tabindex: 0, role: "button", "aria-expanded": "false" },
      h("span.when", null, Z.fmt.time(ev.em)),
      h("span", { class: `sev ${ev.severidade || ""}`, title: Z.sevLabel[ev.severidade] || ev.severidade }),
      h(
        "div.body",
        null,
        h("span.title", null, ev.mensagem),
        h(
          "span.meta",
          null,
          h("span.tag", null, ev.tipo),
          ev.resultado ? Z.badge(ev.resultado, ev.resultado === "negado" ? "danger" : ev.resultado === "permitido" || ev.resultado === "sucesso" ? "good" : "", ev.resultado === "negado" ? "ban" : "check") : null,
          d.politicas && d.politicas.length ? h("span", null, "por ", d.politicas.join(", ")) : null,
          d.microssegundos ? h("span", null, `${d.microssegundos} µs`) : null,
        ),
        details,
      ),
    );
    const toggle = () => {
      if (!details.childElementCount) details.append(Z.json(ev.dados || {}));
      details.hidden = !details.hidden;
      row.setAttribute("aria-expanded", String(!details.hidden));
    };
    row.addEventListener("click", (e) => {
      if (e.target.closest("pre")) return;
      toggle();
    });
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    });
    return row;
  }

  // ---- pessoas --------------------------------------------------------------
  const PEOPLE_FILTERS = [
    ["", "Todas"],
    ["ativo", "Ativas"],
    ["prestador", "Prestadores"],
    ["fora", "Desligadas e afastadas"],
    ["priv", "Com privilégio"],
  ];
  Z.view("pessoas", {
    title: "Pessoas",
    cap: "ver_identidades",
    async render(ctx) {
      if (ctx.params[0]) return personPage(ctx, ctx.params[0]);
      const data = await Z.get("/api/identities");
      ctx.live((ev) => ev.categoria === "jml" || ev.tipo.startsWith("iga.acesso"), 800);
      let text = "";
      let filter = "";
      const listBox = h("div");
      const paint = () => {
        const t = text.toLowerCase();
        const items = data.identidades.filter((i) => {
          if (t && !`${i.nome} ${i.id} ${i.cargo} ${i.departamento_nome}`.toLowerCase().includes(t)) return false;
          if (filter === "ativo") return i.situacao === "ativo";
          if (filter === "prestador") return i.vinculo === "prestador";
          if (filter === "fora") return i.situacao !== "ativo";
          if (filter === "priv") return i.privilegiados > 0;
          return true;
        });
        listBox.replaceChildren(Z.list(items, personRow, "Ninguém com esse filtro.", "users"));
      };
      const search = h("input.input", { type: "search", placeholder: "Buscar por nome, usuário, cargo…", "aria-label": "Buscar pessoas" });
      search.addEventListener("input", () => {
        text = search.value.trim();
        paint();
      });
      const seg = segmented(PEOPLE_FILTERS, filter, (v) => {
        filter = v;
        paint();
      });
      paint();
      return Z.page(
        "Pessoas",
        data.escopo === "todos" ? `${data.identidades.length} identidades da organização, com o acesso efetivo de cada uma.` : "Você é gestor: vê a sua equipe e o acesso de cada pessoa.",
        Z.can("executar_jml") ? h("a.btn.primary", { href: "#/ciclo" }, icon("plus", "sm"), "Admitir pessoa") : null,
        h("div.row", null, h("div.search", null, icon("search"), search), seg),
        listBox,
      );
    },
  });

  function segmented(options, current, onChange) {
    const seg = h(
      "div.seg",
      { role: "group" },
      options.map(([key, label]) => {
        const b = h("button", { type: "button", class: key === current ? "on" : null, "aria-pressed": String(key === current) }, label);
        b.addEventListener("click", () => {
          seg.querySelectorAll("button").forEach((x) => {
            x.classList.toggle("on", x === b);
            x.setAttribute("aria-pressed", String(x === b));
          });
          onChange(key);
        });
        return b;
      }),
    );
    return seg;
  }
  Z.segmented = segmented;

  function personRow(i) {
    const row = h(
      "a.item.link",
      { href: `#/pessoas/${encodeURIComponent(i.id)}` },
      Z.avatar(i.nome),
      h(
        "div.body",
        null,
        h("span.title", null, i.nome, i.protegida ? h("span.faint", null, "  · persona") : null),
        h("span.meta", null, h("span", null, i.cargo), h("span", null, i.departamento_nome), h("span", null, `nível ${i.nivel_acesso}`), h("span.mono", null, i.id)),
      ),
      h(
        "div.side",
        null,
        i.situacao !== "ativo" ? Z.status(i.situacao) : null,
        i.vinculo === "prestador" ? Z.badge("prestador", "warn", "clock") : null,
        i.privilegiados ? Z.badge(`${i.privilegiados} privilegiado${i.privilegiados > 1 ? "s" : ""}`, "serious", "key") : null,
        Z.badge(`${i.direitos} direitos`),
      ),
    );
    return row;
  }

  async function personPage(ctx, id) {
    const d = await Z.get(`/api/identities/${encodeURIComponent(id)}`);
    ctx.live((ev) => ev.tipo !== "authz.decisao" && ev.tipo !== "pam.sessao.io" && ((ev.para || []).includes(id) || JSON.stringify(ev.dados || {}).includes(id)), 600);
    const p = d.identidade;
    const me = Z.state.me.identidade.id;
    const actions = [];
    if (Z.can("executar_jml") && p.situacao !== "desligado" && p.id !== me) {
      actions.push(h("button.btn", { type: "button", onclick: (e) => moverDialog(p, e.currentTarget) }, icon("cycle", "sm"), "Movimentar"));
      actions.push(h("button.btn.danger", { type: "button", onclick: (e) => leaverDialog(p, e.currentTarget) }, icon("logout", "sm"), "Desligar"));
    }
    const canRevoke = Z.can("gerenciar_campanhas");
    const origins = (list, label) =>
      h(
        "div.row.tight",
        null,
        list.map((o) =>
          h(
            "span.row.tight",
            null,
            Z.badge(o.papel && label !== "papel" ? `via ${o.papel}` : o.origem, o.origem === "nascimento" ? "info" : "", o.protegido ? "lock" : null),
            o.expira_em ? h("span.faint", null, `até ${Z.fmt.date(o.expira_em)}`) : null,
            canRevoke && !o.protegido && (label === "papel" || !o.papel)
              ? h(
                  "button.btn.sm.ghost",
                  {
                    type: "button",
                    title: "Revogar esta atribuição",
                    onclick: async (e) => {
                      const btn = e.currentTarget;
                      const motivo = await Z.ask({ title: "Revogar acesso", message: `A atribuição #${o.atribuicao} de ${p.nome} será revogada e as contas sem outro direito serão desativadas.`, confirm: "Revogar", danger: true, input: { label: "Motivo", required: true, min: 3, placeholder: "ex.: não usa mais" } });
                      if (motivo === null) return;
                      await Z.act(btn, async () => {
                        await Z.post(`/api/assignments/${o.atribuicao}/revoke`, { motivo });
                        Z.toast("Acesso revogado.", { kind: "good" });
                        ctx.refresh();
                      });
                    },
                  },
                  icon("x", "sm"),
                  "revogar",
                )
              : null,
          ),
        ),
      );
    return h(
      "div.page",
      null,
      h("a.btn.sm.ghost", { href: "#/pessoas" }, icon("back", "sm"), "Pessoas"),
      h(
        "div.card",
        null,
        h(
          "div.row",
          null,
          Z.avatar(p.nome, "lg"),
          h("div.grow", null, h("h1", null, p.nome), h("p.muted", null, `${p.cargo} · ${p.departamento_nome}`)),
          h("div.row", null, Z.status(p.situacao), p.vinculo === "prestador" ? Z.badge("prestador", "warn", "clock") : null, p.protegida ? Z.badge("persona da demonstração", "info", "lock") : null, actions),
        ),
        h("div.divider"),
        Z.kv([
          ["Usuário", h("span.mono", null, p.id)],
          ["E-mail", p.email],
          ["Gestor", p.gestor_nome ? h("a", { href: `#/pessoas/${encodeURIComponent(p.gestor)}` }, p.gestor_nome) : null],
          ["Nível de acesso", `${p.nivel_acesso} de 4`],
          ["Local", p.local],
          ["Admissão", Z.fmt.date(p.admissao)],
          p.fim_contrato ? ["Fim do contrato", Z.fmt.date(p.fim_contrato)] : null,
          p.desligamento ? ["Desligamento", Z.fmt.date(p.desligamento)] : null,
          p.observacao ? ["Observação", p.observacao] : null,
        ]),
      ),
      h(
        "div.grid.two",
        null,
        h(
          "div.card.flush",
          null,
          h("div.card-head", { class: "pad" }, h("div.grow", null, h("h2", null, "Papéis (RBAC)"), h("p", null, "De onde veio cada papel: nascimento (regra do departamento), pedido aprovado, carga inicial ou ciclo de vida."))),
          d.acesso.papeis.length
            ? h("div.list", null, d.acesso.papeis.map((r) => h("div.item", null, h("div.body", null, h("span.title", null, r.nome, " ", h("span.tag", null, r.id)), origins(r.origens, "papel")))))
            : Z.empty("Nenhum papel."),
        ),
        h(
          "div.card.flush",
          null,
          h("div.card-head", { class: "pad" }, h("div.grow", null, h("h2", null, "Direitos efetivos"), h("p", null, "O que os papéis e as atribuições diretas dão, aplicação por aplicação."))),
          d.acesso.direitos.length
            ? h(
                "div.list",
                null,
                d.acesso.direitos.map((e) =>
                  h(
                    "div.item",
                    null,
                    h(
                      "div.body",
                      null,
                      h("span.title", null, e.nome, " ", h("span.tag", null, e.id)),
                      h("span.meta", null, e.aplicacao_nome, e.privilegiado ? Z.badge("privilegiado", "serious", "key") : null, h("span", null, `risco ${e.risco}`)),
                      origins(e.origens, "direito"),
                    ),
                  ),
                ),
              )
            : Z.empty("Nenhum direito."),
        ),
      ),
      h(
        "div.card.flush",
        null,
        h("div.card-head", { class: "pad" }, h("div.grow", null, h("h2", null, "O Cedar deixaria entrar?"), h("p", null, "Ter o direito (RBAC) não basta: o ABAC e as guardas olham nível de acesso x sensibilidade, departamento, situação e contexto. Simulado em horário comercial, rede corporativa e com MFA."))),
        h(
          "div.list",
          null,
          d.aplicacoes.map((a) =>
            h(
              "div.item",
              null,
              h(
                "div.body",
                null,
                h("span.title", null, a.nome),
                h("span.meta", null, h("span", null, `sensibilidade ${a.sensibilidade}`), h("span", null, a.tem_direito ? "tem o direito" : "sem direito"), h("span", null, a.explicacao)),
              ),
              h("div.side", null, a.permitido ? Z.badge("permitido", "info", "check") : Z.badge(a.tem_direito ? "negado apesar do direito" : "negado", a.tem_direito ? "warn" : "", a.tem_direito ? "alert" : "ban")),
            ),
          ),
        ),
      ),
      h(
        "div.grid.two",
        null,
        h(
          "div.card.flush",
          null,
          h("div.card-head", { class: "pad" }, h("h2", null, "Contas nas aplicações")),
          d.contas.length
            ? h("div.list", null, d.contas.map((c) => h("div.item", null, h("div.body", null, h("span.title", null, c.aplicacao, " ", h("span.tag", null, c.usuario)), h("span.meta", null, h("span", null, `último uso ${Z.fmt.ago(c.ultimo_uso)}`), h("span", null, c.origem))), h("div.side", null, c.dormente ? Z.badge("dormente", "warn", "clock") : null, Z.status(c.situacao)))))
            : Z.empty("Sem contas."),
        ),
        h(
          "div.card.flush",
          null,
          h("div.card-head", { class: "pad" }, h("h2", null, "Últimos eventos")),
          d.eventos.length ? h("div.list", null, d.eventos.slice(0, 12).map((e) => h("div.item", null, h("span.when.faint", null, Z.fmt.dt(e.em)), h("div.body", null, h("span", null, e.mensagem), h("span.meta", null, h("span.tag", null, e.acao)))))) : Z.empty("Sem eventos."),
        ),
      ),
    );
  }
  Z.personRow = personRow;

  let jmlOptions = null;
  async function options() {
    if (!jmlOptions) jmlOptions = await Z.get("/api/jml/options");
    return jmlOptions;
  }
  const select = (items, value, placeholder) =>
    h("select.input", null, placeholder ? h("option", { value: "" }, placeholder) : null, items.map((i) => h("option", { value: i.id, selected: i.id === value }, i.nome)));

  async function moverDialog(p, btn) {
    const opts = await Z.act(btn, options);
    if (!opts) return;
    const dept = select(opts.departamentos, p.departamento);
    const cargo = h("input.input", { value: p.cargo, maxlength: 120 });
    const gestor = select(opts.gestores.filter((g) => g.id !== p.id), p.gestor, "sem gestor");
    const go = h("button.btn.primary", { type: "button" }, "Movimentar");
    const m = Z.modal({
      title: `Movimentar ${p.nome}`,
      body: [
        h("p.muted", null, "Mover de área recalcula os papéis de nascimento: o que a área antiga dava sai, o da nova entra, e o novo gestor recebe uma micro-revisão do que sobrou."),
        h("div.form-grid", null, h("label.field", null, "Departamento", dept), h("label.field", null, "Cargo", cargo), h("label.field.full", null, "Gestor", gestor)),
      ],
      actions: [h("button.btn.ghost", { type: "button", onclick: () => m.close() }, "Cancelar"), go],
    });
    go.addEventListener("click", () =>
      Z.act(go, async () => {
        const r = await Z.post(`/api/jml/${encodeURIComponent(p.id)}/mover`, { departamento: dept.value, cargo: cargo.value, gestor: gestor.value || null });
        m.close();
        Z.toast(`Concedidos: ${r.nascimento.concedidos.join(", ") || "nada"}. Removidos: ${r.nascimento.removidos.join(", ") || "nada"}.`, { kind: "good", title: "Movimentação feita" });
      }),
    );
  }

  async function leaverDialog(p, btn) {
    const motivo = await Z.ask({
      title: `Desligar ${p.nome}?`,
      message: "Revoga sessões web e privilegiadas, encerra elevações, rotaciona segredos retirados, cancela pedidos, revoga todos os acessos, desativa as contas e realoca a equipe. Tudo vai para a trilha de auditoria.",
      confirm: "Desligar agora",
      danger: true,
      input: { label: "Motivo", value: "desligamento", max: 300 },
    });
    if (motivo === null) return;
    await Z.act(btn, async () => {
      const r = await Z.post(`/api/jml/${encodeURIComponent(p.id)}/leaver`, { motivo: motivo || "desligamento" });
      showLeaver(p.nome, r);
    });
  }

  function showLeaver(name, r) {
    Z.modal({
      title: `${name} desligado(a)`,
      body: Z.kv([
        ["Sessões web encerradas", String(r.sessoes_encerradas)],
        ["Sessões privilegiadas encerradas", String(r.sessoes_privilegiadas_encerradas)],
        ["Elevações revogadas", String(r.elevacoes_revogadas)],
        ["Segredos rotacionados", String(r.segredos_rotacionados)],
        ["Pedidos cancelados", String(r.pedidos_cancelados)],
        ["Acessos revogados", r.acessos_revogados.join(", ") || "nenhum"],
        ["Contas desativadas", r.contas_desativadas.join(", ") || "nenhuma"],
        ["Equipe realocada", r.equipe_realocada.join(", ") || "ninguém"],
      ]),
    });
  }

  // ---- ciclo de vida (JML) ------------------------------------------------------
  Z.view("ciclo", {
    title: "Ciclo de vida",
    cap: "executar_jml",
    async render() {
      const [opts, people] = await Promise.all([options(), Z.get("/api/identities")]);
      const active = people.identidades.filter((i) => i.situacao !== "desligado");
      const result = h("div");
      const panels = { admissao: joinerPanel(opts, result), movimentacao: moverPanel(opts, active, result), desligamento: leaverPanel(active, result) };
      const box = h("div", null, panels.admissao);
      const seg = segmented(
        [
          ["admissao", "Admissão (joiner)"],
          ["movimentacao", "Movimentação (mover)"],
          ["desligamento", "Desligamento (leaver)"],
        ],
        "admissao",
        (k) => {
          box.replaceChildren(panels[k]);
          result.replaceChildren();
        },
      );
      return Z.page(
        "Ciclo de vida (JML)",
        "Admissão, movimentação e desligamento orientados pelo RH: os papéis de nascimento saem das regras de cada papel, as contas são provisionadas e desprovisionadas, e tudo fica na trilha.",
        null,
        seg,
        h("div.split-2", null, box, result),
      );
    },
  });

  function joinerPanel(opts, result) {
    const nome = h("input.input", { maxlength: 120, placeholder: "Nome completo" });
    const dept = select(opts.departamentos, "atendimento");
    const cargo = h("input.input", { maxlength: 120, placeholder: "ex.: Analista de Atendimento N1" });
    const gestor = select(opts.gestores, "", "sem gestor");
    const vinculo = h("select.input", null, h("option", { value: "empregado" }, "empregado"), h("option", { value: "prestador" }, "prestador de serviço"));
    const fim = h("input.input", { type: "date" });
    const fimField = h("label.field", { hidden: true }, "Fim do contrato", fim);
    vinculo.addEventListener("change", () => (fimField.hidden = vinculo.value !== "prestador"));
    const nivel = h("select.input", null, [1, 2, 3, 4].map((n) => h("option", { value: n, selected: n === 2 }, `${n}`)));
    const local = h("input.input", { maxlength: 80, placeholder: "ex.: Recife" });
    const login = h("input", { type: "checkbox", checked: true });
    const go = h("button.btn.primary", { type: "submit" }, icon("plus", "sm"), "Admitir");
    return h(
      "form.card.stack",
      {
        onsubmit: (e) => {
          e.preventDefault();
          Z.act(go, async () => {
            const r = await Z.post("/api/jml/joiner", {
              nome: nome.value.trim(),
              departamento: dept.value,
              cargo: cargo.value.trim(),
              gestor: gestor.value || null,
              vinculo: vinculo.value,
              fim_contrato: vinculo.value === "prestador" && fim.value ? fim.value : null,
              nivel_acesso: Number(nivel.value),
              local: local.value.trim(),
              criar_login: login.checked,
            });
            result.replaceChildren(joinerResult(r));
            Z.toast(`${r.identidade} admitido(a) com ${r.nascimento.concedidos.length} papel(éis) de nascimento.`, { kind: "good" });
          });
        },
      },
      h("h2", null, "Admitir pessoa"),
      h("div.form-grid", null, h("label.field.full", null, "Nome", nome), h("label.field", null, "Departamento", dept), h("label.field", null, "Cargo", cargo), h("label.field", null, "Gestor", gestor), h("label.field", null, "Vínculo", vinculo), fimField, h("label.field", null, "Nível de acesso (1 a 4)", nivel), h("label.field", null, "Local", local)),
      h("label.check", null, login, "Criar login no zehut (senha de demonstração + segredo TOTP novo)"),
      h("div.row", null, go),
    );
  }

  function joinerResult(r) {
    const c = r.credenciais;
    return h(
      "div.card.stack",
      null,
      h("div.row", null, Z.badge("admitida", "good", "check"), h("h2", null, r.identidade)),
      Z.kv([
        ["Papéis de nascimento", r.nascimento.concedidos.join(", ") || "nenhum"],
        ["Contas criadas", r.contas.join(", ") || "nenhuma"],
      ]),
      c
        ? h(
            "div.stack",
            null,
            h("div.callout", null, icon("info"), h("div", null, h("p", null, "Abra uma janela anônima e entre como ", h("b.mono", null, c.usuario), " com a senha ", h("b.mono", null, c.senha), ". O código do MFA desta pessoa nova está aqui:"))),
            Z.otpWidget(c.totp),
            h("p.faint.small", null, "O segredo TOTP é gerado no servidor, guardado cifrado (AES-256-GCM) e mostrado só agora."),
          )
        : h("p.muted", null, "Sem login: a identidade existe para governança, mas não entra no console."),
      h("a.btn.sm", { href: `#/pessoas/${encodeURIComponent(r.identidade)}` }, "Ver identidade", icon("chevron", "sm")),
    );
  }

  function moverPanel(opts, people, result) {
    const who = select(people, "", "escolha a pessoa");
    const dept = select(opts.departamentos, "");
    const cargo = h("input.input", { maxlength: 120, placeholder: "novo cargo (opcional)" });
    const gestor = select(opts.gestores, "", "sem gestor");
    const go = h("button.btn.primary", { type: "submit" }, icon("cycle", "sm"), "Movimentar");
    who.addEventListener("change", () => {
      const p = people.find((x) => x.id === who.value);
      if (p) {
        dept.value = p.departamento;
        cargo.value = p.cargo;
        gestor.value = p.gestor || "";
      }
    });
    return h(
      "form.card.stack",
      {
        onsubmit: (e) => {
          e.preventDefault();
          if (!who.value) return Z.toast("escolha a pessoa", { kind: "warn" });
          Z.act(go, async () => {
            const r = await Z.post(`/api/jml/${encodeURIComponent(who.value)}/mover`, { departamento: dept.value, cargo: cargo.value.trim(), gestor: gestor.value || null });
            result.replaceChildren(
              h(
                "div.card.stack",
                null,
                h("div.row", null, Z.badge("movimentada", "good", "check"), h("h2", null, r.identidade)),
                Z.kv([
                  ["Concedidos", r.nascimento.concedidos.join(", ") || "nada"],
                  ["Removidos", r.nascimento.removidos.join(", ") || "nada"],
                  ["Micro-revisão", r.campanha ? h("a", { href: "#/campanhas" }, `campanha #${r.campanha} para o novo gestor`) : "não foi preciso"],
                ]),
              ),
            );
          });
        },
      },
      h("h2", null, "Movimentar pessoa"),
      h("p.muted.small", null, "Tente com rafael.cunha: ele veio do Financeiro e carrega acesso de lá (privilege creep)."),
      h("div.form-grid", null, h("label.field.full", null, "Pessoa", who), h("label.field", null, "Novo departamento", dept), h("label.field", null, "Cargo", cargo), h("label.field.full", null, "Gestor", gestor)),
      h("div.row", null, go),
    );
  }

  function leaverPanel(people, result) {
    const who = select(people, "", "escolha a pessoa");
    const motivo = h("input.input", { maxlength: 300, value: "desligamento" });
    const go = h("button.btn.danger", { type: "submit" }, icon("logout", "sm"), "Desligar");
    return h(
      "form.card.stack",
      {
        onsubmit: (e) => {
          e.preventDefault();
          if (!who.value) return Z.toast("escolha a pessoa", { kind: "warn" });
          Z.act(go, async () => {
            const r = await Z.post(`/api/jml/${encodeURIComponent(who.value)}/leaver`, { motivo: motivo.value.trim() || "desligamento" });
            const name = (people.find((p) => p.id === who.value) || {}).nome || who.value;
            result.replaceChildren(
              h(
                "div.card.stack",
                null,
                h("div.row", null, Z.status("desligado"), h("h2", null, name)),
                Z.kv([
                  ["Sessões web encerradas", String(r.sessoes_encerradas)],
                  ["Sessões privilegiadas", String(r.sessoes_privilegiadas_encerradas)],
                  ["Elevações revogadas", String(r.elevacoes_revogadas)],
                  ["Segredos rotacionados", String(r.segredos_rotacionados)],
                  ["Acessos revogados", r.acessos_revogados.join(", ") || "nenhum"],
                  ["Contas desativadas", r.contas_desativadas.join(", ") || "nenhuma"],
                  ["Equipe realocada", r.equipe_realocada.join(", ") || "ninguém"],
                ]),
              ),
            );
          });
        },
      },
      h("h2", null, "Desligar pessoa"),
      h("p.muted.small", null, "As personas da demonstração são protegidas. Para ver o efeito ao vivo, admita alguém, entre com essa pessoa em outra janela e desligue-a aqui: a outra janela cai na hora."),
      h("div.form-grid", null, h("label.field.full", null, "Pessoa", who), h("label.field.full", null, "Motivo", motivo)),
      h("div.row", null, go),
    );
  }

  // ---- utilitarias ------------------------------------------------------------------
  Z.view("semacesso", {
    title: "Sem acesso",
    render: () =>
      Z.page("Esta tela não é para o seu papel", "O menu só mostra o que o Cedar permite para a sua sessão. Entre com outra persona para ver esta área.", null, h("div.callout.warn", null, icon("lock"), h("p", null, "Negação padrão: sem uma política que permita, o acesso é negado."))),
  });
  Z.view("naoencontrado", {
    title: "Não encontrado",
    render: () => Z.page("Página não encontrada", null, h("a.btn", { href: "#/painel" }, "Ir para o painel")),
  });
})();
