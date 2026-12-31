'use strict';
const $=id=>document.getElementById(id);
const base=new URL('./',location.href).href, store='basiceasy.v1';
// manual : ajouts du compte affiché ; others : ajouts des autres comptes, par numéro de carte.
const empty=()=>({manual:[],others:{},profile:null,source:null});
const isVisit=v=>Array.isArray(v)&&v.length===3&&v.every(s=>typeof s==='string')&&/^\d{4}-\d\d-\d\d$/.test(v[0]);
const isObject=o=>!!o&&typeof o==='object'&&!Array.isArray(o);
const isProfile=p=>isObject(p)&&!!p.updated&&Array.isArray(p.visits)&&p.visits.every(isVisit);
let startNotice='';
// Un stockage illisible ne doit jamais bloquer la page : on garde ce qui est valable
// et on met l'original de côté.
function read(){
  let raw=null;
  try{
    raw=localStorage.getItem(store);
    if(raw===null)return empty();
    const s=JSON.parse(raw);
    if(!isObject(s))throw Error();
    const clean=empty();
    if(Array.isArray(s.manual))clean.manual=s.manual.filter(isVisit);
    if(isProfile(s.profile))clean.profile=s.profile;
    if(clean.profile&&typeof s.source==='string')clean.source=s.source;
    if(isObject(s.others))for(const [card,list] of Object.entries(s.others))
      if(Array.isArray(list))clean.others[card]=list.filter(isVisit);
    return clean;
  }catch{
    startNotice='Données locales illisibles : réimporte ton lien privé.';
    try{if(raw)localStorage.setItem(store+'.illisible',raw)}catch{}
    return empty();
  }
}
let state=read(),timer,serial=0,shownDay='';
const pad=n=>String(n).padStart(2,'0');
const day=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
// -- Langue : celle du téléphone, ou celle choisie dans Compte. Les textes sont écrits en français.
let lang='fr';
try{lang=localStorage.getItem(store+'.langue')||''}catch{lang=''}
if(lang!=='fr'&&lang!=='en')lang=/^fr/i.test(navigator.language||'fr')?'fr':'en';
const locale=()=>lang==='en'?'en-GB':'fr-FR';
function t(text,...values){
  if(lang==='en'&&Object.hasOwn(english,text))text=english[text];
  return values.reduce((s,v,i)=>s.replaceAll(`{${i}}`,v),text);
}
if(lang==='en'){
  document.documentElement.lang='en';
  const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while(walk.nextNode()){
    const node=walk.currentNode,text=node.data.trim();
    if(text)node.data=node.data.replace(text,()=>t(text));
  }
}
$('lang').value=lang;
$('lang').onchange=()=>{try{localStorage.setItem(store+'.langue',$('lang').value)}catch{}location.reload()};
const fmt=(d,opts={dateStyle:'medium'})=>new Date(d+'T12:00:00').toLocaleDateString(locale(),opts);
function notice(text){
  clearTimeout(timer);$('status').hidden=false;$('status').textContent=t(text);
  timer=setTimeout(()=>$('status').hidden=true,7500);
}
function save(){
  try{localStorage.setItem(store,JSON.stringify(state));keepForIcon();return true}
  catch{notice('Stockage indisponible : les modifications ne seront pas conservées.');return false}
}
function tab(id){
  for(const s of document.querySelectorAll('section'))s.hidden=s.id!==id;
  for(const b of document.querySelectorAll('nav button'))b.setAttribute('aria-pressed',String(b.dataset.tab===id));
  window.scrollTo(0,0);
  qrWatch(id==='qr');
}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>tab(b.dataset.tab);
for(const b of document.querySelectorAll('[data-close]'))b.onclick=()=>b.closest('dialog').close();
// -- Écran d'accueil de l'iPhone : l'icône a sa propre mémoire, séparée de Safari.
// Safari recopie à l'ajout les cookies (iOS 17.2+) et l'adresse affichée : le compte passe chiffré
// dans un cookie, avec sa clé dans l'adresse (#k.), jamais envoyée au serveur. L'un sans l'autre
// ne sert à rien. Tant que l'aide « Installer » est ouverte, l'adresse contient tout (#i.).
const iphone=/iP(hone|ad|od)/.test(navigator.userAgent||'')||(/Macintosh/.test(navigator.userAgent||'')&&navigator.maxTouchPoints>1);
const standalone=matchMedia('(display-mode: standalone)').matches||!!navigator.standalone;
if(standalone)$('install').hidden=true;
if(!iphone){ // sur iPhone, le manifeste ferait oublier l'adresse affichée
  const manifest=document.createElement('link');manifest.rel='manifest';manifest.href='manifest.webmanifest';document.head.append(manifest);
}
const cookieTail='; path='+new URL(base).pathname+'; secure; samesite=strict; max-age=';
function encode(bytes){
  let text='';for(const b of bytes)text+=String.fromCharCode(b);
  return btoa(text).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
}
function packet(visits){
  const p=state.profile;if(!p?.card||!p.device)return '';
  const data={...p,visits:p.visits.slice(0,visits)};delete data.invite;delete data.friends;
  const bytes=new TextEncoder().encode(JSON.stringify({p:data,g:state.source}));
  return encode(bytes);
}
let iconTurn=0;
async function keepForIcon(){
  if(!iphone||standalone||$('help').open)return;
  const turn=++iconTurn,text=packet(0);if(!text)return;
  try{
    let key=localStorage.getItem(store+'.icone');
    if(!/^[\w-]{43}$/.test(key||'')){key=encode(crypto.getRandomValues(new Uint8Array(32)));localStorage.setItem(store+'.icone',key)}
    const k=await crypto.subtle.importKey('raw',decode(key),'AES-GCM',false,['encrypt']),iv=crypto.getRandomValues(new Uint8Array(12));
    const body=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},k,new TextEncoder().encode(text)));
    const value=encode([...iv,...body]);
    if(turn!==iconTurn||$('help').open||!state.profile||value.length>3500)return;
    document.cookie='basiceasy='+value+cookieTail+604800;
    history.replaceState(null,'',base+'#k.'+key);
  }catch{}
}
async function openCookie(key){
  try{
    const bytes=decode(/(?:^|; )basiceasy=([\w-]+)/.exec(document.cookie)[1]);
    const k=await crypto.subtle.importKey('raw',decode(key),'AES-GCM',false,['decrypt']);
    const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},k,bytes.slice(12));
    if(openIcon(new TextDecoder().decode(plain))&&state.source&&navigator.onLine)load(state.source,true);
  }catch{}
}
function openIcon(text){
  if(state.profile||!text)return false;
  try{
    const {p,g}=JSON.parse(new TextDecoder().decode(decode(text)));
    if(!isProfile(p)||!p.card||!p.device)return false;
    state.profile=p;state.source=typeof g==='string'&&g.startsWith('g.')?g:null;
    save();render();return true;
  }catch{return false}
}
$('install').onclick=()=>{
  const text=iphone&&packet(60);if(text)history.replaceState(null,'',base+'#i.'+text);
  $('help').showModal();
};
$('help').addEventListener('close',()=>{history.replaceState(null,'',base);keepForIcon()});
function el(tag,text){
  const e=document.createElement(tag);e.textContent=typeof text==='string'?t(text):text;return e;
}
function rows(){
  return [...state.manual,...(state.profile?.visits||[])].sort((a,b)=>(b[0]+b[1]).localeCompare(a[0]+a[1]));
}
function list(target,items){
  target.replaceChildren();
  if(!items.length)target.append(el('p','Aucune visite à afficher.'));
  for(const v of items){
    const [date,hour,club]=v,entry=el('div',''),name=el('div','');
    entry.className='entry';
    const manual=state.manual.includes(v);
    name.append(el('b',club||'Club non précisé'),el('small',fmt(date)+(manual?' · '+t('ajout manuel'):'')));
    entry.append(name,el('time',hour||'—'));
    target.append(entry);
  }
}
function render(){
  const p=state.profile,visits=rows(),now=new Date(),today=day(now);
  shownDay=today;
  $('start').hidden=!!p;
  $('plan').textContent=p?.plan||t('Mon carnet');
  $('hello').textContent=p?.name?t('Bonjour {0}',p.name):t('Mes entraînements');
  $('club').textContent=p?.club||t('Retrouve tes visites et ton QR d’entrée au club.');
  $('details').textContent=p?[p.name,p.plan,p.club,p.since?t('Abonnement depuis le {0}',fmt(p.since)):'', p.card?t('Carte {0}',p.card):'', t('Données du {0}',new Date(p.updated).toLocaleString(locale())),t(state.source?'Synchronisation via le PC':'Copie ponctuelle')].filter(Boolean).join(' · '):t('Aucun compte importé.');
  $('sync').hidden=!state.source;
  const monday=new Date(now);monday.setDate(now.getDate()-(now.getDay()+6)%7);
  $('monthly').textContent=visits.filter(v=>v[0].startsWith(today.slice(0,7))).length;
  $('weekly').textContent=visits.filter(v=>v[0]>=day(monday)&&v[0]<=today).length;
  $('total').textContent=visits.length;
  const days=Array.from({length:7},(_,i)=>{const d=new Date(now);d.setDate(now.getDate()+i-6);return day(d)});
  const counts=days.map(d=>visits.filter(v=>v[0]===d).length);
  $('graph').replaceChildren();
  days.forEach((d,i)=>{
    const bar=el('div',counts[i]),fill=el('i','');
    fill.style.height=(6+72*counts[i]/Math.max(...counts,1))+'px';
    bar.append(fill,fmt(d,{weekday:'short'}));$('graph').append(bar);
  });
  list($('recent'),visits.slice(0,3));
  if(!$('qr').hidden)drawQr();
}
// -- Rappels : 3 heures entre deux entrées, 15 minutes entre deux gourdes. Tout reste sur le téléphone.
const pauses={entered:[180,'Je suis entré','Prochaine entrée à {0}'],drank:[15,'Gourde remplie','Prochaine gourde à {0}']};
function readPauses(){
  try{const p=JSON.parse(localStorage.getItem(store+'.pauses'));return isObject(p)&&p.card===state.profile?.card?p:{}}catch{return {}}
}
function pauseEnd(id){
  const now=Date.now();let start=Number(readPauses()[id])||0;
  if(id==='entered')for(const v of (state.profile?.visits||[]).slice(0,5)){ // entrée déjà connue du PC
    const at=Date.parse(v[0]+'T'+v[1]);if(at<=now&&at>start)start=at;
  }
  const end=start+pauses[id][0]*60000;
  return start<=now&&end>now?end:0;
}
function drawPauses(){
  $('pauses').hidden=!state.profile?.card;
  for(const [id,[,label,active]] of Object.entries(pauses)){
    const end=pauseEnd(id);
    $(id).textContent=end?t(active,new Date(end).toLocaleTimeString(locale(),{hour:'2-digit',minute:'2-digit'})):t(label);
    $(id).classList.toggle('on',!!end);
  }
}
for(const id of Object.keys(pauses))$(id).onclick=()=>{
  if(pauseEnd(id)&&!confirm(t('Recommencer le compte à partir de maintenant ?')))return;
  try{localStorage.setItem(store+'.pauses',JSON.stringify({...readPauses(),card:state.profile?.card,[id]:Date.now()}))}catch{notice('Stockage indisponible : les modifications ne seront pas conservées.')}
  drawPauses();
};
const decode=s=>Uint8Array.from(atob(s.replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
function switchManual(p){
  const before=state.profile?.card,after=p.card;
  if(!before||!after||before===after)return;
  if(state.manual.length)state.others[before]=state.manual;
  state.manual=Object.hasOwn(state.others,after)?state.others[after]:[];
  delete state.others[after];
}
let loaded=0;
async function load(fragment,refresh=false,quiet=false){
  const id=++serial;loaded=Date.now();
  try{
    const [mode,key,body,extra]=fragment.split('.');
    if(extra!==undefined||!['s','g'].includes(mode)||!key||key.length!==43||!body)throw Error();
    let data=body;
    if(mode==='g'){
      if(!/^[a-f0-9]{32}$/.test(body))throw Error();
      const res=await fetch('https://api.github.com/gists/'+body,{cache:'no-store',credentials:'omit',signal:AbortSignal.timeout(15000)});
      if(!res.ok)throw Error();
      data=(await res.json()).files['carnet.enc'].content;
    }
    if(data.length>1500000)throw Error();
    const bytes=decode(data);
    const k=await crypto.subtle.importKey('raw',decode(key),'AES-GCM',false,['decrypt']);
    const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},k,bytes.slice(12));
    const stream=new Blob([plain]).stream().pipeThrough(new DecompressionStream('gzip'));
    const p=await new Response(stream).json();
    if(!isProfile(p))throw Error();
    if(serial!==id)return;
    if(!refresh&&state.profile&&fragment!==state.source&&!confirm(t('Remplacer les données importées sur cet appareil ?')))return;
    const same=quiet&&state.profile?.updated===p.updated;
    switchManual(p);state.profile=p;state.source=mode==='g'?fragment:null;qrGuid='';
    const saved=save();render();
    if(!refresh)tab('qr');
    if(same&&saved)return;
    if(saved)notice(t('Carnet mis à jour · {0} visites importées.',p.visits.length));
    else notice('Carnet affiché, mais non enregistré : stockage plein ou bloqué. Garde ton lien privé.');
  }catch{
    // Le lien a déjà quitté la barre d'adresse : on le remet dans Compte pour réessayer.
    if(serial===id&&!refresh)$('private').value=base+'#'+fragment;
    if(serial===id)notice(refresh?'Actualisation impossible. La dernière copie reste disponible.':'Import impossible. Vérifie le lien complet, ta connexion et la version de ton navigateur.');
  }
}
function readHash(){
  const hash=location.hash.slice(1);
  if(hash.startsWith('k.')){
    if(standalone)history.replaceState(null,'',base);
    if(iphone&&standalone&&!state.profile)return openCookie(hash.slice(2));
  }else if(hash.startsWith('i.')){ // ouverture depuis l'icône : ne sert que si sa mémoire est vide
    history.replaceState(null,'',base);openIcon(hash.slice(2));
  }else if(hash){history.replaceState(null,'',base);return load(hash)}
  if(state.source&&navigator.onLine)load(state.source,true,true);
}
window.addEventListener('hashchange',readHash);
$('load').onclick=()=>{
  const text=$('private').value.trim();$('private').value='';
  if(!text.startsWith(base+'#'))return notice('Utilise le lien privé complet de Basic Easy.');
  load(text.slice(base.length+1));
};
$('sync').onclick=()=>load(state.source,true);
$('clean').onclick=()=>{
  if(confirm(t('Supprimer le profil, le lien et toutes les visites de ce navigateur ?'))){
    serial++;state=empty();document.cookie='basiceasy='+cookieTail+0;localStorage.removeItem(store);localStorage.removeItem(store+'.icone');localStorage.removeItem(store+'.pauses');localStorage.removeItem(store+'.illisible');location.replace(base);
  }
};
async function share(url){
  try{
    if(navigator.share)await navigator.share({url});
    else{await navigator.clipboard.writeText(url);notice('Lien copié.')}
  }catch(e){if(e.name!=='AbortError')prompt(t('Copie ce lien :'),url)}
}
$('public').onclick=()=>share(base);

