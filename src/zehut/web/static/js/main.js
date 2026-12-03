/* zehut: casca do console (menu, barra superior, barra inferior no celular) e inicializacao. */
(() => {
  "use strict";
  const { h, icon } = Z;

  // O menu mostra so o que a sessao pode fazer (as capacidades vem do Cedar em /api/me).
  const NAV = [
    ["Visão geral", [
      ["painel", "Painel", "gauge", "ver_painel"],
      ["ao-vivo", "Ao vivo", "pulse"],
    ]],
    ["Acesso (IGA)", [
      ["catalogo", "Catálogo", "grid", "ver_catalogo"],
      ["pedidos", "Meus pedidos", "inbox", "solicitar_acesso"],
      ["aprovacoes", "Aprovações", "check-circle", null, "aprovar"],
      ["revisoes", "Revisões", "clipboard", null, "revisar"],
      ["campanhas", "Campanhas", "flag", "gerenciar_campanhas"],
    ]],
    ["Identidades", [
      ["pessoas", "Pessoas", "users", "ver_identidades"],
      ["ciclo", "Ciclo de vida", "cycle", "executar_jml"],
      ["sod", "Segregação (SoD)", "split", "ver_identidades"],
      ["contas", "Contas", "database", "ver_identidades"],
    ]],
    ["Privilegiado (PAM)", [
      ["pam", "Elevações", "key"],
      ["sessoes", "Sessões", "terminal"],
      ["cofre", "Cofre", "lock"],
    ]],
    ["Autorização", [
      ["politicas", "Políticas Cedar", "code"],
      ["simulador", "Simulador", "flask"],
      ["matriz", "Matriz RBAC × ABAC", "table", "ver_identidades"],
    ]],
    ["Auditoria", [["auditoria", "Trilha", "scroll"]]],
  ];
  const TABS = [
    ["painel", "Painel", "gauge"],
    ["aprovacoes", "Tarefas", "check-circle", "tarefas"],
    ["pam", "PAM", "key"],
    ["ao-vivo", "Ao vivo", "pulse"],
  ];
  const counts = { aprovar: 0, revisar: 0, tarefas: 0 };
  let currentName = "";

  const app = () => document.getElementById("app");
  const closeNav = () => app().classList.remove("nav-open");

  function buildNav() {
    const nav = document.getElementById("nav");
    nav.replaceChildren(
      ...NAV.map(([title, links]) => {
        const visible = links.filter(([, , , cap]) => !cap || Z.can(cap));
        if (!visible.length) return "";
        return h(
          "div.nav-group",
          null,
          h("div.nav-group-title", null, title),
          visible.map(([name, label, ico, , badge]) =>
            h(
              "a.nav-link",
              { href: `#/${name}`, dataset: { name }, class: name === currentName ? "active" : null, "aria-current": name === currentName ? "page" : null, onclick: closeNav },
              icon(ico),
              h("span", null, label),
              badge && counts[badge] ? h("span.badge-count", { "aria-label": `${counts[badge]} pendentes` }, String(counts[badge])) : null,
            ),
          ),
        );
      }),
    );
    const meta = Z.state.meta;
    document.getElementById("sidebar-foot").replaceChildren(
      h("p", null, meta ? `${meta.empresa} é fictícia.` : ""),
      h("p", null, h("a", { href: "https://github.com/JulianoVinceCampos/zehut", target: "_blank", rel: "noopener" }, "código-fonte"), meta ? ` · v${meta.versao}` : ""),
    );
    const tabbar = document.getElementById("tabbar");
    tabbar.replaceChildren(
      ...TABS.filter(([name]) => name !== "painel" || Z.can("ver_painel")).map(([name, label, ico, badge]) =>
        h(
          "a",
          { href: `#/${name}`, class: name === currentName ? "on" : null, "aria-current": name === currentName ? "page" : null },
          icon(ico),
          label,
          badge && counts[badge] ? h("span.badge-count", null, String(counts[badge])) : null,
        ),
      ),
      h("button", { type: "button", onclick: () => app().classList.add("nav-open"), "aria-label": "Abrir o menu completo" }, icon("menu"), "Menu"),
    );
  }

  function buildTopbar() {
    const me = Z.state.me;
    const bar = document.getElementById("topbar");
    if (!me) return bar.replaceChildren();
    const def = Z.views[currentName];
    const s = me.sessao;
    const mfa = h(
      `button.chip-btn.${s.mfa ? "ok" : "warn"}`,
      { type: "button", "data-tour": "mfa", title: s.mfa ? "MFA validado nesta sessão" : "Validar o segundo fator", onclick: () => (s.mfa ? null : Z.mfaPrompt()) },
      icon("shield", "sm"),
      h("span.hide-sm", null, s.mfa ? "MFA ok" : "Validar MFA"),
    );
    const risk = me.risco.pontos;
    bar.replaceChildren(
      h("button.icon-btn.menu-btn", { type: "button", "aria-label": "Abrir o menu", onclick: () => app().classList.add("nav-open") }, icon("menu")),
      h("span.page-title", null, (def && def.title) || "zehut"),
      h("span.spacer"),
      h("span.live.hide-sm", { "data-live": "", "data-tour": "ao-vivo", class: Z.state.live ? "on" : null }, h("span.dot"), h("span", { "data-live-label": "" }, Z.state.live ? "ao vivo" : "reconectando")),
      h("span.live", { "data-live": "", "data-tour": "ao-vivo", class: `${Z.state.live ? "on" : ""} show-sm`, title: "conexão ao vivo" }, h("span.dot")),
      h("span.chip-btn.hide-sm", { "data-tour": "risco", title: me.risco.fatores.map((f) => `${f.fator} +${f.pontos}`).join(", ") || "sem fatores" }, icon(risk >= 50 ? "alert" : "gauge", "sm"), `risco ${risk}`),
      mfa,
      Z.guide ? h("button.icon-btn.help-btn", { type: "button", "data-tour": "ajuda", "aria-label": "Ajuda: tour desta tela", title: "Ajuda: tour desta tela", onclick: () => Z.guide.tour() }, icon("help")) : null,
      h("button.avatar-btn", { type: "button", "data-tour": "conta", "aria-label": "Menu da conta", "aria-haspopup": "menu", onclick: (e) => userMenu(e.currentTarget) }, Z.avatar(me.identidade.nome)),
    );
  }

  function userMenu(anchor) {
    const old = document.querySelector(".menu");
    if (old) return old.remove();
    const me = Z.state.me;
    const items = [];
    if (Z.can("restaurar_demo")) {
      items.push(
        h(
          "button.menu-item",
          {
            type: "button",
            onclick: async () => {
              menu.remove();
              const ok = await Z.ask({ title: "Restaurar a demonstração?", message: "Relê docker/ (pessoas, papéis, políticas, alvos) e apaga o que os visitantes fizeram. As sessões das personas continuam abertas.", confirm: "Restaurar", danger: true });
              if (ok === null) return;
              await Z.act(null, async () => {
                const r = await Z.post("/api/admin/reset");
                Z.toast(`${r.identidades} identidades, ${r.papeis} papéis e ${r.atribuicoes} atribuições recarregadas.`, { kind: "good", title: "Demonstração restaurada" });
                Z.render();
              });
            },
          },
          icon("refresh"),
          "Restaurar demonstração",
        ),
      );
    }
    items.push(
      h(
        "button.menu-item",
        {
          type: "button",
          onclick: async () => {
            menu.remove();
            await Z.post("/api/auth/logout").catch(() => {});
            if (Z.guide) Z.guide.hide();
            Z.stream.stop();
            Z.state.me = null;
            Z.go("#/entrar");
          },
        },
        icon("logout"),
        "Sair",
      ),
    );
    const menu = h(
      "div.menu",
      { role: "menu" },
      h(
        "div.menu-head",
        null,
        h("div.row", null, Z.avatar(me.identidade.nome), h("div", null, h("b", null, me.identidade.nome), h("p.faint", null, me.identidade.cargo))),
        h("div.row.tight", null, me.papeis.map((p) => h("span.tag", null, p))),
        h("p.faint", null, `${me.sessao.dispositivo} · rede ${me.sessao.rede} · expira ${Z.fmt.dt(me.sessao.expira_em)}`),
      ),
      items,
    );
    document.body.append(menu);
    const r = anchor.getBoundingClientRect();
    menu.style.top = `${r.bottom + 8}px`;
    menu.style.right = `${Math.max(8, window.innerWidth - r.right)}px`;
    setTimeout(() => {
      const away = (e) => {
        if (!menu.contains(e.target)) {
          menu.remove();
          document.removeEventListener("pointerdown", away);
        }
      };
      document.addEventListener("pointerdown", away);
    });
  }

  let countsTimer = null;
  async function refreshCounts() {
    if (!Z.state.me || !Z.can("ver_painel")) return;
    try {
      const d = await Z.get("/api/dashboard");
      const t = d.minhas_tarefas;
      counts.aprovar = t.aprovacoes + t.elevacoes;
      counts.revisar = t.revisoes;
      counts.tarefas = counts.aprovar;
      buildNav();
    } catch (_) {
      /* o contador e um extra: falhar aqui nao atrapalha a tela */
    }
  }
  const scheduleCounts = () => {
    clearTimeout(countsTimer);
    countsTimer = setTimeout(refreshCounts, 700);
  };

  Z.onRoute = (name) => {
    currentName = name;
    closeNav();
    const loggedIn = Boolean(Z.state.me);
    app().classList.toggle("logged-out", !loggedIn);
    app().classList.remove("booting");
    if (loggedIn) {
      buildNav();
      buildTopbar();
    }
  };
  Z.onMe = () => {
    buildNav();
    buildTopbar();
    scheduleCounts();
  };
  Z.onEvent((ev) => {
    const me = Z.state.me;
    if (!me) return;
    if (ev.tipo.startsWith("iga.") || ev.tipo.startsWith("pam.elevacao") || ev.tipo === "demo.restaurada") scheduleCounts();
    if (ev.tipo === "auth.mfa" && ev.ator === me.identidade.id) Z.refreshMe().catch(() => {});
  });

  document.getElementById("scrim").addEventListener("click", closeNav);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeNav();
      const menu = document.querySelector(".menu");
      if (menu) menu.remove();
    }
  });
  window.addEventListener("hashchange", () => Z.render());

  async function boot() {
    try {
      Z.state.meta = await Z.get("/api/meta");
    } catch (err) {
      document.getElementById("main").replaceChildren(Z.errorPage(err));
      return;
    }
    try {
      await Z.refreshMe();
      Z.stream.start();
    } catch (_) {
      Z.state.me = null;
    }
    await Z.render();
  }
  boot();

  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }
})();
