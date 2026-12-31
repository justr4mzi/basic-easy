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
let state=read(),limit=30,timer,serial=0,shownDay='';
const pad=n=>String(n).padStart(2,'0');
const day=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
const fmt=(d,opts={dateStyle:'medium'})=>new Date(d+'T12:00:00').toLocaleDateString('fr-FR',opts);
function notice(text){
  clearTimeout(timer);$('status').hidden=false;$('status').textContent=text;
  timer=setTimeout(()=>$('status').hidden=true,7500);
}
function save(){
  try{localStorage.setItem(store,JSON.stringify(state));return true}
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
$('install').onclick=()=>$('help').showModal();
if(matchMedia('(display-mode: standalone)').matches||navigator.standalone)$('install').hidden=true;
function el(tag,text){
  const e=document.createElement(tag);e.textContent=text;return e;
}
function rows(){
  return [...state.manual,...(state.profile?.visits||[])].sort((a,b)=>(b[0]+b[1]).localeCompare(a[0]+a[1]));
}
function list(target,items,editable=false){
  target.replaceChildren();
  if(!items.length)target.append(el('p','Aucune visite à afficher.'));
  for(const v of items){
    const [date,hour,club]=v,entry=el('div',''),name=el('div','');
    entry.className='entry';
    const manual=state.manual.includes(v);
    name.append(el('b',club||'Club non précisé'),el('small',fmt(date)+(manual?' · ajout manuel':'')));
    entry.append(name,el('time',hour||'—'));
    if(manual&&editable){
      const remove=el('button','×');remove.setAttribute('aria-label','Supprimer la visite');
      remove.onclick=()=>{if(confirm('Supprimer cette visite ?')){state.manual=state.manual.filter(x=>x!==v);save();render()}};
      entry.append(remove);
    }
    target.append(entry);
  }
}
function historyList(){
  const query=$('search').value.toLowerCase().trim();
  const selected=rows().filter(([d,,club])=>d.startsWith($('period').value)&&club.toLowerCase().includes(query));
  $('count').textContent=selected.length+' visite'+(selected.length===1?'':'s');
  list($('visits'),selected.slice(0,limit),true);$('more').hidden=selected.length<=limit;
}
function render(){
  const p=state.profile,visits=rows(),now=new Date(),today=day(now);
  shownDay=today;
  $('start').hidden=!!p;
  $('plan').textContent=p?.plan||'Mon carnet';
  $('hello').textContent=p?.name?'Bonjour '+p.name:'Mes entraînements';
  $('club').textContent=p?.club||'Retrouve tes visites et ton QR d’entrée au club.';
  $('details').textContent=p?[p.name,p.plan,p.club,p.since?'Abonnement depuis le '+fmt(p.since):'', p.card?'Carte '+p.card:'', 'Données du '+new Date(p.updated).toLocaleString('fr-FR'),state.source?'Synchronisation via le PC':'Copie ponctuelle'].filter(Boolean).join(' · '):'Aucun compte importé.';
  $('sync').hidden=!state.source;
  $('rules').textContent=/ultimate/i.test(p?.plan||'')?'Ultimate en France : un ami à chaque entraînement.':'En France : Ultimate, un ami à chaque séance. Premium, une fois par semaine ou à chaque séance si inscrit avant le 17 décembre 2024. Vérifie ton contrat.';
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
  const old=$('period').value;
  $('period').replaceChildren(new Option('Toutes les dates',''));
  for(const m of new Set(visits.map(v=>v[0].slice(0,7))))$('period').add(new Option(fmt(m+'-01',{month:'long',year:'numeric'}),m));
  $('period').value=old;if($('period').selectedIndex<0)$('period').selectedIndex=0;
  historyList();
  if(!$('qr').hidden)drawQr();
}
$('more').onclick=()=>{limit+=30;historyList()};
$('search').oninput=$('period').onchange=()=>{limit=30;historyList()};
$('openAdd').onclick=()=>{
  const now=new Date();
  $('date').value=$('date').max=day(now)+'T'+pad(now.getHours())+':'+pad(now.getMinutes());
  $('gym').value=state.profile?.club||'';$('add').showModal();
};
$('form').onsubmit=e=>{
  e.preventDefault();const gym=$('gym').value.trim();if(!gym)return;
  state.manual.push([...$('date').value.split('T'),gym]);$('add').close();
  $('search').value=$('period').value='';save();render();
};
const decode=s=>Uint8Array.from(atob(s.replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
function switchManual(p){
  const before=state.profile?.card,after=p.card;
  if(!before||!after||before===after)return;
  if(state.manual.length)state.others[before]=state.manual;
  state.manual=Object.hasOwn(state.others,after)?state.others[after]:[];
  delete state.others[after];
}
async function load(fragment,refresh=false){
  const id=++serial;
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
    if(!refresh&&state.profile&&fragment!==state.source&&!confirm('Remplacer les données importées sur cet appareil ?'))return;
    switchManual(p);state.profile=p;state.source=mode==='g'?fragment:null;qrGuid='';
    const saved=save();render();
    if(!refresh)tab('qr');
    if(saved)notice('Carnet mis à jour · '+p.visits.length+' visites importées.');
    else notice('Carnet affiché, mais non enregistré : stockage plein ou bloqué. Garde ton lien privé.');
  }catch{
    // Le lien a déjà quitté la barre d'adresse : on le remet dans Compte pour réessayer.
    if(serial===id&&!refresh)$('private').value=base+'#'+fragment;
    if(serial===id)notice(refresh?'Actualisation impossible. La dernière copie reste disponible.':'Import impossible. Vérifie le lien complet, ta connexion et la version de ton navigateur.');
  }
}
function readHash(){
  const hash=location.hash.slice(1);
  if(hash){history.replaceState(null,'',base);load(hash)}
  else if(state.source&&navigator.onLine)load(state.source,true);
}
window.addEventListener('hashchange',readHash);
$('load').onclick=()=>{
  const text=$('private').value.trim();$('private').value='';
  if(!text.startsWith(base+'#'))return notice('Utilise le lien privé complet de Basic Easy.');
  load(text.slice(base.length+1));
};
$('sync').onclick=()=>load(state.source,true);
$('clean').onclick=()=>{
  if(confirm('Supprimer le profil, le lien et toutes les visites de ce navigateur ?')){
    serial++;localStorage.removeItem(store);localStorage.removeItem(store+'.illisible');location.replace(base);
  }
};
let invite='';
$('invite').oninput=()=>{invite='';$('output').hidden=true;$('inviteqr').replaceChildren()};
$('generate').onclick=()=>{
  try{
    const u=new URL($('invite').value.trim());
    if(u.protocol!=='https:'||u.port||u.username||u.password||!/(^|\.)basic-fit\.com$/.test(u.hostname)||
      /^(login|auth)\./.test(u.hostname)||/oauth|\/login|access_token|refresh_token|[?&#](code|state|token)=/i.test(u.href)||
      (u.pathname==='/'&&!u.search&&!u.hash)||u.href.length>1400)throw Error();
    const code=qrcode(0,'M');code.addData(u.href);code.make();
    $('inviteqr').innerHTML=code.createSvgTag(5,20);invite=u.href;$('output').hidden=false;
    $('output').scrollIntoView({block:'nearest'});
  }catch{notice('Utilise le lien d’inscription HTTPS donné par Basic-Fit (member.basic-fit.com/friends/…), pas une adresse de connexion.')}
};
async function share(url,copy=false){
  try{
    if(navigator.share&&!copy)await navigator.share({url});
    else{await navigator.clipboard.writeText(url);notice('Lien copié.')}
  }catch(e){if(e.name!=='AbortError')prompt('Copie ce lien :',url)}
}
$('copy').onclick=()=>share(invite,true);
$('share').onclick=()=>share(invite);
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
  const p=state.profile,box=$('qrbox'),info=$('qrinfo'),meta=$('qrmeta'),tools=$('qrtools'),time=$('qrtime');
  $('qrimport').hidden=!!(p&&p.card&&p.device);
  if(!p||!p.card||!p.device){
    box.replaceChildren();info.hidden=false;info.textContent='Importe ton lien privé pour afficher ton QR d’entrée. Il est calculé sur cet appareil, sans serveur.';
    meta.hidden=true;tools.hidden=true;time.hidden=true;return;
  }
  info.hidden=true;meta.hidden=false;tools.hidden=false;
  try{
    const payload=await gm2(p);
    const code=qrcode(0,'M');code.addData(payload);code.make();
    box.innerHTML=code.createSvgTag({cellSize:5,margin:20,scalable:true});
    meta.textContent='Carte '+p.card+' · nouveau code toutes les 5 secondes';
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
render();tab('qr');if(startNotice)notice(startNotice);readHash();
if('serviceWorker' in navigator){
  if(navigator.serviceWorker.controller)navigator.serviceWorker.addEventListener('controllerchange',
    ()=>notice('Nouvelle version prête : ferme puis rouvre Basic Easy.'));
  navigator.serviceWorker.register('./sw.js').catch(()=>{if($('status').hidden)notice('Mode hors ligne indisponible.')});
}