'use strict';
const english=/*ENGLISH*/;
const $=id=>document.getElementById(id);
let state=null,view='home',menu=false,lastToast='',drawn='',toastTimer=0;
const call=(action,value=null)=>window.pywebview.api.run(action,value);

// Tout texte passe par textContent : un nom d'ami ne peut pas devenir du code.
function h(tag,props,...kids){
  const e=document.createElement(tag);
  for(const [name,value] of Object.entries(props||{})){
    if(value===undefined||value===null||value===false)continue;
    if(name==='class')e.className=value;
    else if(name.startsWith('on'))e.addEventListener(name.slice(2),value);
    else e.setAttribute(name,value===true?'':['aria-label','title'].includes(name)?t(value):value);
  }
  for(const kid of kids.flat())if(kid!==null&&kid!==undefined&&kid!==false&&kid!=='')e.append(typeof kid==='string'?t(kid):kid);
  return e;
}
const shapes={
  home:'M3.5 10.5 12 3.8l8.5 6.7V19a1.5 1.5 0 0 1-1.5 1.5h-4.5V14h-5v6.5H5A1.5 1.5 0 0 1 3.5 19z',
  friends:'M9 11.2a3.6 3.6 0 1 0 0-7.2 3.6 3.6 0 0 0 0 7.2M2.5 20c.3-3.6 2.8-5.6 6.5-5.6s6.2 2 6.5 5.6M15.8 4.3a3.6 3.6 0 0 1 0 6.6M18 14.9c2.100.7 3.300 2.400 3.500 5.100',
  phone:'M8 2.800h8A1.700 1.700 0 0 1 17.700 4.500v15a1.700 1.700 0 0 1-1.700 1.700H8a1.700 1.700 0 0 1-1.700-1.700v-15A1.700 1.700 0 0 1 8 2.800M10.700 18h2.600',
  settings:'M4 7.500h9M17.500 7.500H20M4 16.500h2.500M11 16.500h9M15.200 9.800a2.300 2.300 0 1 0 0-4.600 2.300 2.300 0 0 0 0 4.600M8.700 18.800a2.300 2.300 0 1 0 0-4.600 2.300 2.300 0 0 0 0 4.600',
  moon:'M20 14.300A8.300 8.300 0 0 1 9.700 4 8.300 8.300 0 1 0 20 14.300',
  chevron:'m8 10 4-4 4 4M8 14l4 4 4-4',check:'m5 12.500 4.500 4.500L19 7.500',plus:'M12 5v14M5 12h14',
  copy:'M9 9h9.500A1.500 1.500 0 0 1 20 10.500V19a1.500 1.500 0 0 1-1.500 1.500H10A1.500 1.500 0 0 1 8.500 19V9.500M5.500 15.500A1.500 1.500 0 0 1 4 14V5a1.500 1.500 0 0 1 1.500-1.500h8A1.500 1.500 0 0 1 15 5',
  refresh:'M20 5v5h-5M19.400 10A8 8 0 1 0 20 13.500',out:'M8 16 17 7M9.500 7H17v7.500'};
function icon(name,size=19){
  const s=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(s.namespaceURI,'path');
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',width:size,height:size,fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':true}))s.setAttribute(k,v);
  p.setAttribute('d',shapes[name]);s.append(p);return s;
}
const btn=(text,action,kind='',sign)=>h('button',{class:'btn '+kind,onclick:action},sign==='spin'?h('span',{class:'spin'}):sign&&icon(sign,17),text);
const face=text=>h('span',{class:'face','aria-hidden':true},text);

