const offlineCache = "smartcampus-offline-v1";
const offlinePage = "/offline.html";

self.addEventListener("install", event => {
  event.waitUntil(caches.open(offlineCache).then(cache => cache.add(offlinePage)));
});

self.addEventListener("activate", event => {
  event.waitUntil(Promise.all([
    self.clients.claim(),
    caches.keys().then(keys => Promise.all(
      keys.filter(key => key.startsWith("smartcampus-offline-") && key !== offlineCache)
        .map(key => caches.delete(key))
    )),
  ]));
});

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.mode !== "navigate" || url.origin !== self.location.origin ||
      url.pathname.startsWith("/api/")) return;

  event.respondWith(fetch(event.request).catch(async () =>
    (await caches.match(offlinePage)) ?? Response.error()
  ));
});
