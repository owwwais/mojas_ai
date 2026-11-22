const cacheName='mirqab-shell-v2', paths=['/','/app.css','/app.js','/manifest.webmanifest','/icon192.png','/icon512.png','/alexandria-arabic.woff2','/yemen-map.png'];
self.addEventListener('install', e=>e.waitUntil(caches.open(cacheName).then(c=>c.addAll(paths)).then(()=>self.skipWaiting())));
self.addEventListener('activate', e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('mirqab-shell-')&&k!==cacheName).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method==='GET'&&u.origin===location.origin&&paths.includes(u.pathname))e.respondWith(fetch(e.request).catch(()=>caches.match(u.pathname)));});