const pad=n=>String(n).padStart(2,'0');
const day=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
const shift=(d,n)=>{const x=new Date(d);x.setHours(12);x.setDate(x.getDate()+n);return x};
function ago(ms){
  const m=Math.floor((Date.now()-ms)/60000);
  if(m<1)return 'à l’instant';
  if(m<60)return t('il y a {0} min',m);
  if(m<1440)return t('il y a {0} h',Math.floor(m/60));
  if(m<2880)return t('hier');
  return t('le {0}',new Date(ms).toLocaleDateString(locale(),{day:'numeric',month:'long'}));
}
// Semaines d'affilée avec au moins une séance ; la semaine en cours ne casse pas la série.
function streak(done,today){
  let monday=shift(today,-(today.getDay()+6)%7),count=0;
  const has=start=>Array.from({length:7},(_,i)=>day(shift(start,i))).some(d=>done.has(d));
  if(has(monday))count++;
  while(has(monday=shift(monday,-7)))count++;
  return count;
}
const locale=()=>state?.lang==='en'?'en-GB':'fr-FR';
// Les textes sont écrits en français ; english.json donne leur traduction.
function t(text,...values){
  if(state?.lang==='en'&&Object.hasOwn(english,text))text=english[text];
  return values.reduce((s,v,i)=>s.replaceAll(`{${i}}`,v),text);
}
function go(name){
  view=name;menu=false;drawn='';render();
  $('main').scrollTop=0;
  if(name==='friends'&&state.account?.name!==undefined)call('friends','auto');
}
function ask(title,text,action,run,bad,later='Annuler'){
  const box=$('ask'),close=()=>box.close();
  box.replaceChildren(h('h2',{id:'asktitle'},title),...[text].flat().map(t=>h('p',{},t)),
    h('div',{class:'push'},btn(later,close),btn(action,()=>{close();run()},bad?'bad main':'main')));
  box.showModal();
}

function drawMenu(){
  const a=state.account,ready=a&&a.name!==undefined;
  const items=[['home','Accueil'],['friends','Amis'],['phone','Téléphone'],['settings','Réglages']];
  $('nav').replaceChildren(...items.map(([id,text])=>h('button',{onclick:()=>go(id),'aria-current':view===id&&!state.login?'page':null},
    icon(id),text,id==='friends'&&ready&&a.friends.list.length?h('span',{class:'count'},a.friends.list.length):null)));
  $('nav').hidden=!a;
  const night=h('button',{class:'night'+(state.dark?' on':''),role:'switch','aria-checked':String(state.dark),onclick:()=>call('theme',!state.dark)},icon('moon'),'Mode sombre',h('span',{class:'switch'}));
  const who=a&&h('button',{class:'who','aria-expanded':String(menu),onclick:e=>{e.stopPropagation();menu=!menu;drawMenu()}},face(state.accounts.find(x=>x.current).initials),
    h('span',{},h('b',{},a.label),h('small',{},a.plan||'Non connecté')),icon('chevron',17));
  const list=menu&&h('div',{class:'menu'},state.accounts.map(x=>h('button',{onclick:()=>{menu=false;x.current?drawMenu():call('select',x.id)}},face(x.initials),
    h('span',{},h('b',{},x.name),h('small',{class:daysLeft(x.added)<=3&&x.added?'soon':null},lifetime(x.added)||x.plan||'Non connecté')),x.current&&h('span',{class:'tick'},icon('check',17)))),h('hr'),
    h('button',{onclick:()=>{menu=false;drawMenu();call('add')}},h('span',{class:'face'},icon('plus',17)),h('b',{},'Ajouter un compte')));
  $('foot').replaceChildren(...[night,list,who].filter(Boolean));
}
document.addEventListener('click',e=>{if(menu&&!e.target.closest('.menu')){menu=false;drawMenu()}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu){menu=false;drawMenu()}});
document.addEventListener('contextmenu',e=>{if(!e.target.closest('input'))e.preventDefault()});

