// Tests de app.js avec Node.js 20+ : node --test test_app.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import vm from 'node:vm';

const code=['qr.js','english.js','app.js'].map(f=>readFileSync(new URL(f,import.meta.url),'utf8')).join('\n;');
const html=readFileSync(new URL('index.html',import.meta.url),'utf8');
const wait=(ms=10)=>new Promise(r=>setTimeout(r,ms));

class El{
  constructor(tag,hidden=false){Object.assign(this,{tag,hidden,children:[],style:{},dataset:{},value:'',textContent:'',attrs:{}});
    const set=new Set();this.classList={toggle:(c,on)=>on?set.add(c):set.delete(c),remove:c=>set.delete(c),contains:c=>set.has(c)}}
  append(...x){this.children.push(...x)} replaceChildren(...x){this.children=x} add(x){this.children.push(x)}
  addEventListener(n,f){this['on'+n]=f} setAttribute(k,v){this.attrs[k]=v} scrollIntoView(){} showModal(){} close(){}
  get selectedIndex(){return 0} set selectedIndex(v){}
}
function page({language='fr-FR',store={},stored=null,full=false,answer=true,iphone=false,standalone=false,jar=new Map(),hash=''}={}){
  const ids={},data=new Map(stored===null?[]:[['basiceasy.v1',stored]]),_=Object.entries(store).forEach(([k,v])=>data.set(k,v)),docEvents={},winEvents={},locks=[];
  for(const [,tag,id] of html.matchAll(/<(\w+)[^>]*\bid="([^"]+)"/g))ids[id]=new El(tag);
  const sections=['home','qr','settings'].map(id=>{const e=ids[id];e.id=id;e.hidden=id!=='qr';return e});
  const box={full};
  const location={href:'https://exemple.test/app/'+hash,get hash(){return new URL(this.href).hash},replace(u){this.href=u}};
  const document={head:new El('head'),
    get cookie(){const at=new URL(location.href).pathname;return [...jar].filter(([,c])=>at.startsWith(c.path)).map(([k,c])=>k+'='+c.value).join('; ')},
    set cookie(t){const [,k,value,path,age]=/^(\w+)=([^;]*); path=([^;]+);.* max-age=(\d+)/.exec(t);+age?jar.set(k,{value,path}):jar.delete(k)},
    hidden:false,body:new El('body'),documentElement:{},createTreeWalker:()=>({nextNode:()=>false}),getElementById:id=>{assert.ok(ids[id],'id absent de index.html : '+id);return ids[id]},
    createElement:t=>new El(t),querySelectorAll:s=>s==='section'?sections:[],addEventListener:(n,f)=>(docEvents[n]??=[]).push(f)};
  const window={scrollTo(){},addEventListener:(n,f)=>(winEvents[n]??=[]).push(f)};
  const ctx=vm.createContext({NodeFilter:{SHOW_TEXT:4},document,window,console,URL,Blob,Response,TextEncoder,DecompressionStream,Uint8Array,TextDecoder,crypto,atob,btoa,AbortSignal,
    setTimeout:()=>0,clearTimeout(){},setInterval:(f,ms)=>{box.every=ms;return 1},clearInterval(){},confirm:()=>answer,prompt(){},matchMedia:()=>({matches:false}),
    history:{replaceState(a,b,u){location.href=new URL(u,location.href).href}},location,fetch:async()=>{throw Error('réseau coupé')},
    Option:class{constructor(t,v){this.text=t;this.value=v}},
    navigator:{language,onLine:true,standalone,userAgent:iphone?'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)':'',wakeLock:{request:async()=>{const l={released:false,release(){this.released=true}};locks.push(l);return l}}},
    localStorage:{getItem:k=>data.get(k)??null,setItem:(k,v)=>{if(box.full)throw Error('plein');data.set(k,v)},removeItem:k=>data.delete(k)}});
  vm.runInContext(code,ctx);
  return {jar,location,ids,data,locks,document,box,run:s=>vm.runInContext(s,ctx),
    state:()=>JSON.parse(vm.runInContext('JSON.stringify(state)',ctx)),
    fire:(n,e={})=>(docEvents[n]||[]).forEach(f=>f(e)),fireWin:(n,e={})=>(winEvents[n]||[]).forEach(f=>f(e))};
}
const profile=(card,visits=[])=>({name:'Test '+card,plan:'Premium',club:'Lyon',card,device:'J'+'0'.repeat(36),since:'',updated:'2026-12-31T10:00:00+01:00',visits});
async function link(p){
  const b64=a=>Buffer.from(a).toString('base64url');
  const raw=crypto.getRandomValues(new Uint8Array(32)),iv=crypto.getRandomValues(new Uint8Array(12));
  const zip=await new Response(new Blob([JSON.stringify(p)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();
  const key=await crypto.subtle.importKey('raw',raw,'AES-GCM',false,['encrypt']);
  const body=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,zip);
  return 's.'+b64(raw)+'.'+b64(Buffer.concat([iv,Buffer.from(body)]));
}
const open=async(p,data)=>p.run(`load(${JSON.stringify(await link(data))})`);

test('import du lien privé',async()=>{
  const p=page();await open(p,profile('V1',[['2026-12-01','10:00','Lyon']]));
  assert.equal(p.ids.total.textContent,1);assert.match(p.ids.status.textContent,/1 visites importées/);
  assert.equal(JSON.parse(p.data.get('basiceasy.v1')).profile.card,'V1');
});
test('un stockage corrompu ne bloque pas la page',()=>{
  for(const stored of ['{corrompu','null','[]','{"manual":3,"profile":{"visits":null}}']){
    const p=page({stored});p.run("tab('settings')");
    assert.equal(p.ids.settings.hidden,false);assert.deepEqual(p.state().manual,[]);
  }
  assert.equal(page({stored:'{corrompu'}).data.get('basiceasy.v1.illisible'),'{corrompu');
});
test('les données de la version 0.1 sont conservées',()=>{
  const old={manual:[['2026-12-02','18:00','Paris']],profile:profile('V1',[['2026-12-01','10:00','Lyon']]),source:null};
  const p=page({stored:JSON.stringify(old)});
  assert.equal(p.ids.total.textContent,2);assert.equal(p.state().profile.card,'V1');
});
test('les ajouts manuels ne se mélangent pas entre comptes',async()=>{
  const p=page(),a=[['2026-12-02','18:00','Club de A']];
  p.run(`state.manual=${JSON.stringify(a)}`);
  await open(p,profile('V1'));assert.deepEqual(p.state().manual,a);
  await open(p,profile('V2'));assert.deepEqual(p.state().manual,[]);
  await open(p,profile('V1'));assert.deepEqual(p.state().manual,a);
  await open(p,profile('V1'));assert.deepEqual(p.state().manual,a);
});
test('un échec de sauvegarde reste visible',async()=>{
  const p=page({full:true});await open(p,profile('V1'));
  assert.match(p.ids.status.textContent,/non enregistré/);
});
test('un lien qui échoue peut être réessayé',async()=>{
  const p=page(),fragment='g.'+'A'.repeat(43)+'.'+'f'.repeat(32);
  await p.run(`load('${fragment}')`);
  assert.equal(p.ids.private.value,'https://exemple.test/app/#'+fragment);
});
test('la page s’ouvre sur le QR, renouvelé toutes les 5 secondes',async()=>{
  const vide=page();await wait();
  assert.equal(vide.ids.qr.hidden,false);assert.equal(vide.ids.home.hidden,true);assert.equal(vide.ids.qrimport.hidden,false);
  const p=page({stored:JSON.stringify({manual:[],profile:profile('V1'),source:null})});await wait();
  assert.match(p.ids.qrbox.innerHTML,/^<svg/);assert.equal(p.ids.qrimport.hidden,true);assert.equal(p.box.every,5000);
  await open(p,profile('V2'));assert.equal(p.ids.qr.hidden,false);
});
test('les amis ne figurent plus sur le site',async()=>{
  const p=page({iphone:true});await open(p,{...profile('V1'),invite:'https://member.basic-fit.com/friends/x',friends:[{id:'1',name:'Léa'}]});
  assert.ok(!/data-tab="friend"|Inviter/.test(html));
  const kept=JSON.parse(Buffer.from(p.run('packet(60)'),'base64url').toString());
  assert.equal(kept.p.card,'V1');assert.equal(kept.p.friends,undefined);assert.equal(kept.p.invite,undefined);
});
test('iPhone : l’icône de l’écran d’accueil garde le compte',async()=>{
  const safari=page({iphone:true});await open(safari,{...profile('V1',[['2026-12-01','10:00','Lyon']]),name:'Léa'});
  assert.equal(safari.document.head.children.length,0);       // pas de manifeste sur iPhone
  for(let i=0;i<100&&!safari.location.hash.startsWith('#k.');i++)await wait(); // chiffrement plus lent sur un PC chargé
  const address=safari.location.hash;assert.match(address,/^#k\.[\w-]{43}$/);
  assert.ok(!Buffer.from([...safari.jar][0][1].value,'base64url').toString().includes('V1')); // illisible sans la clé
  assert.equal(page({iphone:true,hash:address}).state().profile,null);                        // lien partagé à un ami : vide
  const direct=page({iphone:true,standalone:true,hash:address,jar:new Map(safari.jar)});await wait(30);   // Partager, sans « Installer »
  assert.equal(direct.state().profile.card,'V1');assert.equal(direct.state().profile.name,'Léa');
  assert.match(direct.ids.qrbox.innerHTML,/^<svg/);
  assert.equal(direct.location.href,'https://exemple.test/app/');
  safari.ids.install.onclick();const hash=safari.location.hash;assert.match(hash,/^#i\./);
  safari.ids.help.onclose();await wait();assert.equal(safari.location.hash,address);
  const icon=page({iphone:true,standalone:true,hash});await wait();
  assert.equal(icon.state().profile.visits.length,1);assert.equal(icon.location.hash,'');
  const later=page({iphone:true,standalone:true,hash,stored:JSON.stringify({profile:profile('V2')})});
  assert.equal(later.state().profile.card,'V2');              // l'icône n'écrase pas des données plus récentes
  assert.equal(page({iphone:true,standalone:true,hash:'#i.abc'}).state().profile,null);
  safari.ids.clean.onclick();assert.equal(safari.jar.size,0);
});
test('hors iPhone : ni cookie ni compte dans l’adresse',async()=>{
  const p=page();await open(p,profile('V1'));p.ids.install.onclick();
  assert.equal(p.jar.size,0);assert.equal(p.location.hash,'');assert.equal(p.document.head.children.length,1);
});
test('QR au format GM2',async()=>{
  const p=page();p.run('Date.now=()=>1762457896000;qrGuid="QVV"');
  const got=await p.run(`gm2({card:'V012345678',device:'3da383d35b560fbc4749f8e6a28d29cdac3d'})`);
  assert.equal(got,'GM2:V012345678:QVV:1762457893:A8B89BAA');
  const device='J'+'a'.repeat(36),hash=createHash('sha256').update('V1QVV1762457893'+device).digest('hex').slice(-8).toUpperCase();
  assert.equal(await p.run(`gm2({card:'V1',device:'${device}'})`),'GM2:V1:QVV:1762457893:'+hash);
});
test("l'écran reste allumé après un retour sur la page",async()=>{
  const p=page(),active=()=>p.locks.filter(l=>!l.released).length;await open(p,profile('V1'));await wait();
  assert.equal(active(),1);
  p.locks.forEach(l=>l.released=true);p.fire('visibilitychange');await wait();assert.equal(active(),1);
  p.ids.qrfs.onclick();p.ids.qrstop.onclick();await wait();assert.equal(active(),1);
  p.run("tab('home')");assert.equal(active(),0);
});
test("plein écran sans l'API Fullscreen",async()=>{
  const p=page();await open(p,profile('V1'));p.run("tab('qr')");
  p.ids.qrfs.onclick();await wait();assert.ok(p.document.body.classList.contains('fs'));
  p.ids.qrstop.onclick();await wait();assert.ok(!p.document.body.classList.contains('fs'));
  p.ids.qrfs.onclick();p.run("tab('home')");assert.ok(!p.document.body.classList.contains('fs'));
});
test('deux onglets ne s’écrasent pas',()=>{
  const p=page();p.data.set('basiceasy.v1',JSON.stringify({manual:[['2026-12-02','18:00','Paris']],profile:null,source:null}));
  p.fireWin('storage',{key:'basiceasy.v1'});assert.equal(p.state().manual.length,1);
});
test('rappels : 3 heures après l’entrée, 15 minutes après la gourde',async()=>{
  const p=page();assert.ok(p.ids.pauses.hidden!==false);await open(p,profile('V1'));p.run('drawPauses()');
  assert.equal(p.ids.pauses.hidden,false);assert.equal(p.ids.entered.textContent,'Je suis entré');
  p.ids.entered.onclick();p.ids.drank.onclick();
  assert.match(p.ids.entered.textContent,/^Prochaine entrée à \d\d:\d\d$/);assert.match(p.ids.drank.textContent,/^Prochaine gourde à/);
  const left=id=>p.run(`Math.round((pauseEnd('${id}')-Date.now())/60000)`);
  assert.equal(left('entered'),180);assert.equal(left('drank'),15);
  await open(p,profile('V2'));p.run('drawPauses()');assert.equal(p.ids.entered.textContent,'Je suis entré'); // autre compte
  const at=new Date(Date.now()-60*60000),two=n=>String(n).padStart(2,'0');
  await open(p,profile('V3',[[`${at.getFullYear()}-${two(at.getMonth()+1)}-${two(at.getDate())}`,`${two(at.getHours())}:${two(at.getMinutes())}`,'Lyon']]));
  assert.ok(Math.abs(left('entered')-120)<=1); // visite déjà connue du PC
});
test('anglais selon le téléphone, ou au choix',async()=>{
  const p=page({language:'en-US'});await open(p,profile('V1'));
  assert.match(p.ids.status.textContent,/0 visits imported/);assert.equal(p.ids.hello.textContent,'Hi Test V1');
  assert.equal(page({language:'en-US',store:{'basiceasy.v1.langue':'fr'}}).ids.hello.textContent,'Mes entraînements');
  assert.equal(page({language:'de-DE'}).ids.hello.textContent,'My workouts');
});
test('toute la page est traduite',()=>{
  const english=vm.runInNewContext(code.slice(code.indexOf('const english='),code.indexOf("'use strict';\nconst $="))+';english');
  const shown=html.slice(html.indexOf('<body>')).replace(/<select[\s\S]*?<\/select>/g,'').split(/<[^>]+>/).map(s=>s.trim()).filter(s=>/[a-zà-ÿ]/i.test(s)&&s!=='Basic Easy');
  const script=readFileSync(new URL('app.js',import.meta.url),'utf8').replace(/^\s*\/\/.*$|\s\/\/ .*$/gm,'');
  const texts=[...script.matchAll(/'([^'\n]*)'/g)].map(m=>m[1]).filter(s=>/[à-ÿÀ-Ý’]|^[A-Z][a-z]+ [a-z]/.test(s));
  assert.ok(shown.length>40&&texts.length>25);
  assert.deepEqual([...new Set([...shown,...texts])].filter(s=>!Object.hasOwn(english,s)),[]);
});
