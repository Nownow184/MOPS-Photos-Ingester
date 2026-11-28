/* Service worker that adds COOP/COEP to every same-origin response so a static host that cannot send
 * those headers (GitHub Pages) can still give the page SharedArrayBuffer (needed by the multi-thread ffmpeg n9.0.2 core).
 * Same technique as the coi-serviceworker project (MIT); minimal re-implementation. Registered by index.html. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  const r = e.request;
  if (r.cache === 'only-if-cached' && r.mode !== 'same-origin') { return; }
  e.respondWith(fetch(r).then((resp) => {
    if (resp.status === 0) { return resp; }
    const h = new Headers(resp.headers);
    h.set('Cross-Origin-Embedder-Policy', 'require-corp');
    h.set('Cross-Origin-Opener-Policy', 'same-origin');
    h.set('Cross-Origin-Resource-Policy', 'same-origin');
    return new Response(resp.body, { status: resp.status, statusText: resp.statusText, headers: h });
  }).catch((err) => { console.error(err); return Response.error(); }));
});