// -- QR d'entrée : même format GM2 que l'application officielle, calculé ici.
let qrTimer=0,qrGuid='',qrWake=null,qrFull=false;
function newGuid(){
  const a=crypto.getRandomValues(new Uint8Array(3));
  return Array.from(a,b=>String.fromCharCode(65+b%26)).join('');
}
async function gm2(p){
  if(!qrGuid)qrGuid=newGuid();
  const iat=Math.floor(Date.now()/1000)-3;
  const buf=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(p.card+qrGuid+iat+p.device));
  let hash='';for(const b of new Uint8Array(buf))hash+=b.toString(16).padStart(2,'0');
  return 'GM2:'+p.card+':'+qrGuid+':'+iat+':'+hash.slice(-8).toUpperCase();
}
async function drawQr(){
  drawPauses();
  const p=state.profile,box=$('qrbox'),info=$('qrinfo'),meta=$('qrmeta'),tools=$('qrtools'),time=$('qrtime');
  $('qrimport').hidden=!!(p&&p.card&&p.device);
  if(!p||!p.card||!p.device){
    box.replaceChildren();info.hidden=false;info.textContent=t(iphone&&standalone?'Ton compte n’a pas suivi depuis Safari. Colle ton lien privé une fois : l’icône le gardera.':'Importe ton lien privé pour afficher ton QR d’entrée. Il est calculé sur cet appareil, sans serveur.');
    meta.hidden=true;tools.hidden=true;time.hidden=true;return;
  }
  info.hidden=true;meta.hidden=false;tools.hidden=false;
  try{
    const payload=await gm2(p);
    const code=qrcode(0,'M');code.addData(payload);code.make();
    box.innerHTML=code.createSvgTag({cellSize:5,margin:20,scalable:true});
    meta.textContent=t('Carte {0} · nouveau code toutes les 5 secondes',p.card);
    time.hidden=false;time.replaceChildren(el('i',''));  // relance la barre de 5 secondes
  }catch{
    time.hidden=true;box.replaceChildren(el('p','QR indisponible sur cet appareil. Réessaie après un rechargement de la page.'));
  }
}
async function wake(){
  if(!navigator.wakeLock||(qrWake&&!qrWake.released))return;
  try{
    // Le navigateur libère le verrou quand la page passe en arrière-plan.
    const lock=await navigator.wakeLock.request('screen');
    if($('qr').hidden||(qrWake&&!qrWake.released))lock.release();
    else qrWake=lock;
  }catch{}
}
function sleep(){
  try{qrWake&&qrWake.release()}catch{}
  qrWake=null;
}
function qrWatch(on){
  clearInterval(qrTimer);qrTimer=0;
  if(on){drawQr();qrTimer=setInterval(drawQr,5000);wake()}
  else{if(qrFull)setFull(false);sleep()}
}
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)return;
  if(shownDay!==day(new Date()))render();
  if(!$('qr').hidden){drawQr();wake()}
  if(state.source&&navigator.onLine&&Date.now()-loaded>120000)load(state.source,true,true); // retour sur l'application
});
const fullElement=()=>document.fullscreenElement||document.webkitFullscreenElement;
async function setFull(on){
  qrFull=on;document.body.classList.toggle('fs',on);window.scrollTo(0,0);
  if(on)wake();
  // Sans API Fullscreen, ou si elle refuse, la classe fs assure seule l'affichage.
  try{
    const s=$('qr');
    if(on)await (s.requestFullscreen||s.webkitRequestFullscreen)?.call(s);
    else if(fullElement())await (document.exitFullscreen||document.webkitExitFullscreen)?.call(document);
  }catch{}
}
$('qrfs').onclick=()=>setFull(true);
$('qrstop').onclick=()=>setFull(false);
for(const name of ['fullscreenchange','webkitfullscreenchange'])document.addEventListener(name,()=>{
  if(!fullElement()&&qrFull)setFull(false);
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&qrFull)setFull(false)});
// Deux onglets ouverts : l'un ne doit pas écraser les ajouts de l'autre.
window.addEventListener('storage',e=>{if(e.key===store||e.key===null){state=read();render()}});
render();tab('qr');if(startNotice)notice(startNotice);readHash();keepForIcon();
if('serviceWorker' in navigator){
  if(navigator.serviceWorker.controller)navigator.serviceWorker.addEventListener('controllerchange',
    ()=>notice('Nouvelle version prête : ferme puis rouvre Basic Easy.'));
  navigator.serviceWorker.register('./sw.js').catch(()=>{if($('status').hidden)notice('Mode hors ligne indisponible.')});
}