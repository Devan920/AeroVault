const CACHE_NAME = "aerovault-shell-v11";
const SHELL_URLS = [
  "/",
  "/manifest.json",
  "/favicon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== CACHE_NAME)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") {
    return;
  }

  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Bypass service worker for binary/range streaming so video/audio seeking works natively.
  if (url.pathname.startsWith("/api/files/") && url.pathname.endsWith("/content")) {
    return;
  }

  // Always fetch API endpoints directly from network with no-store (never serve stale /api/files data).
  if (url.pathname.startsWith("/api/") || url.pathname === "/health") {
    event.respondWith(fetch(new Request(request, { cache: "no-store" })));
    return;
  }

  // Network-first (no HTTP cache) for HTML navigations so fresh builds load immediately.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(new Request(request, { cache: "no-store" }))
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put("/", copy)).catch(() => {});
          }
          return response;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  // Network-first for JS/CSS and static assets so browsers and Capacitor APK never stick on stale UI.
  event.respondWith(
    fetch(new Request(request, { cache: "no-cache" }))
      .then((response) => {
        if (response && response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy)).catch(() => {});
        }
        return response;
      })
      .catch(() => caches.match(request))
  );
});