// Un compte dure 4 semaines à partir de son ajout.
function daysLeft(added){
  const from=Date.parse(added+'T12:00');
  return added?28-Math.round((Date.parse(day(new Date())+'T12:00')-from)/864e5):null;
}
function lifetime(added){
  const left=daysLeft(added);
  return left===null?'':left<0?t('Expiré'):left===0?t('Expire aujourd’hui'):left===1?t('Expire demain'):t('Expire dans {0} jours',left);
}
// Basic-Fit impose un délai entre deux entrées (3 heures le plus souvent).
function nextEntry(a){
  const last=a.visits.filter(v=>v[1]).map(v=>Date.parse(v[0]+'T'+v[1])).reduce((x,y)=>Math.max(x,y),0),end=last+a.pause*60000,now=Date.now();
  return last<=now&&end>now?new Date(end).toLocaleTimeString(locale(),{hour:'2-digit',minute:'2-digit'}):'';
}
const views={
  home(a){
    const label={ok:'QR prêt',lost:'QR inactif',pending:'QR non confirmé',none:'QR indisponible'}[a.ready],busy=state.busy;
    const now=new Date(),today=day(now),done=new Set(a.visits.map(v=>v[0])),month=a.visits.filter(v=>v[0].startsWith(today.slice(0,7))).length;
    const first=shift(now,-(now.getDay()+6)%7-17*7);
    const cells=Array.from({length:18*7},(_,i)=>{const d=shift(first,i),key=day(d);
      return h('i',{class:[done.has(key)&&'did',key===today&&'now',key>today&&'later'].filter(Boolean).join(' ')||null,title:key>today?null:d.toLocaleDateString(locale(),{weekday:'long',day:'numeric',month:'long'})+(done.has(key)?' : '+t('séance'):'')})});
    const friends=a.friends.list,weeks=streak(done,now),next=nextEntry(a);
    return [
      h('div',{class:'top'},h('h1',{},now.toLocaleDateString(locale(),{weekday:'long',day:'numeric',month:'long'}).replace(/^./,c=>c.toUpperCase()))),
      h('section',{class:'pass','aria-label':'Carte de membre'},
        h('div',{},h('div',{class:'name'},a.name||a.label),
          h('dl',{},[['Club',a.club],['Formule',a.plan],['Carte',a.card&&'•••• '+a.card],['Durée',lifetime(a.added)]].filter(x=>x[1]).map(([k,v])=>h('div',{},h('dt',{},k),h('dd',{title:v},v))))),
        h('div',{class:'stub'},h('div',{},h('div',{class:'state'},label),h('small',{},t('Actualisé {0}',ago(Date.parse(a.updated)))),next&&h('small',{class:'next'},t('Prochaine entrée vers {0}',next))),
          btn(busy?'En cours':'Actualiser',()=>call('sync'),'dark-on',busy?'spin':'refresh'))),
      h('div',{class:'pair'},
        h('section',{class:'card'},h('h2',{},'Tes séances'),
          h('div',{class:'figures'},h('div',{},h('div',{class:'big'},month),h('span',{class:'mute'},'ce mois-ci')),h('div',{},h('div',{class:'big'},weeks),h('span',{class:'mute'},weeks>1?'semaines d’affilée':'semaine d’affilée')),h('div',{},h('div',{class:'big'},a.visits.length),h('span',{class:'mute'},'au total'))),
          h('div',{class:'weeks',role:'img','aria-label':'Séances des 18 dernières semaines'},cells),
          !a.visits.length&&h('p',{class:'mute',style:'margin-top:14px'},'Ta première séance s’allumera ici.')),
        h('section',{class:'card stack'},h('h2',{},friends.length?t(friends.length>1?'{0} amis inscrits':'{0} ami inscrit',friends.length):'Tes amis'),
          friends.length?h('div',{class:'faces'},friends.slice(0,5).map(f=>face(f.initials))):null,
          h('p',{class:'mute',style:friends.length?null:'margin-top:8px'},friends.length?friends.slice(0,3).map(f=>f.name.split(' ')[0]).join(', ')+(friends.length>3?' '+t('et {0} de plus',friends.length-3):''):'Invite un pote : il s’inscrit et reçoit son propre QR.'),
          h('div',{class:'push'},btn('Inviter',()=>call('copy_invite'),'','copy'),friends.length?btn('Voir',()=>go('friends'),'quiet'):null))),
      h('section',{class:'card strip'},h('span',{class:'tile'},icon('phone')),h('div',{},h('h2',{},'Ton QR sur ton téléphone'),h('p',{class:'mute'},'Scanne un code, ton compte s’ouvre.')),btn('Connecter',()=>go('phone')))];
  },
  friends(a){
    const f=a.friends,loading=f.state==='loading';
    const status=loading?h('p',{class:'live'},h('span',{class:'spin'}),'Mise à jour de la liste'):
      f.state==='expired'?h('p',{class:'live off'},h('i'),'Session expirée',btn('Se reconnecter',()=>call('reconnect'),'small')):
      f.state==='error'?h('p',{class:'live off'},h('i'),'Liste non mise à jour',btn('Réessayer',()=>call('friends'),'small')):
      f.at?h('p',{class:'live'},h('i'),t('À jour, vérifié {0}',ago(f.at*1000))):h('p',{class:'live'},'Liste enregistrée');
    return [
      h('div',{class:'top'},h('div',{},h('h1',{},'Amis'),status),btn('Copier l’invitation',()=>call('copy_invite'),'main','copy')),
      state.managing?h('div',{class:'news'},h('span',{class:'spin'}),'La page Amis de Basic-Fit est ouverte. La liste suit toute seule.',btn('Terminer',()=>call('manage_end'),'small')):null,
      f.list.length?h('section',{class:'card list',style:'padding:4px 0'},f.list.map(x=>h('div',{class:'person'},face(x.initials),h('div',{},h('b',{},x.name),h('span',{class:'mute'},x.qr?'Peut entrer avec toi':'Inscrit, QR en attente')),x.qr&&btn('Copier son QR',()=>call('copy_friend',x.id),'small','copy')))):
        h('section',{class:'card empty'},h('h2',{},loading?'Lecture de ta liste':'Personne pour l’instant'),h('p',{class:'mute'},loading?'Quelques secondes suffisent.':'Envoie ton invitation : ton pote apparaîtra ici dès son inscription.')),
      h('ol',{class:'how'},[['Ton ami s’inscrit','Avec ton invitation, sur le site de Basic-Fit.'],['Tu entres en premier','Avec ton QR habituel.'],['Il scanne le sien','Dans les 15 minutes après toi.']].map(([t,s])=>h('li',{},h('b',{},t),s))),
      state.managing?null:h('div',{style:'margin:26px 0 0 -15px'},btn('Gérer ou supprimer un ami sur Basic-Fit',()=>call('manage'),'quiet','out'))];
  },
  phone(a){
    if(!a.scan)return [h('div',{class:'top'},h('h1',{},'Téléphone')),h('section',{class:'card empty'},h('h2',{},'Ton QR n’est pas encore prêt'),h('p',{class:'mute'},'Actualise ton compte pour le récupérer.'),btn('Actualiser',()=>call('sync'),'main','refresh'))];
    return [
      h('div',{class:'top'},h('div',{},h('h1',{},'Téléphone'),h('p',{class:'sub'},'Ton QR d’entrée, toujours dans ta poche.'))),
      h('div',{class:'phone'},h('div',{class:'code'},qr(a.scan)),
        h('div',{},h('h2',{},'Scanne avec l’appareil photo'),
          h('ol',{class:'steps'},['Ouvre l’appareil photo de ton iPhone et vise le code.','Touche le lien : ton compte s’ouvre dans Safari.','Touche Partager, puis « Sur l’écran d’accueil ».'].map(t=>h('li',{},h('span',{},t)))),
          h('p',{class:'mute',style:'margin:0 0 14px'},'Tu as l’application iPhone ? Dans Basic Easy, touche Ajouter un compte, puis Scanner le code du PC.'),
          btn('Copier le lien',()=>call('copy_link'),'','copy'),
          h('p',{class:'mute',style:'margin-top:14px;font-size:13px'},'Ce code et ce lien ouvrent ton compte. Ne les montre à personne.'))),
      h('section',{class:'card strip',style:'margin-top:28px'},h('span',{class:'tile'},icon('refresh')),h('div',{},h('h2',{},'Mise à jour automatique'),h('p',{class:'mute'},a.gist?'Ton téléphone suit chaque actualisation faite ici.':'Tes séances suivent sur le téléphone. Il faut un compte GitHub.')),
        h('button',{class:'switch'+(a.gist?' on':''),role:'switch','aria-checked':String(!!a.gist),'aria-label':'Mise à jour automatique',onclick:()=>a.gist?
          ask('Couper la mise à jour automatique ?','Le fichier en ligne est supprimé. Le QR déjà sur ton téléphone continue de marcher.','Couper',()=>call('revoke')):
          ask('Activer la mise à jour automatique ?',['Ton prénom, ta formule, ton club, ton numéro de carte, l’identifiant qui crée ton QR et tes séances sont chiffrés, puis déposés dans un Gist GitHub non répertorié.','La clé reste dans ton lien privé. Ta connexion Basic-Fit reste sur ce PC. GitHub CLI doit être connecté.'],'Activer',()=>call('publish'))}))];
  },
  settings(a){
    const line=(title,text,...right)=>h('div',{class:'line'},h('div',{},h('b',{},title),text&&h('p',{},text)),...right);
    const name=h('input',{type:'text',value:a.label,maxlength:20,'aria-label':'Nom du compte',onchange:e=>call('rename',e.target.value),onkeydown:e=>{if(e.key==='Enter')e.target.blur()}});
    return [
      h('div',{class:'top'},h('h1',{},'Réglages')),
      h('section',{class:'group'},h('h2',{},'Compte'),h('div',{class:'card'},
        line('Nom affiché','Seulement sur ce PC.',name),
        line('Ajouté le',lifetime(a.added)+' · '+t('4 semaines par compte.'),h('input',{type:'date',value:a.added,max:day(new Date()),'aria-label':'Ajouté le',onchange:e=>e.target.value>'2020'&&call('added',e.target.value)}),btn('Repartir pour 4 semaines',()=>call('added'),'small')),
        line('Connexion Basic-Fit',a.friends.state==='expired'?'Ta session a expiré.':a.connected?'Connecté':'Non connecté',btn('Se reconnecter',()=>call('reconnect'),'small')),
        line('Mon Basic-Fit','Abonnement, paiements et factures.',btn('Ouvrir le site',()=>call('open','member'),'small','out')))),
      h('section',{class:'group'},h('h2',{},'Application'),h('div',{class:'card'},
        line('Mode sombre',null,h('button',{class:'switch'+(state.dark?' on':''),role:'switch','aria-checked':String(state.dark),'aria-label':'Mode sombre',onclick:()=>call('theme',!state.dark)})),
        line('Langue',null,h('select',{'aria-label':t('Langue'),onchange:e=>call('lang',e.target.value)},[['fr','Français'],['en','English']].map(([v,n])=>h('option',{value:v,selected:state.lang===v},n)))),
        line('Version '+state.version,state.update?t('La version {0} est disponible.',state.update.version):'Les nouvelles versions te sont proposées automatiquement.',state.update?btn('Mettre à jour',()=>call('upgrade'),'small main'):btn('Voir les versions',()=>call('open','release'),'small','out')))),
      h('section',{class:'group'},h('h2',{},'Sécurité'),h('div',{class:'card'},
        line('Renouveler l’accès QR','Si quelqu’un a eu ton lien privé.',btn('Renouveler',()=>ask('Renouveler ton accès QR ?',['Tes anciens liens ne marcheront plus, et tu devras scanner le nouveau code avec ton téléphone.','Basic-Fit limite le nombre de changements d’appareil : fais-le seulement si ton lien a fuité.'],'Renouveler',()=>call('renew'),true),'small')),
        line('Supprimer ce compte','Il est effacé de ce PC, pas de Basic-Fit.',btn('Supprimer',()=>ask(t('Supprimer {0} de ce PC ?',a.label),'Il faudra te reconnecter pour le retrouver. Les liens déjà envoyés restent lisibles.','Supprimer',()=>call('remove'),true),'small bad'))))];
  }};
