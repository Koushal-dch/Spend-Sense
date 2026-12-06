
const cacheName = 'keepaside-shell-1';
const shell = ['./','./index.html','./app.mjs','./categories.mjs','./mark.svg','./ledger.mjs','./store.mjs','./sync.mjs','./receipts.mjs','./styles.css','./manifest.webmanifest','./icon-192.png','./icon-512.png'];
self.addEventListener('install', event => event.waitUntil(caches.open(cacheName).then(async cache => { await cache.addAll(shell); await self.skipWaiting(); })));
self.addEventListener('activate', event => event.waitUntil((async () => {
  await Promise.all((await caches.keys()).filter(key => (key.startsWith('keepaside-shell-') || key.startsWith('rupeeweave-shell-')) && key !== cacheName).map(key => caches.delete(key)));
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  const scope = new URL(self.registration.scope);
  if (event.request.method !== 'GET' || url.origin !== scope.origin || !url.pathname.startsWith(scope.pathname)) return;
  const path = './' + url.pathname.slice(scope.pathname.length);
  if (!shell.includes(path)) return;
  event.respondWith(caches.open(cacheName).then(async cache => (await cache.match(path)) || fetch(event.request)));
});
