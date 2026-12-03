/* zehut: guia da demonstracao.
   - o Ze, um instrutor animado que fica no canto da tela e conversa com a pessoa;
   - tours por tela: destaca cada parte, explica o que ela faz e anda passo a passo;
   - dicas: baloes "?" presos a cada parte da tela, para quem prefere explorar sozinho.
   Tudo montado com createElement (a CSP nao libera HTML nem estilo inline) e
   lembrado no localStorage, para nao repetir o que a pessoa ja viu. */
(() => {
  "use strict";
  const { h, icon } = Z;
  const KEY = "zehut.guia.v1";

  // ---- memoria do que ja foi visto ------------------------------------------
  const store = (() => {
    const base = { telas: {}, boasvindas: false, dicas: false };
    try {
      return Object.assign(base, JSON.parse(localStorage.getItem(KEY) || "{}"));
    } catch (_) {
      return base;
    }
  })();
  const save = () => {
    try {
      localStorage.setItem(KEY, JSON.stringify(store));
    } catch (_) {
      /* navegacao privada sem storage: o guia so esquece mais cedo */
    }
  };
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const narrow = () => window.matchMedia("(max-width: 640px)").matches;
  const firstName = () => (Z.state.me ? Z.state.me.identidade.nome.split(" ")[0] : "");

  // ---- o Ze -----------------------------------------------------------------
  let uid = 0;
  const S = Z.svg;
  /** O instrutor: um escudo-robo com visor, antena de chave e bracos. */
  function mascot(cls = "") {
    const id = `zg${++uid}`;
    return S(
      "svg",
      { class: `ze ${cls}`.trim(), viewBox: "0 0 120 130", "aria-hidden": "true", focusable: "false" },
      S(
        "defs",
        null,
        S("linearGradient", { id, x1: "0", y1: "0", x2: "0", y2: "1" }, S("stop", { offset: "0", "stop-color": "#5cb0ff" }), S("stop", { offset: "1", "stop-color": "#2160c4" })),
        S("linearGradient", { id: `${id}v`, x1: "0", y1: "0", x2: "0", y2: "1" }, S("stop", { offset: "0", "stop-color": "#0d1830" }), S("stop", { offset: "1", "stop-color": "#060b16" })),
      ),
      S("ellipse", { class: "z-shadow", cx: 60, cy: 125, rx: 26, ry: 4 }),
      S(
        "g",
        { class: "z-body" },
        S("path", { class: "z-arm z-arm-l", d: "M27 74c-11 4-14 13-12 21", stroke: `url(#${id})` }),
        S("g", { class: "z-arm-r" }, S("path", { class: "z-arm", d: "M93 74c10-3 15-10 15-20", stroke: `url(#${id})` }), S("circle", { class: "z-hand", cx: 108, cy: 52, r: 5.5, fill: `url(#${id})` })),
        S("line", { class: "z-antenna", x1: 60, y1: 24, x2: 60, y2: 11 }),
        S("circle", { class: "z-tip", cx: 60, cy: 8, r: 4.6 }),
        S("path", { class: "z-shell", d: "M60 19 21 33v29c0 26 16 44 39 52 23-8 39-26 39-52V33z", fill: `url(#${id})` }),
        S("path", { class: "z-shine", d: "M60 25 29 36.5v13C38 41 48 37 60 35z" }),
        S("rect", { class: "z-visor", x: 33, y: 44, width: 54, height: 33, rx: 15, fill: `url(#${id}v)` }),
        S("g", { class: "z-eyes" }, S("ellipse", { cx: 49, cy: 58, rx: 5, ry: 6.2 }), S("ellipse", { cx: 71, cy: 58, rx: 5, ry: 6.2 }), S("circle", { class: "z-glint", cx: 51, cy: 55.5, r: 1.6 }), S("circle", { class: "z-glint", cx: 73, cy: 55.5, r: 1.6 })),
        S("path", { class: "z-smile", d: "M53 68.5q7 5 14 0" }),
        S("ellipse", { class: "z-open", cx: 60, cy: 69.5, rx: 4.6, ry: 3.3 }),
        S("ellipse", { class: "z-cheek", cx: 39, cy: 70, rx: 4, ry: 2.4 }),
        S("ellipse", { class: "z-cheek", cx: 81, cy: 70, rx: 4, ry: 2.4 }),
        S("path", { class: "z-mark", d: "M51 88h18l-18 13h18" }),
      ),
    );
  }

  // ---- roteiros -------------------------------------------------------------
  // t: seletor (ou lista de seletores; vale o primeiro visivel). optional: some se o alvo nao existir.
  const T = (sel) => `[data-tour="${sel}"]`;
  const HEAD = "main .page-head";
  const NAV = ["#nav", "#tabbar"];

  const TOURS = {
    painel: () => [
      { title: `Olá, ${firstName()}!`, text: "Eu sou o Zé, o guardião do zehut. Em um minuto eu mostro onde fica cada coisa. Use os botões ou as setas do teclado; Esc encerra quando quiser." },
      { t: T("roteiro"), optional: true, title: "Seu roteiro", text: "Cada persona chega com uma missão. Siga a sua para ver o IAM, o IGA e o PAM funcionando de verdade, com decisões reais do Cedar." },
      { t: T("tarefas"), optional: true, title: "Suas pendências", text: "Pedidos e elevações esperando a sua aprovação, e revisões de acesso. Os números mudam sozinhos quando alguém age em outra tela." },
      { t: T("sessao"), optional: true, title: "Sessão e risco", text: "O risco soma rede, dispositivo, horário e falhas de login, e entra no contexto de toda decisão do Cedar. Com 80 ou mais, quase tudo é negado." },
      { t: T("mfa"), title: "Segundo fator (MFA)", text: "Produção, cofre e break-glass pedem MFA. Na demonstração o código TOTP aparece na própria tela; numa empresa ele estaria só no celular da pessoa." },
      { t: NAV, title: "Um menu decidido pelo Cedar", text: "Você só vê o que o seu papel permite: as capacidades vêm de políticas, não de if no código. Entre com outra persona e o menu muda." },
      { t: T("ao-vivo"), title: "Conexão ao vivo", text: "O ponto verde é o feed em tempo real (Server-Sent Events). Abra outro navegador com outra persona e veja esta tela reagir ao que ela faz." },
      { t: T("kpis"), optional: true, title: "A organização agora", text: "Identidades, pedidos, elevações, violações de SoD e contas órfãs e dormentes. Clique num quadro para ir à tela dele." },
      { t: T("decisoes"), optional: true, title: "Decisões do Cedar", text: "Cada barra é um minuto: azul são acessos permitidos, vermelho são negados. Passe o mouse para ver os números ou abra a tabela." },
      { t: T("online"), optional: true, title: "Quem está online", text: "Sessões web ativas agora, com o dispositivo e o MFA de cada pessoa. Entre com outra persona em outra janela e ela aparece aqui." },
      { t: T("ajuda"), title: "Sempre por perto", text: "Este botão abre o tour da tela em que você estiver. E se clicar em mim, no canto, dá para ligar as dicas: balões com ? em cada parte da tela." },
    ],
    "ao-vivo": () => [
      { t: HEAD, title: "O feed ao vivo", text: "Tudo o que acontece no servidor chega aqui na hora, por Server-Sent Events: decisões do Cedar, logins, pedidos, aprovações e sessões privilegiadas." },
      { t: "main .page .seg", title: "Filtre por assunto", text: "Autorização são as decisões do Cedar; autenticação, os logins e o MFA; IGA, pedidos e revisões; PAM, elevações e sessões." },
      { t: "main .page label.check", title: "Só as negações", text: "Ligue para ver o Cedar barrando acessos. Ao lado, Pausar congela a lista para você ler com calma." },
      { t: "main .list.feed", title: "Cada linha é um evento", text: "Clique numa linha para abrir os detalhes: a política que decidiu, quanto a decisão levou em microssegundos e o contexto avaliado." },
    ],
    catalogo: () => [
      { t: HEAD, title: "Catálogo de acesso", text: "Aqui você pede acesso: um papel (um pacote de direitos) ou um direito avulso de uma aplicação." },
      { t: "main .page .search", title: "Busca", text: "Procure pelo nome do papel, do direito ou da aplicação." },
      { t: "main .page .seg", title: "Filtros", text: "Privilegiados mostra o que dá poder de escrita ou administração: são esses que pedem mais aprovações." },
      { t: "main .grid.cards > .card", title: "Pedir um acesso", text: "Cada cartão mostra o risco e as aplicações. Ao pedir, o zehut monta a cadeia na hora: gestor, dono da aplicação e, se houver conflito de SoD, a segurança." },
    ],
    pedidos: () => [
      { t: HEAD, title: "Meus pedidos", text: "Os acessos que você pediu e em que pé está cada um." },
      { t: [".steps", "main .page .list", "main .page .card"], title: "A cadeia de aprovação", text: "Cada etapa (gestor, dono, segurança) acende quando alguém aprova. Muda aqui ao vivo, sem recarregar a página." },
      { t: "main .page-head .btn.primary", optional: true, title: "Novo pedido", text: "Leva ao catálogo para pedir outro acesso." },
    ],
    aprovacoes: () => [
      { t: HEAD, title: "Aprovações", text: "O que espera a sua decisão. O Cedar confere se você é o aprovador designado e se não está aprovando um pedido para si mesmo." },
      { t: "main .page > h2", title: "Pedidos de acesso", text: "Aprove ou negue com um comentário. Quando a última etapa aprova, o acesso é concedido e as contas são criadas na hora." },
      { t: "main .page > h2:nth-of-type(2)", optional: true, title: "Elevações privilegiadas", text: "Acesso temporário a servidores e bancos. Aprovar ativa a elevação pelo tempo pedido; quando ele acaba, o acesso some sozinho." },
    ],
    revisoes: () => [
      { t: HEAD, title: "Revisões de acesso", text: "A certificação periódica: você confirma ou revoga o acesso das pessoas que estão sob a sua responsabilidade." },
      { t: ["main .page .list .item", "main .page .card"], title: "Decidir com dados", text: "Os sinais (privilégio, conta dormente, conflito de SoD) vêm da reconciliação. Revogar tira o acesso na hora e desativa as contas sem outro direito." },
    ],
    campanhas: () => [
      { t: HEAD, title: "Campanhas de revisão", text: "Certificações em lote: o zehut gera um item por atribuição e manda cada um para o gestor da pessoa." },
      { t: "main .split-2 > form", optional: true, title: "Abrir uma campanha", text: "Escolha o escopo (todos, um departamento ou só os privilegiados) e o prazo. Os itens aparecem na hora em Revisões de cada gestor." },
      { t: "main .split-2 > .stack", title: "Acompanhar", text: "O progresso de cada campanha: decididos, mantidos e revogados. Encerrar fecha os itens que ficaram sem resposta." },
    ],
    pessoas: () => [
      { t: HEAD, title: "Diretório de identidades", text: "As pessoas da empresa fictícia, com o acesso efetivo de cada uma. Gestores veem só a própria equipe." },
      { t: "main .page .search", title: "Busca", text: "Procure por nome, usuário, cargo ou departamento." },
      { t: "main .page .seg", title: "Filtros prontos", text: "Prestadores de serviço, desligados e afastados, e quem tem acesso privilegiado." },
      { t: "main .page .list .item", title: "Abra uma pessoa", text: "Veja papéis (RBAC), direitos, contas e o que o Cedar deixaria a pessoa abrir: ter o direito não basta." },
    ],
    pessoa: () => [
      { t: "main .page > .card", title: "A ficha da identidade", text: "Gestor, nível de acesso (1 a 4), vínculo e situação. São esses atributos que o ABAC usa nas decisões." },
      { t: "main .page > .grid.two", title: "Papéis e direitos", text: "O que a pessoa tem e de onde veio cada item: nascimento (regra do departamento), pedido aprovado ou ciclo de vida." },
      { t: "main .page > .card.flush", title: "O Cedar deixaria entrar?", text: "Cada aplicação avaliada com os atributos da pessoa. Negado apesar do direito é o ABAC ou uma guarda em ação." },
    ],
    ciclo: () => [
      { t: HEAD, title: "Ciclo de vida (JML)", text: "Joiner, mover e leaver: entrada, mudança de área e saída, orientadas pelo RH." },
      { t: "main .page > .seg", title: "Escolha a operação", text: "Admissão cria a identidade e os papéis de nascimento; movimentação recalcula o acesso; desligamento revoga tudo em cascata." },
      { t: "main .split-2 form", title: "Execute e veja o efeito", text: "O resultado aparece ao lado e vai para a trilha. Experimente: admita alguém, entre com essa pessoa em outra janela e desligue-a aqui." },
    ],
    sod: () => [
      { t: HEAD, title: "Segregação de funções", text: "Combinações de acesso que ninguém deveria ter ao mesmo tempo, como criar e aprovar o mesmo pagamento." },
      { t: "main .page > h2", title: "Violações agora", text: "Quem já está em conflito hoje e por qual papel cada lado chegou: o controle detectivo." },
      { t: "main .page > h2:nth-of-type(2)", title: "As regras", text: "Vêm de docker/seed. Na hora do pedido, um conflito exige a aprovação da segurança: o controle preventivo." },
    ],
    contas: () => [
      { t: HEAD, title: "Reconciliação de contas", text: "Compara as contas que existem nas aplicações com quem deveria tê-las." },
      { t: "main .page > .grid.tiles", title: "Três tipos de problema", text: "Órfãs (sem dono ou de gente desligada), dormentes (sem uso há muito tempo) e excedentes (sem direito que as justifique)." },
      { t: "main .page .list .item", optional: true, title: "Corrigir", text: "Desative a conta direto daqui. A ação fica registrada na trilha de auditoria." },
    ],
    pam: () => [
      { t: HEAD, title: "Acesso privilegiado (PAM)", text: "Ninguém tem acesso permanente a produção. Pede-se uma elevação com prazo, e ela some sozinha quando o tempo acaba." },
      { t: "main .grid.cards > .card", title: "Os alvos", text: "Servidores e bancos da empresa. Em homologação o Cedar autoaprova até 60 minutos; em produção o dono do alvo aprova e o MFA é obrigatório." },
      { t: "main .grid.cards .btn.primary", optional: true, title: "Pedir ou conectar", text: "Peça a elevação com nível, duração e justificativa. Com ela ativa, o botão vira Conectar: a sessão passa pelo zehut e é gravada." },
      { t: "main .grid.cards .btn.danger", optional: true, title: "Quebrar o vidro", text: "Acesso de emergência sem esperar aprovação, só para plantonistas. A segurança é alertada na hora e tudo fica gravado." },
      { t: "main .page > h2", title: "Elevações", text: "As suas elevações, com o tempo que resta. Quem monitora vê as de todo mundo." },
    ],
    terminal: () => [
      { t: "main .page > .callout", title: "Sessão gravada", text: "Tudo o que você digita é gravado e aparece ao vivo para a segurança. O alvo é simulado e isolado." },
      { t: ".term-head", title: "Alvo e prazo", text: "O servidor ou banco, o ambiente, o nível da elevação e quanto tempo ainda resta." },
      { t: [".term-in", ".term"], title: "Digite comandos", text: "Tente um SELECT e depois um DROP TABLE: o filtro do PAM barra o comando perigoso antes de ele chegar ao alvo." },
      { t: ".quick", optional: true, title: "Atalhos", text: "Comandos prontos para testar com um clique." },
    ],
    sessoes: () => [
      { t: HEAD, title: "Sessões privilegiadas", text: "Toda conexão a um alvo passa pelo zehut e fica registrada aqui." },
      { t: ["main .page .list .item", "main .page .card"], title: "Acompanhar e encerrar", text: "As ativas podem ser acompanhadas tecla a tecla, e a segurança encerra uma sessão na hora. As encerradas têm a gravação para assistir." },
    ],
    gravacao: () => [
      { t: ".term", title: "A gravação", text: "Assista à sessão com play, velocidade e barra de progresso. O SHA-256 no rodapé prova que a gravação não foi alterada." },
    ],
    cofre: () => [
      { t: HEAD, title: "Cofre de segredos", text: "As senhas das contas privilegiadas, cifradas com AES-256-GCM." },
      { t: ["main .page .list .item", "main .page .card"], title: "Retirar e devolver", text: "Retirar exige elevação de administrador ativa, MFA e um computador: pelo celular o Cedar nega. Ao devolver, a senha é trocada e a que você viu deixa de valer." },
    ],
    politicas: () => [
      { t: HEAD, title: "Políticas Cedar", text: "As regras que decidem tudo no zehut, no mesmo motor do Amazon Verified Permissions." },
      { t: "main .page > .callout", title: "As regras do jogo", text: "Sem política que permita, a resposta é negar; um forbid vence qualquer permit; e cada política tem um @id que aparece na explicação das decisões." },
      { t: "main .page > .tabs", title: "Módulos", text: "RBAC, ABAC, PAM e guardas, mais o esquema que valida cada texto antes de ele entrar no ar." },
      { t: [".editor", "main .page .card"], title: "Editar a quente", text: "Altere, valide e salve: a próxima decisão já usa o texto novo. O histórico guarda cada versão." },
    ],
    simulador: () => [
      { t: HEAD, title: "Simulador de decisões", text: "Monte uma requisição Cedar e veja a decisão do motor que está no ar, com a política que decidiu." },
      { t: "main .page > .row.tight", title: "Cenários prontos", text: "Comece por um deles e depois mude os campos." },
      { t: "main .split-2 .form-grid", title: "Quem, o quê e onde", text: "O principal, a ação e o recurso: a parte RBAC da pergunta." },
      { t: ".ctx-grid", title: "O contexto (ABAC)", text: "MFA, horário, dispositivo, rede e risco. Mude um campo e a decisão muda na hora." },
      { t: "main .split-2 > .card:last-child", title: "O veredito", text: "Permitido ou negado, com a explicação e as políticas que pesaram." },
    ],
    matriz: () => [
      { t: HEAD, title: "Matriz RBAC × ABAC", text: "Cada célula é uma decisão real do Cedar, num contexto fixo: quarta às 10h, rede corporativa e com MFA." },
      { t: "main .page > .legend", title: "Como ler", text: "Azul: permitido pelo direito. Verde: o ABAC permite sem direito explícito. Amarelo: tem o direito, mas uma guarda nega." },
      { t: "table.matrix", title: "Clique numa célula", text: "A decisão abre no simulador, com o mesmo contexto, para você mexer e entender o porquê." },
    ],
    auditoria: () => [
      { t: HEAD, title: "Trilha de auditoria", text: "Cada evento guarda o hash do anterior e é selado com HMAC-SHA256: alterar, apagar ou reordenar uma linha quebra a corrente." },
      { t: "main .page-head .btn.primary", optional: true, title: "Verificar integridade", text: "Recalcula a corrente inteira e aponta onde houve adulteração, se houver. Ao lado, exporte em JSONL." },
      { t: "main .page .search", title: "Busca e filtro", text: "Procure na mensagem, no autor ou no alvo, e filtre por categoria." },
      { t: "main .page .list", title: "Os eventos", text: "Clique num evento para ver o registro completo, com o hash do anterior." },
    ],
    semacesso: () => [{ t: HEAD, title: "Negação padrão", text: "Esta tela não é para o seu papel: sem uma política que permita, o Cedar nega. Entre com outra persona para vê-la." }],
  };

  const tourKey = (name, params) => (name === "pessoas" && params.length ? "pessoa" : name === "sessoes" && params.length ? "gravacao" : name);
  const viewTitle = (key) => ({ pessoa: "Pessoa", gravacao: "Gravação" })[key] || (Z.views[key] && Z.views[key].title) || "esta tela";

  // ---- alvos ------------------------------------------------------------------
  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    if (r.right <= 0 || r.left >= window.innerWidth) return false; // menu lateral fechado no celular
    return window.getComputedStyle(el).visibility !== "hidden";
  }
  function find(sel) {
    if (!sel) return null;
    for (const s of Array.isArray(sel) ? sel : [sel]) {
      for (const el of document.querySelectorAll(s)) if (visible(el)) return el;
    }
    return null;
  }
  const inChrome = (el) => Boolean(el.closest(".topbar, .tabbar, .sidebar"));

  // ---- doca: o Ze no canto, com o balao de fala -----------------------------
  const bot = h("button.guide-bot", { type: "button", "aria-label": "Zé, o instrutor: pedir ajuda", "aria-expanded": "false", "aria-controls": "guide-say" }, mascot(), h("span.guide-ping", { "aria-hidden": "true" }));
  const sayText = h("p.say-text", { "aria-live": "polite" });
  const sayActions = h("div.say-actions");
  const say = h(
    "div.guide-say",
    { id: "guide-say", role: "dialog", "aria-label": "Zé, o instrutor", hidden: true },
    h("button.icon-btn.say-close", { type: "button", "aria-label": "Fechar o balão", onclick: () => hush() }, icon("x", "sm")),
    sayText,
    sayActions,
  );
  const dock = h("div.guide-dock", { hidden: true }, say, bot);
  let sayTimer = null;
  const typers = new WeakMap();

  /** Escreve o texto letra a letra com a boca do Ze mexendo. O texto inteiro
      fica reservado (invisivel) para o balao nao mudar de tamanho, e um leitor
      de tela recebe a frase de uma vez. */
  function speak(el, text, who) {
    silence(el, who);
    if (reduced()) {
      el.textContent = text;
      return;
    }
    const typed = h("span.type-live", { "aria-hidden": "true" });
    el.replaceChildren(h("span.type-room", { "aria-hidden": "true" }, text), typed, h("span.sr-only", null, text));
    who.classList.add("talking");
    let i = 0;
    const timer = setInterval(() => {
      i += 2;
      typed.textContent = text.slice(0, i);
      if (i >= text.length) silence(el, who);
    }, 18);
    typers.set(el, timer);
  }
  function silence(el, who) {
    clearInterval(typers.get(el));
    typers.delete(el);
    if (who) who.classList.remove("talking");
  }

  /** O Ze fala no balao. actions: [{ label, primary, run }]. */
  function talk(text, actions = [], opts = {}) {
    clearTimeout(sayTimer);
    say.hidden = false;
    bot.setAttribute("aria-expanded", "true");
    bot.classList.toggle("waving", Boolean(opts.wave));
    speak(sayText, text, bot);
    sayActions.replaceChildren(
      ...actions.map((a) =>
        h(
          `button.btn.sm${a.primary ? ".primary" : ".ghost"}`,
          {
            type: "button",
            onclick: () => {
              hush();
              a.run();
            },
          },
          a.label,
        ),
      ),
    );
    if (opts.timeout) sayTimer = setTimeout(hush, opts.timeout);
  }
  function hush() {
    clearTimeout(sayTimer);
    silence(sayText, bot);
    bot.classList.remove("waving", "hint");
    say.hidden = true;
    bot.setAttribute("aria-expanded", "false");
  }

  bot.addEventListener("click", () => {
    if (!say.hidden) return hush();
    talk(`Oi${firstName() ? `, ${firstName()}` : ""}! Sou o Zé. Posso explicar a tela ${viewTitle(currentKey)} passo a passo, ou espalhar balões de dica por ela.`, [
      { label: "Tour desta tela", primary: true, run: () => tour() },
      { label: store.dicas ? "Desligar as dicas" : "Ligar as dicas", run: () => setHints(!store.dicas) },
      {
        label: "Boas-vindas de novo",
        run: () => {
          if (currentKey === "painel") return tour("painel");
          pendingWelcome = true; // o tour comeca quando o painel terminar de desenhar
          Z.go("#/painel");
        },
      },
    ]);
  });

  // ---- tour ---------------------------------------------------------------------
  let st = null;
  const layer = h("div.guide-layer", { hidden: true });
  const block = h("div.guide-block");
  const spot = h("div.guide-spot", { "aria-hidden": "true" });
  const popZe = mascot("mini");
  const popStep = h("span.pop-step");
  const popTitle = h("h3", { id: "guide-pop-title" });
  const popText = h("p.pop-text", { id: "guide-pop-text" });
  const popDots = h("div.pop-dots", { "aria-hidden": "true" });
  const prevBtn = h("button.btn.sm.ghost", { type: "button" }, icon("back", "sm"), "Voltar");
  const nextBtn = h("button.btn.sm.primary", { type: "button" });
  const closeBtn = h("button.icon-btn.pop-close", { type: "button", "aria-label": "Encerrar o tour" }, icon("x", "sm"));
  const pop = h(
    "div.guide-pop",
    { role: "dialog", "aria-modal": "true", "aria-labelledby": "guide-pop-title", "aria-describedby": "guide-pop-text" },
    h("span.pop-arrow", { "aria-hidden": "true" }),
    h("div.pop-head", null, h("span.pop-ze", null, popZe), h("div.grow", null, popStep, popTitle), closeBtn),
    popText,
    h("div.pop-foot", null, popDots, h("span.spacer"), prevBtn, nextBtn),
  );
  layer.append(block, spot, pop);

  function tour(key = currentKey) {
    if (!Z.state.me) return;
    hush();
    const make = TOURS[key] || (() => [{ t: HEAD, title: viewTitle(key), text: "O título e a descrição no alto explicam o que esta tela faz. Os botões ao lado são as ações que o seu papel permite." }]);
    const steps = make().filter((s) => !s.optional || find(s.t));
    if (!steps.length) return;
    endTour(false);
    st = { key, steps, i: 0, target: null, raf: 0, last: "" };
    layer.hidden = false;
    document.body.classList.add("touring");
    popDots.replaceChildren(...steps.map(() => h("span")));
    show(0);
    loop();
  }

  function show(i) {
    if (!st) return;
    st.i = Math.max(0, Math.min(st.steps.length - 1, i));
    const step = st.steps[st.i];
    st.target = find(step.t);
    st.last = "";
    popStep.textContent = `Passo ${st.i + 1} de ${st.steps.length}`;
    popTitle.textContent = step.title;
    speak(popText, step.text, popZe);
    [...popDots.children].forEach((d, k) => d.classList.toggle("on", k === st.i));
    prevBtn.hidden = st.i === 0;
    const lastStep = st.i === st.steps.length - 1;
    nextBtn.replaceChildren(lastStep ? "Concluir" : "Próximo", lastStep ? icon("check", "sm") : icon("chevron", "sm"));
    pop.classList.toggle("centered", !st.target);
    spot.classList.toggle("off", !st.target);
    if (st.target && !inChrome(st.target)) {
      const r = st.target.getBoundingClientRect();
      const top = narrow() ? 76 : 80;
      const bottom = window.innerHeight * (narrow() ? 0.5 : 0.85);
      if (r.top < top || r.bottom > bottom) {
        const y = window.scrollY + r.top - (narrow() ? top + 8 : Math.max(top, (window.innerHeight - Math.min(r.height, window.innerHeight * 0.6)) / 2));
        window.scrollTo({ top: Math.max(0, y), behavior: reduced() ? "auto" : "smooth" });
      }
    }
    nextBtn.focus({ preventScroll: true });
  }

  function loop() {
    if (!st) return;
    place();
    st.raf = requestAnimationFrame(loop);
  }

  /** Recoloca o destaque e o balao a cada quadro (a tela pode rolar ou se redesenhar). */
  function place() {
    const step = st.steps[st.i];
    if (st.target && !st.target.isConnected) st.target = find(step.t);
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const r = st.target ? st.target.getBoundingClientRect() : null;
    const key = r ? `${r.left|0},${r.top|0},${r.width|0},${r.height|0},${vw},${vh}` : `c,${vw},${vh}`;
    if (key === st.last) return;
    st.last = key;
    const sheet = narrow();
    pop.classList.toggle("sheet", sheet);
    if (!r) {
      spot.classList.add("off");
      pop.classList.add("centered");
      pop.classList.remove("sheet-top");
      pop.style.left = "";
      pop.style.top = "";
      return;
    }
    spot.classList.remove("off");
    pop.classList.remove("centered");
    const pad = 8;
    const sx = Math.max(4, r.left - pad);
    const sy = Math.max(4, r.top - pad);
    const sw = Math.min(vw - 4, r.right + pad) - sx;
    const sh = Math.min(vh - 4, r.bottom + pad) - sy;
    spot.style.left = `${sx}px`;
    spot.style.top = `${sy}px`;
    spot.style.width = `${Math.max(0, sw)}px`;
    spot.style.height = `${Math.max(0, sh)}px`;
    if (sheet) {
      // no celular o balao vira uma folha; sobe para o topo se o alvo estiver embaixo (a barra de abas, por exemplo)
      pop.classList.toggle("sheet-top", r.top > vh * 0.5);
      pop.style.left = "";
      pop.style.top = "";
      return;
    }
    const pw = pop.offsetWidth;
    const ph = pop.offsetHeight;
    const gap = 16;
    const m = 12;
    let side = "below";
    let top = r.bottom + gap;
    if (top + ph > vh - m) {
      if (r.top - gap - ph >= m) {
        side = "above";
        top = r.top - gap - ph;
      } else {
        side = "inside";
        top = Math.max(m, Math.min(vh - ph - m, r.top + 24));
      }
    }
    const cx = r.left + r.width / 2;
    const left = Math.max(m, Math.min(vw - pw - m, cx - pw / 2));
    pop.dataset.side = side;
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
    pop.style.setProperty("--ax", `${Math.round(Math.max(22, Math.min(pw - 22, cx - left)))}px`);
  }

  function endTour(completed) {
    if (!st) return;
    cancelAnimationFrame(st.raf);
    silence(popText, popZe);
    const { key } = st;
    st = null;
    layer.hidden = true;
    document.body.classList.remove("touring");
    store.telas[key] = true;
    save();
    if (completed && key === "painel" && !store.fimBoasvindas) {
      store.fimBoasvindas = true;
      save();
      talk("Pronto! Quando chegar numa tela nova, clique em mim: eu explico ela ou espalho balões de dica.", [{ label: "Ligar as dicas", run: () => setHints(true) }], { timeout: 12000, wave: true });
    }
    bot.focus({ preventScroll: true });
    placeHintsSoon();
  }

  prevBtn.addEventListener("click", () => show(st.i - 1));
  nextBtn.addEventListener("click", () => (st.i >= st.steps.length - 1 ? endTour(true) : show(st.i + 1)));
  closeBtn.addEventListener("click", () => endTour(false));
  block.addEventListener("click", () => nextBtn.focus());
  document.addEventListener("keydown", (e) => {
    if (st) {
      if (e.key === "Escape") {
        e.preventDefault();
        endTour(false);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        nextBtn.click();
      } else if (e.key === "ArrowLeft" && st.i > 0) {
        e.preventDefault();
        show(st.i - 1);
      } else if (e.key === "Tab") {
        // o foco fica dentro do balao enquanto o tour esta aberto
        const items = [...pop.querySelectorAll("button")].filter((b) => !b.hidden);
        const at = items.indexOf(document.activeElement);
        e.preventDefault();
        items[(at + (e.shiftKey ? -1 : 1) + items.length) % items.length].focus();
      }
      return;
    }
    if (e.key === "Escape") {
      if (!tip.hidden) closeTip();
      else if (!say.hidden) hush();
    }
  });
  window.addEventListener("resize", () => {
    if (st) st.last = "";
    placeHintsSoon();
  });

  // ---- dicas: baloes "?" presos a cada parte da tela ------------------------------
  const hints = h("div.guide-hints", { "aria-label": "Dicas desta tela" });
  const tipTitle = h("b", { id: "guide-tip-title" });
  const tipText = h("p");
  const tipZe = mascot("mini");
  const tip = h(
    "div.guide-tip",
    { role: "dialog", "aria-labelledby": "guide-tip-title", hidden: true },
    h("div.pop-head", null, h("span.pop-ze", null, tipZe), h("div.grow", null, tipTitle), h("button.icon-btn.pop-close", { type: "button", "aria-label": "Fechar a dica", onclick: () => closeTip() }, icon("x", "sm"))),
    tipText,
  );
  let tipFrom = null;
  let hintTimer = null;

  function setHints(on) {
    store.dicas = on;
    save();
    placeHints();
    if (on) {
      const n = hints.childElementCount;
      talk(n ? `Espalhei ${n} balões nesta tela. Clique em um ? para eu explicar aquela parte.` : "Liguei as dicas. Nesta tela não há o que marcar, mas elas aparecem nas próximas.", [], { timeout: 7000 });
    } else talk("Dicas desligadas. Se precisar, é só me chamar.", [], { timeout: 4000 });
  }

  // limita a frequencia em vez de adiar: no feed ao vivo a tela muda sem parar
  function placeHintsSoon() {
    if (hintTimer) return;
    hintTimer = setTimeout(() => {
      hintTimer = null;
      placeHints();
    }, 180);
  }

  function placeHints() {
    hints.replaceChildren();
    if (!store.dicas || !Z.state.me || st) return;
    const make = TOURS[currentKey];
    if (!make) return;
    const seen = new Set();
    make().forEach((s, i) => {
      const el = find(s.t);
      if (!el || inChrome(el) || seen.has(el)) return;
      seen.add(el);
      const at = anchor(el);
      const b = h("button.beacon", { type: "button", "aria-label": `Dica: ${s.title}`, "aria-haspopup": "dialog" }, "?");
      b.style.left = `${Math.round(window.scrollX + at.x)}px`;
      b.style.top = `${Math.round(window.scrollY + at.y)}px`;
      b.style.setProperty("--delay", `${i * 60}ms`);
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        openTip(s, b);
      });
      hints.append(b);
    });
  }

  /** Onde o "?" fica: logo depois do titulo da tela (o canto direito do
      cabecalho tem os botoes de acao) ou no canto superior direito da parte. */
  function anchor(el) {
    const title = el.matches(".page-head") && el.querySelector("h1");
    if (title && title.firstChild) {
      const range = document.createRange();
      range.selectNodeContents(title);
      const rects = range.getClientRects();
      const last = rects[rects.length - 1];
      if (last) return { x: Math.min(last.right + 8, window.innerWidth - 30), y: last.top + last.height / 2 - 13 };
    }
    const r = el.getBoundingClientRect();
    return { x: Math.min(r.right, window.innerWidth - 20) - 14, y: r.top - 10 };
  }

  function openTip(step, from) {
    tipFrom = from;
    tipTitle.textContent = step.title;
    speak(tipText, step.text, tipZe);
    tip.hidden = false;
    tip.classList.toggle("sheet", narrow());
    if (!narrow()) {
      const r = from.getBoundingClientRect();
      const w = tip.offsetWidth;
      const left = Math.max(12, Math.min(window.innerWidth - w - 12, r.left + r.width / 2 - w / 2));
      let top = r.bottom + 10;
      if (top + tip.offsetHeight > window.innerHeight - 12) top = Math.max(12, r.top - 10 - tip.offsetHeight);
      tip.style.left = `${Math.round(left + window.scrollX)}px`;
      tip.style.top = `${Math.round(top + window.scrollY)}px`;
    } else {
      tip.style.left = "";
      tip.style.top = "";
    }
    tip.querySelector(".pop-close").focus({ preventScroll: true });
  }
  function closeTip() {
    if (tip.hidden) return;
    silence(tipText, tipZe);
    tip.hidden = true;
    if (tipFrom && tipFrom.isConnected) tipFrom.focus({ preventScroll: true });
  }
  document.addEventListener("pointerdown", (e) => {
    if (!tip.hidden && !tip.contains(e.target)) closeTip();
  });
  new MutationObserver(() => {
    if (store.dicas) placeHintsSoon();
  }).observe(document.getElementById("main"), { childList: true, subtree: true });

  // ---- ligacao com o console ----------------------------------------------------
  let currentKey = "painel";
  let pendingWelcome = false;
  let greet = null;

  function showDock() {
    if (!dock.hidden) return;
    dock.hidden = false;
    document.body.classList.add("guide-on");
  }
  function hide() {
    endTour(false);
    hush();
    closeTip();
    hints.replaceChildren();
    dock.hidden = true;
    document.body.classList.remove("guide-on");
  }

  Z.onRender(({ name, params }) => {
    if (!Z.state.me) return hide();
    showDock();
    closeTip();
    if (st) endTour(false);
    currentKey = tourKey(name, params);
    placeHintsSoon();
    if (pendingWelcome) {
      pendingWelcome = false;
      setTimeout(() => tour(currentKey === "painel" ? "painel" : currentKey), reduced() ? 50 : 650);
      return;
    }
    if (greet) {
      const text = greet;
      greet = null;
      setTimeout(() => talk(text, [{ label: "Tour do painel", primary: true, run: () => tour("painel") }, { label: "Agora não", run: () => {} }], { timeout: 15000, wave: true }), 500);
      return;
    }
    if (TOURS[currentKey] && !store.telas[currentKey]) {
      store.telas[currentKey] = true;
      save();
      bot.classList.add("hint");
      setTimeout(() => {
        if (st || currentKey !== tourKey(name, params)) return;
        talk(`Primeira vez em ${viewTitle(currentKey)}? Posso mostrar como esta tela funciona.`, [{ label: "Mostrar", primary: true, run: () => tour() }, { label: "Agora não", run: () => {} }], { timeout: 12000, wave: true });
      }, 700);
    }
  });

  Z.guide = {
    tour,
    hide,
    /** Chamado logo depois do login: a primeira vez ganha o tour; depois, um lembrete do roteiro. */
    afterLogin() {
      const me = Z.state.me;
      if (!me) return;
      if (!store.boasvindas) {
        store.boasvindas = true;
        save();
        pendingWelcome = true;
        return;
      }
      const persona = Z.state.meta && Z.state.meta.personas.find((p) => p.usuario === me.identidade.id);
      greet = `Olá, ${firstName()}! ${persona && persona.roteiro ? `Seu roteiro: ${persona.roteiro}` : "Bom te ver de novo."} Ações sensíveis pedem MFA, e o código aparece na tela.`;
    },
  };

  document.body.append(hints, tip, dock, layer);
})();
