// La Piv' Hour — service worker : ouverture instantanée et hors connexion (page + fichiers fixes).
// Les données (bars, recherche) passent toujours par le réseau ; l'appli garde déjà sa propre copie locale.
const VERSION = 'piv-v3.2.0';
const FIXES = ['./', 'index.html', 'fonts.css', 'manifest.webmanifest', 'icons/logo.svg', 'icons/icon-192.png', 'icons/favicon-48.png',
  'fonts/DMSans-latin.woff2', 'fonts/Shrikhand-400-latin.woff2', 'fonts/DMMono-500-latin.woff2',
  'vendor/leaflet/leaflet.js', 'vendor/leaflet/leaflet.css'];
self.addEventListener('install', e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(FIXES)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== VERSION).map(n => caches.delete(n)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if(e.request.method !== 'GET' || u.origin !== location.origin) return;     // API, cartes, météo : réseau direct
  if(u.pathname.includes('/data/')){                                         // événements du jour : réseau d'abord, copie si hors ligne
    e.respondWith(fetch(e.request).then(r => { if(r.ok){ const c = r.clone(); caches.open(VERSION).then(x => x.put(e.request, c)); } return r; })
      .catch(() => caches.match(e.request)));
    return;
  }
  if(e.request.mode === 'navigate'){                                          // la page : réseau d'abord (toujours à jour), copie si hors ligne
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(VERSION).then(x => x.put('index.html', c)); return r; })
      .catch(() => caches.match('index.html')));
    return;
  }
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request).then(n => {
    if(n.ok){ const c = n.clone(); caches.open(VERSION).then(x => x.put(e.request, c)); } return n; })));
});