function waiting(){
  const field=h('input',{type:'password',placeholder:'com.basicfit.trainingapp:/…','aria-label':'Adresse de retour',autocomplete:'off'});
  const auto=state.login.automatic;
  return h('div',{class:'center'},h('div',{},h('h1',{},'Connexion à Basic-Fit'),
    h('p',{class:'lead'},'Entre ton e-mail et ton mot de passe dans la fenêtre privée qui vient de s’ouvrir. Basic Easy ne les voit jamais.'),
    auto&&h('p',{},t('Quand le navigateur demande d’ouvrir {0}, clique sur « Ouvrir ».',state.login.app)),
    h('div',{class:'wait'},h('i')),btn('Annuler',()=>call('cancel')),
    h('details',{open:!auto},h('summary',{},'Rien ne se passe après la connexion ?'),h('p',{},'Copie l’adresse affichée par le navigateur et colle-la ici. Ne la partage jamais.'),
      h('form',{class:'inline',onsubmit:e=>{e.preventDefault();const v=field.value;field.value='';call('paste',v)}},field,h('button',{class:'btn'},'Continuer')))));
}
function welcome(){
  if(state.busy)return h('div',{class:'center'},h('div',{},h('h1',{},state.busy),h('p',{class:'lead'},'Quelques secondes suffisent.'),h('div',{class:'wait'},h('i'))));
  return h('div',{class:'center'},h('div',{style:'width:min(100%,600px)'},h('section',{class:'pass','aria-hidden':true},h('div',{},h('div',{class:'name'},'Ton nom'),h('dl',{},[['Club','Le tien'],['Formule','La tienne']].map(([k,v])=>h('div',{},h('dt',{},k),h('dd',{},v))))),h('div',{class:'stub'},h('div',{class:'state'},'Bientôt prêt'))),
    h('h1',{style:'margin-top:30px'},'Ton pass Basic-Fit, en plus simple'),h('p',{class:'lead'},'Connecte ton compte pour avoir ton QR sur ton téléphone, suivre tes séances et inviter tes amis.'),btn('Connecter mon compte',()=>call('add'),'main')));
}
function qr(text){
  const code=qrcode(0,'L');code.addData(text);code.make();
  const n=code.getModuleCount(),s=document.createElementNS('http://www.w3.org/2000/svg','svg'),p=document.createElementNS(s.namespaceURI,'path');
  let d='';
  for(let y=0;y<n;y++)for(let x=0;x<n;x++)if(code.isDark(y,x)){let w=1;while(x+w<n&&code.isDark(y,x+w))w++;d+=`M${x+2} ${y+2}h${w}v1h-${w}z`;x+=w}
  s.setAttribute('viewBox',`0 0 ${n+4} ${n+4}`);s.setAttribute('role','img');s.setAttribute('aria-label',t('Code à scanner avec ton téléphone'));s.setAttribute('shape-rendering','crispEdges');
  p.setAttribute('d',d);p.setAttribute('fill','#111');s.append(p);return s;
}
function render(){
  document.documentElement.className=state.dark?'dark':'';document.documentElement.lang=state.lang;
  drawMenu();
  const {toast,dark,...rest}=state,mark=view+JSON.stringify(rest);
  if(mark!==drawn){ // un rafraîchissement ne redessine que ce qui change vraiment
    const main=$('main'),key=state.login?'login':!state.account?'welcome':view,fresh=main.dataset.key!==key,top=main.scrollTop;
    const a=state.account;
    let body;
    if(state.login)body=waiting();
    else if(!a)body=welcome();
    else if(a.name===undefined&&view!=='settings')body=h('div',{class:'center'},h('div',{},h('h1',{},state.busy||'Connecte ce compte'),h('p',{class:'lead'},state.busy?'Quelques secondes suffisent.':'Il manque tes données Basic-Fit.'),state.busy?h('div',{class:'wait'},h('i')):btn('Se connecter',()=>call('reconnect'),'main')));
    else body=h('div',{class:'view'},state.update&&view==='home'?h('div',{class:'news'},t('La version {0} est disponible.',state.update.version),btn('Mettre à jour',()=>call('upgrade'),'small')):null,views[view](a));
    if(fresh)body.classList.add('enter');
    main.dataset.key=key;main.replaceChildren(body);main.scrollTop=fresh?0:top;drawn=mark;
  }
  drawToast(toast);warnQr();proposeUpdate();
}
let warned='';
function warnQr(){ // une fois par compte, tant que le QR n’est pas redevenu actif
  const a=state.account;
  if(!a)return;
  if(a.ready!=='lost'){if(warned===a.id)warned='';return}
  if(warned===a.id||state.busy||state.login||state.managing||$('ask').open)return;
  warned=a.id;
  ask('Ton QR n’est plus actif',['Basic-Fit risque de le refuser au portique. L’appli officielle ou un autre appareil a sans doute pris le relais.','Une fois réactivé, n’ouvre plus l’appli officielle : Basic-Fit limite le nombre de changements d’appareil.'],'Réactiver',()=>call('sync'),false,'Plus tard');
}
let proposed='';
function proposeUpdate(){ // une seule fois par version et par ouverture, jamais pendant une action
  const u=state.update;
  if(!u||u.version===proposed||state.busy||state.login||state.managing||$('ask').open)return;
  proposed=u.version;
  ask(t('Basic Easy {0} est disponible',u.version),[u.pre?'C’est une version de test : elle arrive en avance, mais peut avoir des défauts.':'La mise à jour prend moins d’une minute.','L’application se ferme et se rouvre toute seule. Tes comptes sont conservés.'],'Mettre à jour',()=>call('upgrade'),false,'Plus tard');
}
function drawToast(toast){
  if(toast&&toast.id!==lastToast){
    lastToast=toast.id;const box=$('toast');
    box.replaceChildren(...[toast.good&&icon('check',17),toast.text].filter(Boolean));box.classList.add('show');
    clearTimeout(toastTimer);toastTimer=setTimeout(()=>box.classList.remove('show'),toast.good?3200:6000);
  }
}
function receive(next){
  const typing=document.activeElement?.matches?.('main input');
  state=next;
  if(typing&&!state.login===!$('main').querySelector('form')&&drawn){drawMenu();drawToast(state.toast);return void setTimeout(()=>{if(!document.activeElement?.matches?.('main input'))render()},400)}
  render();
}
let ticks=0;
setInterval(()=>{
  ticks++;
  if(!state||document.hidden||document.activeElement?.matches?.('main input'))return;
  drawn='';render(); // « il y a 2 min » reste juste
  if(ticks%3===0&&view==='friends'&&state.account)call('friends','auto');
},60000);
function start(){document.body.dataset.ready='1';call('ready')}
if(window.pywebview?.api?.run)start();else window.addEventListener('pywebviewready',start);
