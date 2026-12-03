/* zehut: cena 3D da tela de entrada, em canvas 2D com projecao em perspectiva
   (sem biblioteca: a CSP so libera scripts do proprio servidor).

   Um globo de identidades (pessoas, aplicacoes e alvos privilegiados) gira em
   volta do motor de decisao. Pedidos de acesso viajam de cada no ate o nucleo:
   os permitidos atravessam o escudo e acendem o nucleo, os negados batem no
   escudo e voltam em vermelho. E a ideia do zehut desenhada. */
(() => {
  "use strict";

  const COLORS = {
    pessoa: [90, 169, 255],
    app: [63, 208, 201],
    priv: [251, 179, 21],
    allow: [51, 140, 237],
    deny: [240, 117, 118],
    edge: [90, 140, 220],
  };
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a.toFixed(3)})`;

  /** Pontos espalhados por igual numa esfera (espiral de Fibonacci). */
  function fibonacci(n) {
    const pts = [];
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const t = golden * i;
      pts.push([Math.cos(t) * r, y, Math.sin(t) * r]);
    }
    return pts;
  }

  /** Liga cada no aos vizinhos mais proximos (arestas unicas). */
  function neighbours(pts, k) {
    const edges = new Set();
    pts.forEach((p, i) => {
      const near = pts
        .map((q, j) => [j, (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2])
        .filter(([j]) => j !== i)
        .sort((a, b) => a[1] - b[1])
        .slice(0, k);
      for (const [j] of near) edges.add(i < j ? `${i}:${j}` : `${j}:${i}`);
    });
    return [...edges].map((e) => e.split(":").map(Number));
  }

  /**
   * Desenha a cena no canvas e devolve uma funcao que para tudo.
   * opts.reduced: sem animacao (um quadro so), para prefers-reduced-motion.
   */
  function scene3d(canvas, opts = {}) {
    const ctx = canvas.getContext("2d");
    if (!ctx) return () => {};
    const reduced = Boolean(opts.reduced);
    const N = 150;
    const unit = fibonacci(N);
    const kinds = unit.map((_, i) => (i % 11 === 0 ? "priv" : i % 4 === 0 ? "app" : "pessoa"));
    const edges = neighbours(unit, 3);
    const stars = Array.from({ length: 110 }, () => [Math.random(), Math.random(), Math.random() * 1.2 + 0.2, Math.random() * Math.PI * 2]);
    const packets = [];
    const sparks = [];
    let w = 0;
    let h = 0;
    let dpr = 1;
    let yaw = 0.6;
    let pitch = 0.32;
    let aimX = 0;
    let aimY = 0;
    let lookX = 0;
    let lookY = 0;
    let flash = 0;
    let last = performance.now();
    let spawnIn = 0;
    let frame = 0;
    let running = true;

    function resize() {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = canvas.clientWidth || window.innerWidth;
      h = canvas.clientHeight || window.innerHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (reduced) draw(0);
    }

    // Onde o globo fica: atras do cartao de entrada no computador, no alto no celular.
    function layout() {
      const wide = w >= 960;
      return {
        cx: wide ? w * 0.7 : w * 0.5,
        cy: wide ? h * 0.46 : Math.min(h * 0.3, 260),
        R: wide ? Math.min(w * 0.26, h * 0.4) : Math.min(w * 0.44, 210),
      };
    }

    function project(p, R, cx, cy) {
      const cyaw = Math.cos(yaw + lookX);
      const syaw = Math.sin(yaw + lookX);
      const cp = Math.cos(pitch + lookY);
      const sp = Math.sin(pitch + lookY);
      const x1 = p[0] * cyaw + p[2] * syaw;
      const z1 = -p[0] * syaw + p[2] * cyaw;
      const y1 = p[1] * cp - z1 * sp;
      const z2 = p[1] * sp + z1 * cp;
      const D = 2.8;
      const f = D / (D + z2);
      return { x: cx + x1 * R * f, y: cy + y1 * R * f, z: z2, f, depth: (1 - z2) / 2 };
    }

    function spawn() {
      const from = Math.floor(Math.random() * N);
      packets.push({ from, t: 0, speed: 0.45 + Math.random() * 0.35, deny: Math.random() < 0.24, bounced: false, trail: [] });
    }

    function draw(dt) {
      const { cx, cy, R } = layout();
      ctx.clearRect(0, 0, w, h);

      // estrelas
      for (const s of stars) {
        const tw = reduced ? 0.6 : 0.45 + 0.35 * Math.sin(s[3] + frame * 0.02);
        ctx.fillStyle = `rgba(200,215,240,${(0.18 * tw * s[2]).toFixed(3)})`;
        ctx.fillRect(s[0] * w, s[1] * h, s[2], s[2]);
      }

      // halo do globo
      const halo = ctx.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.6);
      halo.addColorStop(0, "rgba(51,140,237,0.20)");
      halo.addColorStop(0.55, "rgba(51,140,237,0.06)");
      halo.addColorStop(1, "rgba(51,140,237,0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, cy, R * 1.6, 0, Math.PI * 2);
      ctx.fill();

      const pts = unit.map((p) => project(p, R, cx, cy));

      // arestas: mais fortes na frente
      ctx.lineWidth = 1;
      for (const [a, b] of edges) {
        const pa = pts[a];
        const pb = pts[b];
        const depth = (pa.depth + pb.depth) / 2;
        ctx.strokeStyle = rgba(COLORS.edge, 0.04 + depth * depth * 0.32);
        ctx.beginPath();
        ctx.moveTo(pa.x, pa.y);
        ctx.lineTo(pb.x, pb.y);
        ctx.stroke();
      }

      // nucleo (o motor de decisao) e o escudo em volta
      const coreR = R * 0.2;
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR * (2.2 + flash * 1.4));
      glow.addColorStop(0, `rgba(235,245,255,${(0.85 + flash * 0.15).toFixed(3)})`);
      glow.addColorStop(0.25, `rgba(120,185,255,${(0.55 + flash * 0.3).toFixed(3)})`);
      glow.addColorStop(1, "rgba(51,140,237,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR * (2.2 + flash * 1.4), 0, Math.PI * 2);
      ctx.fill();
      for (let ring = 0; ring < 2; ring++) {
        const tilt = ring ? 1.1 : -0.5;
        const spin = frame * (ring ? 0.012 : -0.009);
        for (let i = 0; i < 48; i++) {
          const a = (i / 48) * Math.PI * 2 + spin;
          const p = project([Math.cos(a) * 0.42, Math.sin(a) * 0.42 * Math.sin(tilt), Math.sin(a) * 0.42 * Math.cos(tilt)], R, cx, cy);
          ctx.fillStyle = rgba(ring ? COLORS.app : COLORS.allow, 0.15 + p.depth * 0.55);
          ctx.beginPath();
          ctx.arc(p.x, p.y, 1.1 + p.depth * 1.1, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // nos
      pts.forEach((p, i) => {
        const c = COLORS[kinds[i]];
        const r = (kinds[i] === "pessoa" ? 1.6 : 2.3) * (0.55 + p.depth * 0.9);
        if (p.depth > 0.62) {
          ctx.fillStyle = rgba(c, 0.12 * p.depth);
          ctx.beginPath();
          ctx.arc(p.x, p.y, r * 3.2, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.fillStyle = rgba(c, 0.25 + p.depth * 0.75);
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
        ctx.fill();
      });

      // pedidos de acesso a caminho do nucleo
      const shield = 0.42;
      for (let i = packets.length - 1; i >= 0; i--) {
        const k = packets[i];
        k.t += (dt / 1000) * k.speed;
        const o = unit[k.from];
        // de 1 (no) ate 0 (nucleo); os negados param no escudo e voltam
        let s = 1 - k.t;
        if (k.deny && s <= shield && !k.bounced) {
          k.bounced = true;
          k.t = 1 - shield;
          const at = project([o[0] * shield, o[1] * shield, o[2] * shield], R, cx, cy);
          sparks.push({ x: at.x, y: at.y, life: 1 });
        }
        if (k.bounced) s = shield + (k.t - (1 - shield)) * 1.4;
        if ((!k.deny && s <= 0.06) || (k.bounced && s >= 1.05)) {
          if (!k.deny) flash = Math.min(1, flash + 0.35);
          packets.splice(i, 1);
          continue;
        }
        const p = project([o[0] * s, o[1] * s, o[2] * s], R, cx, cy);
        k.trail.push([p.x, p.y]);
        if (k.trail.length > 9) k.trail.shift();
        const c = k.bounced ? COLORS.deny : COLORS.allow;
        for (let j = 1; j < k.trail.length; j++) {
          ctx.strokeStyle = rgba(c, (j / k.trail.length) * 0.55);
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(k.trail[j - 1][0], k.trail[j - 1][1]);
          ctx.lineTo(k.trail[j][0], k.trail[j][1]);
          ctx.stroke();
        }
        ctx.fillStyle = rgba(k.bounced ? COLORS.deny : [200, 228, 255], 0.95);
        ctx.beginPath();
        ctx.arc(p.x, p.y, 2.2 * p.f, 0, Math.PI * 2);
        ctx.fill();
      }

      // faiscas onde o escudo barrou alguem
      for (let i = sparks.length - 1; i >= 0; i--) {
        const sp = sparks[i];
        sp.life -= dt / 700;
        if (sp.life <= 0) {
          sparks.splice(i, 1);
          continue;
        }
        ctx.strokeStyle = rgba(COLORS.deny, sp.life * 0.8);
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, 3 + (1 - sp.life) * 14, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    function tick(now) {
      if (!running) return;
      const dt = Math.min(48, now - last);
      last = now;
      frame += dt / 16.7;
      yaw += dt * 0.00011;
      lookX += (aimX - lookX) * 0.04;
      lookY += (aimY - lookY) * 0.04;
      flash *= 0.94;
      spawnIn -= dt;
      if (spawnIn <= 0 && packets.length < 28) {
        spawn();
        spawnIn = 170 + Math.random() * 160;
      }
      draw(dt);
      requestAnimationFrame(tick);
    }

    const onPointer = (e) => {
      aimX = ((e.clientX / window.innerWidth) - 0.5) * 0.7;
      aimY = ((e.clientY / window.innerHeight) - 0.5) * 0.35;
    };
    const onVisibility = () => {
      if (reduced) return;
      if (document.hidden) running = false;
      else if (!running) {
        running = true;
        last = performance.now();
        requestAnimationFrame(tick);
      }
    };

    resize();
    window.addEventListener("resize", resize);
    if (reduced) {
      // um quadro parado, com alguns pedidos no caminho para a cena fazer sentido
      for (let i = 0; i < 14; i++) {
        spawn();
        packets[i].t = Math.random() * 0.5;
      }
      draw(0);
    } else {
      window.addEventListener("pointermove", onPointer, { passive: true });
      document.addEventListener("visibilitychange", onVisibility);
      requestAnimationFrame(tick);
    }

    return () => {
      running = false;
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }

  window.Z.scene3d = scene3d;
})();
