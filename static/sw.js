// Offline shell for Fishy?.
//
// Bump CACHE whenever a static file changes, otherwise installed phones keep
// serving the old copy.
//
// POST /check and POST /ocr are never intercepted and never cached: both
// depend on a live service and must not be replayed. GET /health is passed
// straight through so that asking it always reaches the host, which is the
// whole point of the warm-up request.

const CACHE = "fishy-v13";

const SHELL = [
  "/index.html",
  "/styles.css",
  "/app.js",
  "/check.js",
  "/nav.js",
  "/voice.js",
  "/verdict.js",
  "/i18n.js",
  "/manifest.json",
  "/offline.html",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/fonts/noto-sans-tamil.woff2",
  "/fonts/noto-sans-tamil-latin.woff2",
  "/fonts/inter-latin.woff2",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;

  // Never touch anything that is not a same-origin GET, and never /check.
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (
    url.origin !== self.location.origin ||
    url.pathname === "/check" ||
    url.pathname === "/health"
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/offline.html")),
    );
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) {
        return cached;
      }
      return fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      });
    }),
  );
});
