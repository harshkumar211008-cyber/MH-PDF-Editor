const cacheName='mh-editor-mobile-6';
const files=['./','./index.html','./style.css','./app.js','./scan.js','./usb.js','./icons.js','./manifest.webmanifest','./icon.png','./logo.png','./logo-inverse.png','./symbol.png','./vendor/lib.js','./vendor/pdf.mjs','./vendor/worker.mjs'];
self.addEventListener('install',e=>e.waitUntil(caches.open(cacheName).then(c=>c.addAll(files.map(path=>new Request(path,{cache:'reload'})))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
  for(const key of await caches.keys())if(key.startsWith('mh-editor-')&&key!==cacheName)await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener('fetch',e=>{
  if(e.request.method==='GET'&&e.request.url.startsWith(self.registration.scope)){
    e.respondWith(caches.open(cacheName).then(async c=>(await c.match(e.request,{ignoreSearch:true}))||fetch(e.request)));
  }
});