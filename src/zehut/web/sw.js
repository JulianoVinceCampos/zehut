/* Service worker do zehut: guarda so a casca estatica (HTML, CSS, JS, icones).
   A API nunca passa por cache: decisoes de acesso precisam ser sempre as do servidor. */
const V = "{{v}}";
const CACHE = `zehut-${V}`;
const SHELL = [
  "/",
  `/static/app.css?v=${V}`,
  `/static/js/core.js?v=${V}`,
  `/static/js/scene3d.js?v=${V}`,
  `/static/js/views-main.js?v=${V}`,
  `/static/js/views-iga.js?v=${V}`,
  `/static/js/views-pam.js?v=${V}`,
  `/static/js/views-admin.js?v=${V}`,
  `/static/js/guide.js?v=${V}`,
  `/static/js/main.js?v=${V}`,
  "/static/icone.svg",
  "/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("zehut-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // sempre da rede
  if (event.request.mode === "navigate") {
    // rede primeiro para a pagina: uma versao nova do servidor vale na hora
    event.respondWith(fetch(event.request).catch(() => caches.match("/")));
    return;
  }
  event.respondWith(caches.match(event.request).then((hit) => hit || fetch(event.request)));
});
