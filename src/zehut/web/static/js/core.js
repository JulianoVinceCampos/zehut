/* zehut: nucleo do console.
   - DOM montado so com createElement/textContent (nada de innerHTML com dado do servidor);
   - cliente da API com o cabecalho anti-CSRF e pedido de MFA sob demanda;
   - TOTP (RFC 6238) em JS puro, para as personas publicas da demonstracao;
   - feed ao vivo por SSE e um roteador por hash. */
(() => {
  "use strict";

  const Z = (window.Z = {
    views: {},
    state: { me: null, meta: null, events: [], seen: new Set(), live: false, prefill: null },
  });

  // ---- DOM ----------------------------------------------------------------
  function append(el, kids) {
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false || kid === "") continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  function h(tag, props, ...kids) {
    if (props !== null && props !== undefined && (typeof props !== "object" || props instanceof Node || Array.isArray(props))) {
      kids.unshift(props);
      props = null;
    }
    const [name, ...classes] = tag.split(".");
    const el = document.createElement(name || "div");
    if (classes.length) el.className = classes.join(" ");
    if (props) {
      for (const [key, value] of Object.entries(props)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === "class") el.className = [el.className, value].filter(Boolean).join(" ");
        else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
        else if (key === "dataset") Object.assign(el.dataset, value);
        else if (key === "value") el.value = value;
        else if (key === "checked" || key === "disabled" || key === "selected" || key === "hidden") el[key] = Boolean(value);
        else el.setAttribute(key, value === true ? "" : String(value));
      }
    }
    return append(el, kids);
  }
  Z.h = h;
  Z.append = (el, ...kids) => append(el, kids);

  const SVG = "http://www.w3.org/2000/svg";
  Z.svg = (tag, attrs, ...kids) => {
    const el = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) el.setAttribute(k, String(v));
    return append(el, kids);
  };
  Z.icon = (name, extra = "") => {
    const el = Z.svg("svg", { class: `ico ${extra}`.trim(), "aria-hidden": "true", focusable: "false" });
    el.append(Z.svg("use", { href: `#i-${name}` }));
    return el;
  };
  Z.logo = () => {
    const el = Z.svg("svg", { class: "logo", "aria-hidden": "true", focusable: "false" });
    el.append(Z.svg("use", { href: "#i-logo" }));
    return el;
  };
  Z.initials = (name) =>
    String(name || "?")
      .split(/[\s.]+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0].toUpperCase())
      .join("");
  Z.avatar = (name, cls = "") => h(`span.avatar${cls ? "." + cls : ""}`, { "aria-hidden": "true" }, Z.initials(name));

  // ---- formatacao ---------------------------------------------------------
  const zone = () => (Z.state.meta && Z.state.meta.fuso) || "America/Sao_Paulo";
  const fmtCache = {};
  function dtf(key, opts) {
    const k = key + zone();
    if (!fmtCache[k]) fmtCache[k] = new Intl.DateTimeFormat("pt-BR", { timeZone: zone(), ...opts });
    return fmtCache[k];
  }
  const asDate = (iso) => (iso ? new Date(iso) : null);
  Z.fmt = {
    dt(iso) {
      const d = asDate(iso);
      return d ? dtf("dt", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }).format(d) : "—";
    },
    date(iso) {
      if (!iso) return "—";
      const d = asDate(iso.length === 10 ? iso + "T12:00:00Z" : iso);
      return d ? dtf("date", { day: "2-digit", month: "2-digit", year: "numeric" }).format(d) : "—";
    },
    time(iso) {
      const d = asDate(iso);
      return d ? dtf("time", { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(d) : "—";
    },
    ago(iso) {
      const d = asDate(iso);
      if (!d) return "—";
      const s = Math.round((Date.now() - d.getTime()) / 1000);
      if (s < 45) return "agora";
      if (s < 3600) return `há ${Math.round(s / 60)} min`;
      if (s < 86400) return `há ${Math.round(s / 3600)} h`;
      return `há ${Math.round(s / 86400)} d`;
    },
    dur(sec) {
      sec = Math.max(0, Math.round(sec));
      const hh = Math.floor(sec / 3600);
      const mm = Math.floor((sec % 3600) / 60);
      const ss = sec % 60;
      if (hh) return `${hh} h ${String(mm).padStart(2, "0")} min`;
      return `${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
    },
    num(n) {
      return new Intl.NumberFormat("pt-BR").format(n || 0);
    },
  };

  const STATUS = {
    ativo: ["good", "check"], ativa: ["good", "check"], aprovado: ["good", "check"], aprovada: ["good", "check"],
    pendente: ["info", "clock"], aguardando: ["info", "clock"], aberta: ["info", "clock"],
    negado: ["danger", "ban"], negada: ["danger", "ban"], terminada: ["danger", "ban"], desligado: ["danger", "ban"],
    revogado: ["warn", "x"], revogada: ["warn", "x"], cancelado: ["", "x"], cancelada: ["", "x"],
    expirado: ["", "clock"], expirada: ["", "clock"], encerrada: ["", "check"], desativada: ["", "x"],
    afastado: ["warn", "clock"], pulado: ["", "chevron"], manter: ["good", "check"], revogar: ["warn", "x"],
  };
  Z.status = (value) => {
    const [kind, ico] = STATUS[value] || ["", "info"];
    return h(`span.badge${kind ? "." + kind : ""}`, null, Z.icon(ico), value);
  };
  Z.badge = (text, kind = "", ico = null) => h(`span.badge${kind ? "." + kind : ""}`, null, ico ? Z.icon(ico) : null, text);
  Z.env = (env) => (env === "producao" ? Z.badge("produção", "danger", "alert") : Z.badge(env === "homologacao" ? "homologação" : env, "info"));
  Z.risk = (points) => {
    const kind = points >= 80 ? "danger" : points >= 50 ? "serious" : points >= 25 ? "warn" : "good";
    return Z.badge(`risco ${points}`, kind, kind === "good" ? "shield" : "alert");
  };
  Z.sevLabel = { info: "informativo", aviso: "aviso", alto: "alto", critico: "crítico" };

  // ---- avisos ------------------------------------------------------------
  const TOAST_ICON = { info: "info", good: "check", warn: "alert", danger: "ban" };
  Z.toast = (message, opts = {}) => {
    const { kind = "info", title = null, timeout = 6000, action = null } = opts;
    const box = document.getElementById("toasts");
    const el = h(
      `div.toast.${kind}`,
      { role: kind === "danger" ? "alert" : "status" },
      Z.icon(TOAST_ICON[kind] || "info"),
      h("div.body", null, title ? h("b", null, title) : null, h("span.muted", null, message), action),
      h("button.icon-btn", { "aria-label": "Fechar aviso", onclick: () => el.remove() }, Z.icon("x", "sm")),
    );
    box.append(el);
    while (box.children.length > 4) box.firstElementChild.remove();
    if (timeout) setTimeout(() => el.remove(), timeout);
    return el;
  };

  Z.fail = (err) => {
    if (!err) return;
    if (err.handled) return; // a sessao caiu: o fluxo de login ja avisou
    const decision = err.data && err.data.decisao;
    const lines = [err.message || "algo deu errado"];
    if (err.data && Array.isArray(err.data.erros) && err.data.erros.length) lines.push(err.data.erros.slice(0, 4).join("; "));
    let action = null;
    if (decision) {
      const ids = (decision.politicas || []).map((p) => p.id).join(", ");
      if (ids) lines.push(`Cedar: ${ids}`);
      action = h(
        "button.btn.sm.ghost",
        {
          onclick: () => {
            Z.state.prefill = decision;
            Z.go("#/simulador");
          },
        },
        Z.icon("flask", "sm"),
        "Abrir no simulador",
      );
    }
    Z.toast(lines.join(" · "), {
      kind: err.status === 403 || err.status === 409 ? "warn" : "danger",
      title: err.status === 403 ? "Acesso negado" : err.status === 409 ? "Não foi possível" : err.status === 401 ? "Não autenticado" : "Erro",
      timeout: decision ? 12000 : 8000,
      action,
    });
  };

  // ---- modal --------------------------------------------------------------
  Z.modal = ({ title, body, actions = [], wide = false, onClose = null }) => {
    const dlg = h(
      `dialog.modal${wide ? ".wide" : ""}`,
      { "aria-label": title },
      h(
        "div.modal-card",
        null,
        h("header.modal-head", null, h("h2", null, title), h("button.icon-btn", { type: "button", "aria-label": "Fechar", onclick: () => dlg.close() }, Z.icon("x"))),
        h("div.modal-body", null, body),
        actions.length ? h("footer.modal-foot", null, actions) : null,
      ),
    );
    document.body.append(dlg);
    dlg.addEventListener("close", () => {
      dlg.remove();
      if (onClose) onClose();
    });
    dlg.showModal();
    return { el: dlg, close: () => dlg.close() };
  };

  /** Confirmacao com campo de texto opcional. Resolve com o texto (ou "") ou null se cancelar. */
  Z.ask = ({ title, message, confirm = "Confirmar", danger = false, input = null }) =>
    new Promise((resolve) => {
      let done = false;
      const field = input
        ? h(input.multiline ? "textarea.input" : "input.input", {
            placeholder: input.placeholder || "",
            value: input.value || "",
            maxlength: input.max || 500,
            "aria-label": input.label || title,
          })
        : null;
      const ok = h(`button.btn.${danger ? "danger" : "primary"}`, { type: "button" }, confirm);
      const m = Z.modal({
        title,
        body: [message ? h("p.muted", null, message) : null, field ? h("label.field", null, input.label || "", field) : null],
        actions: [h("button.btn.ghost", { type: "button", onclick: () => m.close() }, "Cancelar"), ok],
        onClose: () => {
          if (!done) resolve(null);
        },
      });
      ok.addEventListener("click", () => {
        const value = field ? field.value.trim() : "";
        if (input && input.required && value.length < (input.min || 1)) {
          field.focus();
          Z.toast(input.requiredMessage || "preencha o campo", { kind: "warn" });
          return;
        }
        done = true;
        m.close();
        resolve(value);
      });
      if (field) setTimeout(() => field.focus(), 30);
    });

  // ---- API ------------------------------------------------------------------
  async function api(method, path, body, opts = {}) {
    const headers = { "X-Requested-With": "zehut", Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let res;
    try {
      res = await fetch(path, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (_) {
      const err = new Error("sem conexão com o servidor");
      err.status = 0;
      throw err;
    }
    const type = res.headers.get("content-type") || "";
    const data = type.includes("json") ? await res.json().catch(() => null) : await res.text();
    if (res.ok) return data;
    const err = new Error((data && data.erro) || `erro ${res.status}`);
    err.status = res.status;
    err.data = data && typeof data === "object" ? data : null;
    if (res.status === 401 && !opts.allow401) {
      err.handled = true;
      Z.sessionEnded("Sua sessão terminou. Entre de novo.");
    }
    if (res.status === 403 && err.data && err.data.mfa_necessario && !opts.retried) {
      const ok = await Z.mfaPrompt(err.message);
      if (ok) return api(method, path, body, { ...opts, retried: true });
      err.message = "a ação precisa de MFA validado nesta sessão";
    }
    throw err;
  }
  Z.api = api;
  Z.get = (path) => api("GET", path);
  Z.post = (path, body = {}, opts) => api("POST", path, body, opts);
  Z.put = (path, body = {}) => api("PUT", path, body);
  Z.qs = (params) =>
    Object.entries(params)
      .filter(([, v]) => v !== undefined && v !== null && v !== "")
      .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
      .join("&");

  /** Executa uma acao de botao: desabilita, mostra carregando e trata o erro. */
  Z.act = async (btn, fn) => {
    if (btn) {
      btn.disabled = true;
      btn.classList.add("busy");
    }
    try {
      return await fn();
    } catch (err) {
      Z.fail(err);
      return undefined;
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.classList.remove("busy");
      }
    }
  };

  // ---- TOTP (RFC 6238, SHA-1) ----------------------------------------------
  function sha1(bytes) {
    const total = Math.ceil((bytes.length + 9) / 64) * 64;
    const buf = new Uint8Array(total);
    buf.set(bytes);
    buf[bytes.length] = 0x80;
    const view = new DataView(buf.buffer);
    const bits = bytes.length * 8;
    view.setUint32(total - 8, Math.floor(bits / 0x100000000));
    view.setUint32(total - 4, bits >>> 0);
    let h0 = 0x67452301, h1 = 0xefcdab89, h2 = 0x98badcfe, h3 = 0x10325476, h4 = 0xc3d2e1f0;
    const w = new Uint32Array(80);
    for (let off = 0; off < total; off += 64) {
      for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
      for (let i = 16; i < 80; i++) {
        const x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16];
        w[i] = (x << 1) | (x >>> 31);
      }
      let a = h0, b = h1, c = h2, d = h3, e = h4;
      for (let i = 0; i < 80; i++) {
        let f, k;
        if (i < 20) { f = (b & c) | (~b & d); k = 0x5a827999; }
        else if (i < 40) { f = b ^ c ^ d; k = 0x6ed9eba1; }
        else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8f1bbcdc; }
        else { f = b ^ c ^ d; k = 0xca62c1d6; }
        const t = (((a << 5) | (a >>> 27)) + f + e + k + w[i]) >>> 0;
        e = d; d = c; c = ((b << 30) | (b >>> 2)) >>> 0; b = a; a = t;
      }
      h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0; h4 = (h4 + e) >>> 0;
    }
    const out = new Uint8Array(20);
    const ov = new DataView(out.buffer);
    [h0, h1, h2, h3, h4].forEach((v, i) => ov.setUint32(i * 4, v));
    return out;
  }
  function hmacSha1(key, msg) {
    let k = key.length > 64 ? sha1(key) : key;
    const pad = new Uint8Array(64);
    pad.set(k);
    const inner = new Uint8Array(64 + msg.length);
    const outer = new Uint8Array(64 + 20);
    for (let i = 0; i < 64; i++) {
      inner[i] = pad[i] ^ 0x36;
      outer[i] = pad[i] ^ 0x5c;
    }
    inner.set(msg, 64);
    outer.set(sha1(inner), 64);
    return sha1(outer);
  }
  function base32(secret) {
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    const clean = String(secret).toUpperCase().replace(/[^A-Z2-7]/g, "");
    const out = [];
    let bits = 0, value = 0;
    for (const ch of clean) {
      value = (value << 5) | alphabet.indexOf(ch);
      bits += 5;
      if (bits >= 8) {
        out.push((value >>> (bits - 8)) & 0xff);
        bits -= 8;
      }
    }
    return new Uint8Array(out);
  }
  Z.totp = (secret, offset = 0, now = Date.now()) => {
    const step = Math.floor(now / 1000 / 30) + offset;
    const msg = new Uint8Array(8);
    const view = new DataView(msg.buffer);
    view.setUint32(0, Math.floor(step / 0x100000000));
    view.setUint32(4, step >>> 0);
    const mac = hmacSha1(base32(secret), msg);
    const o = mac[19] & 0x0f;
    const bin = ((mac[o] & 0x7f) << 24) | (mac[o + 1] << 16) | (mac[o + 2] << 8) | mac[o + 3];
    return { code: String(bin % 1000000).padStart(6, "0"), remaining: 30 - (Math.floor(now / 1000) % 30) };
  };
  Z.personaSecret = (username) => {
    const meta = Z.state.meta;
    const p = meta && meta.personas.find((x) => x.usuario === username);
    return p ? p.totp_demo : null;
  };

  /** Mostra um codigo TOTP que se renova sozinho (anel com o tempo restante). */
  Z.otpWidget = (secret, onUse) => {
    const codeEl = h("span.otp", null, "------");
    const arc = Z.svg("circle", { class: "arc", cx: 17, cy: 17, r: 14, "stroke-dasharray": "88 88" });
    const ring = Z.svg("svg", { class: "otp-ring", viewBox: "0 0 34 34", "aria-hidden": "true" }, Z.svg("circle", { class: "track", cx: 17, cy: 17, r: 14 }), arc);
    const left = h("span.faint", null, "");
    const box = h("div.otp-box", null, ring, h("div.stack.tight", null, codeEl, left), onUse ? h("span.spacer") : null, onUse ? h("button.btn.sm", { type: "button", onclick: () => onUse(Z.totp(secret).code) }, "Usar este código") : null);
    const tick = () => {
      if (!box.isConnected && box.dataset.started) return clearInterval(timer);
      box.dataset.started = "1";
      const { code, remaining } = Z.totp(secret);
      codeEl.textContent = `${code.slice(0, 3)} ${code.slice(3)}`;
      left.textContent = `renova em ${remaining} s`;
      arc.setAttribute("stroke-dashoffset", String(88 - (88 * remaining) / 30));
    };
    const timer = setInterval(tick, 1000);
    tick();
    return box;
  };

  // ---- MFA sob demanda ----------------------------------------------------
  let mfaOpen = null;
  Z.mfaPrompt = (reason) => {
    if (mfaOpen) return mfaOpen;
    mfaOpen = new Promise((resolve) => {
      let done = false;
      const me = Z.state.me;
      const user = me ? me.identidade.id : "";
      const secret = Z.personaSecret(user);
      const input = h("input.input.mono", { inputmode: "numeric", autocomplete: "one-time-code", maxlength: 8, placeholder: "000000", "aria-label": "Código de 6 dígitos" });
      const submit = h("button.btn.primary", { type: "button" }, Z.icon("shield", "sm"), "Validar");
      const send = async (code, retryNext = true) => {
        const value = (code || input.value).replace(/\s+/g, "");
        if (!/^\d{6,8}$/.test(value)) {
          Z.toast("digite os 6 dígitos do código", { kind: "warn" });
          return;
        }
        await Z.act(submit, async () => {
          try {
            await Z.post("/api/auth/mfa", { codigo: value });
          } catch (err) {
            // outra pessoa pode ter usado o mesmo codigo da persona publica neste intervalo
            if (secret && retryNext && err.status === 400 && /usado/.test(err.message)) {
              return send(Z.totp(secret, 1).code, false);
            }
            throw err;
          }
          done = true;
          m.close();
          Z.toast("MFA validado nesta sessão por 8 horas.", { kind: "good", title: "Segundo fator ok" });
          await Z.refreshMe();
          resolve(true);
        });
      };
      submit.addEventListener("click", () => send());
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") send();
      });
      const body = [
        h("p", null, reason ? `${reason}. ` : "", "Informe o código do seu aplicativo autenticador (TOTP, RFC 6238)."),
        secret
          ? h(
              "div.stack",
              null,
              h("p.faint", null, "Na demonstração o segredo das personas é público, então o código atual aparece aqui. Numa empresa ele só existiria no celular da pessoa."),
              Z.otpWidget(secret, (code) => {
                input.value = code;
                send(code);
              }),
              h(
                "details.more",
                null,
                h("summary", null, "Prefere usar um app autenticador de verdade? Escaneie o QR."),
                h("div.row", null, h("div.qr", null, h("img", { src: `/api/meta/totp/${encodeURIComponent(user)}.svg`, alt: "QR code do segredo TOTP da persona" })), h("p.faint.small", null, "Google Authenticator, Microsoft Authenticator, 1Password e afins leem este QR. O código gerado lá é o mesmo daqui.")),
              ),
            )
          : null,
        h("label.field", null, "Código", input),
      ];
      const m = Z.modal({
        title: "Validar MFA",
        body,
        actions: [h("button.btn.ghost", { type: "button", onclick: () => m.close() }, "Agora não"), submit],
        onClose: () => {
          mfaOpen = null;
          if (!done) resolve(false);
        },
      });
      setTimeout(() => input.focus(), 30);
    });
    return mfaOpen;
  };

  // ---- sessao -------------------------------------------------------------
  Z.can = (cap) => Boolean(Z.state.me && Z.state.me.pode && Z.state.me.pode[cap]);
  Z.refreshMe = async () => {
    Z.state.me = await api("GET", "/api/me", undefined, { allow401: true });
    if (Z.onMe) Z.onMe(Z.state.me);
    return Z.state.me;
  };
  let ending = false;
  Z.sessionEnded = (message) => {
    if (ending || !Z.state.me) return;
    ending = true;
    Z.stream.stop();
    Z.state.me = null;
    Z.toast(message, { kind: "warn", title: "Sessão encerrada", timeout: 9000 });
    Z.go("#/entrar");
    setTimeout(() => {
      ending = false;
    }, 500);
  };

  // ---- tempo real (SSE) -----------------------------------------------------
  const listeners = new Set();
  Z.stream = {
    es: null,
    start() {
      this.stop();
      const es = new EventSource("/api/stream");
      this.es = es;
      this.startedAt = Date.now();
      es.onopen = () => setLive(true);
      es.onerror = () => {
        setLive(false);
        // se a sessao caiu, o EventSource ficaria tentando para sempre
        api("GET", "/api/me", undefined, { allow401: true }).catch((err) => {
          if (err.status === 401) Z.sessionEnded("Sua sessão terminou. Entre de novo.");
        });
      };
      es.onmessage = (msg) => {
        let ev;
        try {
          ev = JSON.parse(msg.data);
        } catch (_) {
          return;
        }
        if (ev.id && Z.state.seen.has(ev.id)) return;
        if (ev.id) Z.state.seen.add(ev.id);
        handle(ev);
      };
    },
    stop() {
      if (this.es) this.es.close();
      this.es = null;
      setLive(false);
    },
  };
  function setLive(on) {
    Z.state.live = on;
    document.querySelectorAll("[data-live]").forEach((el) => el.classList.toggle("on", on));
    document.querySelectorAll("[data-live-label]").forEach((el) => (el.textContent = on ? "ao vivo" : "reconectando"));
  }
  Z.onEvent = (fn) => {
    listeners.add(fn);
    return () => listeners.delete(fn);
  };
  function handle(ev) {
    const me = Z.state.me;
    const myId = me && me.identidade.id;
    if (ev.tipo === "auth.sessao.revogada" && (ev.para || []).includes(myId)) {
      Z.sessionEnded((ev.dados && ev.dados.motivo) === "desligamento" ? "Sua identidade foi desligada e as sessões revogadas." : "Sua sessão foi revogada pelo servidor.");
      return;
    }
    Z.state.events.push(ev);
    if (Z.state.events.length > 400) Z.state.events.splice(0, Z.state.events.length - 400);
    for (const fn of listeners) {
      try {
        fn(ev);
      } catch (err) {
        console.error(err);
      }
    }
    // o servidor reenvia os ultimos eventos ao conectar: eles entram no feed, mas sem aviso
    const fresh = !ev.em || new Date(ev.em).getTime() >= (Z.stream.startedAt || 0) - 3000;
    if (!fresh) return;
    if (ev.tipo === "demo.restaurada") {
      Z.toast("Os dados da demonstração voltaram ao padrão do repositório.", { kind: "info", title: "Demonstração restaurada" });
      Z.refreshMe().catch(() => {});
    } else if (myId && (ev.para || []).includes(myId) && ev.ator !== myId && ev.tipo !== "pam.sessao.io") {
      const kind = ev.severidade === "critico" || ev.resultado === "negado" ? "warn" : ev.resultado === "sucesso" ? "good" : "info";
      Z.toast(ev.mensagem, { kind, title: "Para você" });
    }
  }

  // ---- roteador -------------------------------------------------------------
  Z.view = (name, def) => {
    Z.views[name] = def;
  };
  Z.go = (hash) => {
    if (location.hash === hash) Z.render();
    else location.hash = hash;
  };
  let current = null;
  Z.render = async () => {
    const raw = location.hash.replace(/^#\/?/, "");
    const [path, query = ""] = raw.split("?");
    const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
    const name = parts[0] || (Z.state.me ? "painel" : "entrar");
    const params = parts.slice(1);
    const q = Object.fromEntries(new URLSearchParams(query));
    if (current) current.leave();
    const main = document.getElementById("main");
    let def = Z.views[name];
    if (!Z.state.me && !(def && def.public)) {
      def = Z.views.entrar;
    } else if (Z.state.me && name === "entrar") {
      return Z.go("#/painel");
    }
    if (!def) def = Z.views.naoencontrado;
    if (def.cap && !Z.can(def.cap)) def = Z.views.semacesso;
    const ctx = makeCtx(def, params, q, main);
    current = ctx;
    if (Z.onRoute) Z.onRoute(name, def);
    await ctx.refresh(true);
    if (current !== ctx) return; // a pessoa ja navegou para outra tela
    for (const fn of renderHooks) {
      try {
        fn({ name: def === Z.views[name] ? name : Object.keys(Z.views).find((k) => Z.views[k] === def), params, ctx });
      } catch (err) {
        console.error(err);
      }
    }
  };
  /** Avisa quem precisa saber que uma tela acabou de ser desenhada (o guia, por exemplo). */
  const renderHooks = new Set();
  Z.onRender = (fn) => {
    renderHooks.add(fn);
    return () => renderHooks.delete(fn);
  };

  function makeCtx(def, params, q, main) {
    const cleanups = [];
    let timer = null;
    let pendingBanner = null;
    let left = false;
    const ctx = {
      params,
      q,
      def,
      get alive() {
        return !left;
      },
      onLeave(fn) {
        cleanups.push(fn);
      },
      every(ms, fn) {
        const id = setInterval(() => {
          if (!left) fn();
        }, ms);
        cleanups.push(() => clearInterval(id));
      },
      leave() {
        left = true;
        clearTimeout(timer);
        cleanups.splice(0).forEach((fn) => {
          try {
            fn();
          } catch (_) {
            /* nada */
          }
        });
      },
      async refresh(first = false) {
        if (left) return;
        const y = window.scrollY;
        let node;
        try {
          node = await def.render(ctx);
        } catch (err) {
          if (err && err.handled) return;
          node = Z.errorPage(err);
        }
        if (left) return;
        pendingBanner = null;
        main.replaceChildren(node);
        if (first) {
          window.scrollTo(0, 0);
          document.title = `${def.title || "zehut"} · zehut`;
        } else window.scrollTo(0, y);
      },
      /** Rerenderiza quando chega um evento que interessa, sem atropelar quem esta digitando. */
      live(match, delay = 500) {
        const off = Z.onEvent((ev) => {
          if (left || !match(ev)) return;
          clearTimeout(timer);
          timer = setTimeout(() => {
            const active = document.activeElement;
            const typing = active && main.contains(active) && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName);
            const modal = document.querySelector("dialog.modal[open]");
            if (typing || modal) {
              if (!pendingBanner) {
                pendingBanner = h(
                  "button.btn.sm.primary.banner-update",
                  {
                    onclick: () => ctx.refresh(),
                  },
                  Z.icon("refresh", "sm"),
                  "Há novidades: atualizar",
                );
                const page = main.querySelector(".page");
                if (page) page.prepend(pendingBanner);
              }
              return;
            }
            ctx.refresh();
          }, delay);
        });
        cleanups.push(off);
      },
    };
    return ctx;
  }

  Z.page = (title, subtitle, actions, ...content) =>
    h("div.page", null, h("div.page-head", null, h("div.grow", null, h("h1", null, title), subtitle ? h("p", null, subtitle) : null), actions ? h("div.row", null, actions) : null), content);

  Z.empty = (text, icon = "inbox") => h("div.empty", null, Z.icon(icon), h("p", null, text));

  Z.errorPage = (err) =>
    Z.page(
      "Não deu para carregar",
      null,
      null,
      h("div.callout.danger", null, Z.icon("alert"), h("div", null, h("p", null, (err && err.message) || "erro inesperado"), err && err.data && err.data.decisao ? h("p.faint", null, err.data.decisao.explicacao) : null)),
    );

  Z.kv = (pairs) =>
    h(
      "dl.kv",
      null,
      pairs.filter(Boolean).map(([k, v]) => [h("dt", null, k), h("dd", null, v === null || v === undefined || v === "" ? "—" : v)]),
    );

  Z.json = (data) => h("pre.json", null, JSON.stringify(data, null, 2));

  /** Lista em cartao; cada item vem de render(item). */
  Z.list = (items, render, emptyText, emptyIcon) =>
    items && items.length ? h("div.card.flush", null, h("div.list", null, items.map(render))) : h("div.card", null, Z.empty(emptyText || "Nada por aqui.", emptyIcon));
})();
