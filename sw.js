// La version change avec le contenu des fichiers : lance « python version.py » avant de publier.
const CACHE='basiceasy-40027fe54d71';
const FILES=['./','app.css','app.js','english.js','qr.js','mark.svg','wide.svg','icon-192.png','icon-512.png','desktop/archivo.woff2','manifest.webmanifest'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE)
  .then(c=>c.addAll(FILES.map(f=>new Request(f,{cache:'reload'})))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
  for(const name of await caches.keys())if(name.startsWith('basiceasy-')&&name!==CACHE)await caches.delete(name);
  await self.clients.claim();
})()));
self.addEventListener('fetch',e=>{
  if(e.request.method!=='GET'||!e.request.url.startsWith(self.registration.scope))return;
  e.respondWith(caches.open(CACHE).then(async c=>(await c.match(e.request,{ignoreSearch:true}))||fetch(e.request)));
});
