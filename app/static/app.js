{
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const eur=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR'});
const E=n=>eur.format(n||0);
const pad=n=>String(n).padStart(2,'0');
const now=new Date();
const TODAY=`${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}`;
const fd=s=>{if(!s)return'';const[y,m,d]=s.split('-');return`${d}/${m}/${y}`};
const yr=s=>s?+s.slice(0,4):0;
const norm=s=>String(s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
const status=t=>{$('#status').textContent=t||''};

/* ---------- API ---------- */
async function api(url,{method='GET',body,form}={}){
  const opt={method,headers:{'X-Requested-With':'mon-administratif'},credentials:'same-origin'};
  if(form)opt.body=form;else if(body!==undefined){opt.body=JSON.stringify(body);opt.headers['Content-Type']='application/json'}
  const r=await fetch(url,opt);
  if(r.status===401&&!url.endsWith('/login')){showLogin();throw{message:'Connexion requise.'}}
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw{message:d.detail||('Erreur '+r.status)};
  return d;
}

/* ---------- référentiel (chargé depuis le serveur) ---------- */
let CATS=[],CAT={},catOpts='',CT=[],CTL={},REG={},DEF={};
function setRef(r){
  CATS=r.categories;CAT={};for(const[g,l]of CATS)for(const[k,lab,s]of l)CAT[k]={lab,s,g};
  catOpts=CATS.map(([g,l])=>`<optgroup label="${esc(g)}">${l.map(([k,lab])=>`<option value="${esc(k)}">${esc(lab)}</option>`).join('')}</optgroup>`).join('');
  CT=r.contrats;CTL=Object.fromEntries(CT.map(([k,l,w])=>[k,{l,w}]));REG=r.regimes;DEF=r.defauts;
  $('#d-cat').innerHTML=catOpts;$('#c-type').innerHTML=CT.map(([k,l])=>`<option value="${esc(k)}">${esc(l)}</option>`).join('');
  $('#f-cat').innerHTML='<option value="">Toutes catégories</option>'+catOpts;
}

const S={docs:[],contrats:[],biens:[],fichiers:{},year:now.getFullYear()};
const fich=o=>o?.assetId?S.fichiers[o.assetId]:null;
const absent=o=>!!fich(o)?.absent;
const dossierDe=c=>c&&c.includes('/')?c.slice(0,c.lastIndexOf('/')):'';

/* ---------- calculs ---------- */
const amt=d=>+d.montant||0;
const actifs=()=>S.docs.filter(d=>!d.aClasser);
const ydocs=()=>actifs().filter(d=>yr(d.date)===S.year);
let HITS={docs:new Set(),contrats:new Set()};
const bienName=id=>S.biens.find(b=>b.id===id)?.name||'';
function checklist(b,y){
  return (b.expected||[]).map(e=>{const got=actifs().filter(d=>d.bienId===b.id&&d.cat===e.cat&&yr(d.date)===y).length;return{...e,got,ok:got>=e.n}});
}
function nextEch(c){
  if(!c.echeance)return'';let[y,m,d]=c.echeance.split('-').map(Number);let s=`${y}-${pad(m)}-${pad(d)}`;
  while(s<TODAY){y++;s=`${y}-${pad(m)}-${pad(d)}`}return s;
}
const daysTo=s=>Math.round((new Date(s+'T12:00')-new Date(TODAY+'T12:00'))/864e5);

/* ---------- rendu ---------- */
function docRow(d){
  const s=d.sens||'none';
  const sub=[CAT[d.cat]?.lab,d.emetteur,d.bienId&&bienName(d.bienId)].filter(Boolean).map(esc).join(' · ');
  return `<button class="row" data-doc="${esc(d.id)}"><span class="dot ${esc(s)}"></span><span><span class="t">${esc(d.title)}</span><br><span class="s">${d.aClasser?'<b style="color:var(--red)">À classer</b> · ':''}${fd(d.date)}${sub?' · '+sub:''}${absent(d)?' · <b style="color:var(--red)">fichier introuvable</b>':d.assetId?' · 📎':''}</span></span><span class="amt ${esc(s)}">${s==='none'?'':(s==='in'?'+':'−')+E(amt(d))}</span></button>`;
}
function ctRow(c){
  const n=nextEch(c);
  return `<button class="row" data-ct="${esc(c.id)}"><span class="dot"></span><span><span class="t">${esc(c.fournisseur)} — ${esc(CTL[c.type]?.l||'')}</span><br><span class="s">${esc(c.objet||'')}${c.numero?' · n° '+esc(c.numero):''}${n?' · échéance '+fd(n):''}</span></span><span class="amt">${c.montant?E(c.montant)+({12:'/mois',4:'/trim.',1:'/an'}[c.per]||''):''}</span></button>`;
}
function renderYears(){
  const ys=new Set([now.getFullYear(),now.getFullYear()-1,...actifs().map(d=>yr(d.date)).filter(Boolean)]);
  const list=[...ys].sort((a,b)=>b-a);const sel=$('#year');
  const key=list.join();if(sel.dataset.k!==key){sel.innerHTML=list.map(y=>`<option>${y}</option>`).join('');sel.dataset.k=key}
  sel.value=S.year;
}
function bienOpts(){return `<option value="">Aucun bien</option>`+S.biens.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('')}

function renderHome(){
  const ds=ydocs();const rev=ds.filter(d=>d.sens==='in').reduce((a,d)=>a+amt(d),0),dep=ds.filter(d=>d.sens==='out').reduce((a,d)=>a+amt(d),0);
  $('#k-lab').textContent=`Solde ${S.year}`;$('#k-solde').textContent=E(rev-dep);
  $('#k-rev').textContent=E(rev);$('#k-dep').textContent=E(dep);
  const todo=[];
  for(const b of S.biens)for(const c of checklist(b,S.year))if(!c.ok)todo.push({b,c});
  $('#k-miss').textContent=todo.reduce((a,t)=>a+(t.c.n-t.c.got),0);
  const ech=S.contrats.map(c=>({c,n:nextEch(c)})).filter(x=>x.n&&daysTo(x.n)<=60).sort((a,b)=>a.n<b.n?-1:1);
  $('#k-ech').textContent=ech.length;
  const pinel=S.biens.filter(b=>b.regime==='pinel'&&b.finPinel&&daysTo(b.finPinel)<=365&&daysTo(b.finPinel)>=0);
  let h='';
  const nac=S.docs.filter(d=>d.aClasser).length;
  if(nac)h+=`<a class="row" href="#dossier" style="text-decoration:none;color:inherit"><span class="dot miss"></span><span><span class="t">${nac} document${nac>1?'s':''} à classer</span><br><span class="s">Trouvés dans ton dossier, à vérifier avant de compter dans les totaux</span></span><span></span></a>`;
  const nin=S.docs.filter(absent).length;
  if(nin)h+=`<a class="row" href="#dossier" style="text-decoration:none;color:inherit"><span class="dot miss"></span><span><span class="t">${nin} fichier${nin>1?'s':''} introuvable${nin>1?'s':''}</span><br><span class="s">Supprimé${nin>1?'s':''} ou sorti${nin>1?'s':''} du dossier : la fiche est conservée</span></span><span></span></a>`;
  for(const x of ech)h+=`<button class="row" data-ct="${esc(x.c.id)}"><span class="dot miss"></span><span><span class="t">${esc(x.c.fournisseur)} : échéance le ${fd(x.n)}</span><br><span class="s">${esc(CTL[x.c.type]?.l||'')} · dans ${daysTo(x.n)} jours — pense à comparer ou résilier</span></span><span></span></button>`;
  for(const b of pinel)h+=`<a class="row" href="#biens" style="text-decoration:none;color:inherit"><span class="dot miss"></span><span><span class="t">${esc(b.name)} : fin d'engagement Pinel le ${fd(b.finPinel)}</span><br><span class="s">Prolongation ou sortie du dispositif à décider</span></span><span></span></a>`;
  for(const{b,c}of todo.slice(0,12))h+=`<a class="row" href="#biens" style="text-decoration:none;color:inherit"><span class="dot miss"></span><span><span class="t">${esc(b.name)} : ${esc(CAT[c.cat]?.lab||c.cat)}</span><br><span class="s">${c.got} / ${c.n} pièce${c.n>1?'s':''} pour ${S.year} (${esc(REG[b.regime]||'')})</span></span><span class="amt" style="color:var(--red)">−${c.n-c.got}</span></a>`;
  if(todo.length>12)h+=`<a class="row" href="#biens" style="text-decoration:none;color:inherit"><span></span><span class="t">… et ${todo.length-12} autres lignes dans Locatif</span><span></span></a>`;
  $('#todo').innerHTML=h||`<div class="empty">${S.biens.length?'Rien à signaler pour '+S.year+' : toutes les pièces attendues sont là.':'Ajoute tes biens locatifs pour suivre les pièces à réunir chaque année (LMNP, Pinel…).'}</div>`;
  const rec=[...actifs()].sort((a,b)=>(b.created||0)-(a.created||0)).slice(0,6);
  $('#recent').innerHTML=rec.map(docRow).join('')||`<div class="empty">Aucun document validé. Les fichiers de ton dossier Google Drive arrivent dans l'onglet Dossier, à classer.</div>`;
  renderSearch();
}
function renderSearch(){
  const q=norm($('#q').value).split(/\s+/).filter(Boolean);
  if(!q.length){$('#q-res').innerHTML='';return}
  const hit=h=>q.every(t=>h.includes(t));
  const cs=S.contrats.filter(c=>HITS.contrats.has(c.id)||hit(norm([c.fournisseur,c.objet,c.numero,c.notes,c.contact,CTL[c.type]?.l,CTL[c.type]?.w,bienName(c.bienId)].join(' '))));
  const ds=S.docs.filter(d=>HITS.docs.has(d.id)||hit(norm([d.title,d.emetteur,d.notes,CAT[d.cat]?.lab,CAT[d.cat]?.g,bienName(d.bienId),d.date,fd(d.date),d.fileName,fich(d)?.chemin].join(' ')))).sort((a,b)=>a.date<b.date?1:-1).slice(0,30);
  $('#q-res').innerHTML=cs.map(ctRow).join('')+ds.map(docRow).join('')||`<div class="empty">Aucun résultat.</div>`;
}
function renderDocs(){
  const fb=$('#f-bien');
  const bv=fb.value;fb.innerHTML='<option value="">Tous les biens</option><option value="_none">Hors locatif</option>'+S.biens.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('');fb.value=bv;
  const q=norm($('#f-q').value).split(/\s+/).filter(Boolean),cat=$('#f-cat').value,bien=fb.value,sens=$('#f-sens').value;
  const ds=ydocs().filter(d=>(!cat||d.cat===cat)&&(!bien||(bien==='_none'?!d.bienId:d.bienId===bien))&&(!sens||d.sens===sens)&&q.every(t=>norm([d.title,d.emetteur,d.notes,CAT[d.cat]?.lab].join(' ')).includes(t))).sort((a,b)=>a.date<b.date?1:-1);
  const rev=ds.filter(d=>d.sens==='in').reduce((a,d)=>a+amt(d),0),dep=ds.filter(d=>d.sens==='out').reduce((a,d)=>a+amt(d),0);
  $('#doc-tot').innerHTML=`<span>${ds.length} document${ds.length>1?'s':''} en ${S.year}</span><span style="color:var(--pos)">+${E(rev)}</span><span>−${E(dep)}</span>`;
  $('#doc-list').innerHTML=ds.map(docRow).join('')||`<div class="empty">Aucun document pour ces critères en ${S.year}.</div>`;
}
function renderCts(){
  const tot=S.contrats.reduce((a,c)=>a+(+c.montant||0)*(+c.per||12),0);
  $('#ct-total').textContent=S.contrats.length?`${S.contrats.length} contrats · coût annuel estimé ${E(tot)} (${E(tot/12)} par mois)`:'';
  if(!S.contrats.length){$('#ct-list').innerHTML=`<div class="empty">Enregistre ici tes assurances, fournisseurs d'énergie, box, prêts… pour retrouver en un instant chez qui tu es assuré, ton n° de contrat et la date de renouvellement.</div>`;return}
  let h='';
  for(const[k,{l}]of Object.entries(CTL)){const cs=S.contrats.filter(c=>(c.type||'autre')===k);if(!cs.length)continue;
    h+=`<h3 style="margin:16px 0 8px">${esc(l)}</h3><div class="cards">`+cs.map(c=>{const n=nextEch(c),dd=n?daysTo(n):null;
      return `<button class="card" data-ct="${esc(c.id)}" style="text-align:start;cursor:pointer"><span class="v">${esc(c.fournisseur)}</span><span>${esc(c.objet||'')}${c.bienId?' · '+esc(bienName(c.bienId)):''}</span>${c.numero?`<span class="k">N° ${esc(c.numero)}</span>`:''}${c.montant?`<span>${E(c.montant)} ${({12:'par mois',4:'par trimestre',1:'par an'})[c.per]||''}</span>`:''}${n?`<span><span class="tag ${dd<=60?'red':''}">Échéance ${fd(n)}</span></span>`:''}${c.contact?`<span class="k">${esc(c.contact)}</span>`:''}${c.assetId?'<span class="k">📎 pièce jointe</span>':''}</button>`}).join('')+'</div>';}
  $('#ct-list').innerHTML=h;
}
function renderBiens(){
  if(!S.biens.length){$('#bien-list').innerHTML=`<div class="empty">Ajoute tes appartements. Pour chacun, l'application suit les pièces attendues dans l'année (taxe foncière, PNO, appels de charges, intérêts d'emprunt…) et prépare le dossier pour le cabinet comptable.</div>`;return}
  $('#bien-list').innerHTML=S.biens.map(b=>{
    const cl=checklist(b,S.year),ds=actifs().filter(d=>d.bienId===b.id&&yr(d.date)===S.year);
    const rev=ds.filter(d=>d.sens==='in').reduce((a,d)=>a+amt(d),0),dep=ds.filter(d=>d.sens==='out').reduce((a,d)=>a+amt(d),0);
    const miss=cl.reduce((a,c)=>a+Math.max(0,c.n-c.got),0),need=cl.reduce((a,c)=>a+c.n,0);
    let extra='';
    if(b.regime==='pinel'&&b.finPinel){const dd=daysTo(b.finPinel);extra=`<span class="tag ${dd<=365?'red':''}">Pinel jusqu'au ${fd(b.finPinel)}${dd>0?' · '+Math.ceil(dd/365)+' an(s)':''}</span>`}
    return `<article class="bien"><div class="bien-top"><div><h3>${esc(b.name)}</h3><div class="mute">${esc(b.adresse||'')}${b.locataire?' · Locataire : '+esc(b.locataire):''}</div><div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap"><span class="tag">${esc(REG[b.regime]||'')}</span>${b.loyer?`<span class="tag">${E(b.loyer)} HC / mois</span>`:''}${extra}</div></div><div><span class="tag ${miss?'red':''}">${need?(miss?miss+' manquante'+(miss>1?'s':''):'Complet'):'—'}</span></div></div>
    <div class="bien-body"><div><h3 style="margin-bottom:6px">Pièces ${S.year}${b.regime==='lmnp'?' pour le comptable':''}</h3>${cl.map(c=>`<div class="chk"><span>${esc(CAT[c.cat]?.lab||c.cat)}</span><b style="color:${c.ok?'var(--pos)':'var(--red)'}">${c.got} / ${c.n}</b><div class="meter ${c.ok?'':'miss'}"><i style="width:${Math.min(100,c.got/c.n*100)}%"></i></div></div>`).join('')||'<p class="mute">Aucune pièce attendue définie.</p>'}</div>
    <div><div class="nums"><div><span class="mute">Encaissé</span><b style="color:var(--pos)">${E(rev)}</b></div><div><span class="mute">Dépenses</span><b>${E(dep)}</b></div><div><span class="mute">Résultat</span><b>${E(rev-dep)}</b></div></div>
    <div class="list" style="margin:0">${ds.sort((a,c)=>a.date<c.date?1:-1).slice(0,6).map(docRow).join('')||'<p class="mute">Aucune pièce cette année.</p>'}</div>${ds.length>6?`<p class="mute">+ ${ds.length-6} autres dans Documents</p>`:''}
    <div class="acts"><button class="pri" data-addfor="${esc(b.id)}">+ Pièce</button><a class="btn" style="padding:0 14px;background:var(--card);color:var(--ink);border:1px solid var(--line)" href="/api/export/${encodeURIComponent(b.id)}?annee=${S.year}" download>Dossier comptable ${S.year} (.zip)</a><button data-bien="${esc(b.id)}">Modifier</button></div></div></div></article>`}).join('');
}
function renderReports(){
  $('#r-title').textContent=`Revenus et dépenses ${S.year}`;
  const ds=ydocs(),m=Array.from({length:12},()=>[0,0]);
  for(const d of ds){const i=+String(d.date).slice(5,7)-1;if(i<0||i>11)continue;if(d.sens==='in')m[i][0]+=amt(d);else if(d.sens==='out')m[i][1]+=amt(d)}
  const mx=Math.max(1,...m.flat());
  const mois=['janv.','févr.','mars','avr.','mai','juin','juil.','août','sept.','oct.','nov.','déc.'];
  $('#r-months').innerHTML=m.map(([a,b],i)=>`<div class="col" title="${mois[i]} : +${E(a)} / −${E(b)}"><i style="height:${a/mx*100}%"></i><i class="o" style="height:${b/mx*100}%"></i></div>`).join('');
  const by={};for(const d of ds)if(d.sens!=='none'){by[d.cat]=(by[d.cat]||0)+amt(d)}
  const rows=Object.entries(by).sort((a,b)=>b[1]-a[1]);const cm=Math.max(1,...rows.map(r=>r[1]));
  $('#r-cats').innerHTML=rows.map(([k,v])=>`<div class="hb ${CAT[k]?.s==='in'?'in':''}"><span>${esc(CAT[k]?.lab||k)}</span><div><i style="width:${v/cm*100}%"></i></div><b>${E(v)}</b></div>`).join('')||'<div class="empty">Pas encore de montants enregistrés cette année.</div>';
  if(!S.biens.length){$('#r-biens').innerHTML='<div class="empty">Aucun bien.</div>';return}
  $('#r-biens').innerHTML=`<table class="stack"><thead><tr><th>Bien</th><th>Loyers</th><th>Charges</th><th>Résultat</th><th>Pièces</th></tr></thead><tbody>${S.biens.map(b=>{const x=ds.filter(d=>d.bienId===b.id);const r=x.filter(d=>d.sens==='in').reduce((a,d)=>a+amt(d),0),c=x.filter(d=>d.sens==='out').reduce((a,d)=>a+amt(d),0);const cl=checklist(b,S.year);return `<tr><td>${esc(b.name)} <span class="mute">${esc(REG[b.regime]||'')}</span></td><td>${E(r)}</td><td>${E(c)}</td><td><b>${E(r-c)}</b></td><td>${cl.filter(z=>z.ok).length} / ${cl.length} postes</td></tr>`}).join('')}</tbody></table>`;
}
function renderDossier(){
  const ac=S.docs.filter(d=>d.aClasser);
  $('#ac-n').textContent=ac.length?ac.length+' document'+(ac.length>1?'s':''):'';
  const grp=new Map();
  for(const d of ac){const k=dossierDe(fich(d)?.chemin)||'(sans dossier)';if(!grp.has(k))grp.set(k,[]);grp.get(k).push(d)}
  const keys=[...grp.keys()].sort((a,b)=>a.localeCompare(b,'fr'));
  const ouverts=new Set([...document.querySelectorAll('#a-classer details[open]')].map(x=>x.dataset.k));
  $('#a-classer').innerHTML=keys.map(k=>{const ds=grp.get(k).sort((a,b)=>a.date<b.date?1:-1);
    return `<details class="grp" data-k="${esc(k)}"${ouverts.has(k)||keys.length===1?' open':''}><summary><span>${esc(k)}</span><span class="mute">${ds.length}</span></summary><div class="acts"><button data-valgrp="${esc(k)}">${ds.length>1?`Valider les ${ds.length} tels quels`:'Valider tel quel'}</button>${k==='(sans dossier)'?'':`<button data-exclgrp="${esc(k)}">Exclure ce dossier</button>`}</div><div class="list">${ds.slice(0,50).map(docRow).join('')}${ds.length>50?`<p class="mute">+ ${ds.length-50} autres</p>`:''}</div></details>`}).join('')||'<div class="empty">Rien à classer.</div>';
  for(const btn of document.querySelectorAll('[data-valgrp]')){const k=btn.dataset.valgrp;
    arm(btn,btn.textContent,`Confirmer : valider ${grp.get(k).length} document${grp.get(k).length>1?'s':''}`,async()=>{await api('/api/valider',{method:'POST',body:{ids:grp.get(k).map(d=>d.id)}});await charger()})}
  for(const btn of document.querySelectorAll('[data-exclgrp]')){const k=btn.dataset.exclgrp,n=grp.get(k).length;
    arm(btn,'Exclure ce dossier',`Confirmer : exclure ${k} (${n} fiche${n>1?'s':''} à classer supprimée${n>1?'s':''})`,()=>exclure([...EXCL,k]))}
  renderExcl();
  const intr=S.docs.filter(absent).sort((a,b)=>a.date<b.date?1:-1);
  $('#intr-bloc').hidden=!intr.length;$('#intr-n').textContent=intr.length||'';
  $('#introuvables').innerHTML=intr.map(docRow).join('');
}
function render(){renderYears();renderHome();renderDocs();renderCts();renderBiens();renderReports();renderDossier()}

/* étiquettes des cellules de tableau sur téléphone */
new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])')){let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}).observe(document.body,{childList:true,subtree:true});

/* ---------- navigation ---------- */
const VIEWS=['accueil','documents','contrats','biens','dossier','rapports','reglages'];
function route(){const v=VIEWS.includes(location.hash.slice(1))?location.hash.slice(1):'accueil';
  document.querySelectorAll('section[data-v]').forEach(s=>s.classList.toggle('on',s.dataset.v===v));
  document.querySelectorAll('#nav a').forEach(a=>a.classList.toggle('on',a.hash==='#'+v));
  if(v==='dossier'&&CATS.length)suivreScan();}
addEventListener('hashchange',route);route();
$('#year').onchange=e=>{S.year=+e.target.value;render()};
let rechT=0;
$('#q').oninput=()=>{renderSearch();clearTimeout(rechT);const q=$('#q').value.trim();
  if(q.length<3){HITS={docs:new Set(),contrats:new Set()};return}
  rechT=setTimeout(async()=>{try{const r=await api('/api/recherche?q='+encodeURIComponent(q));if($('#q').value.trim()!==q)return;HITS={docs:new Set(r.docs),contrats:new Set(r.contrats)};renderSearch()}catch{}},350)};
['#f-q','#f-cat','#f-bien','#f-sens'].forEach(s=>$(s).addEventListener('input',renderDocs));

/* ---------- données ---------- */
async function charger(){
  try{const d=await api('/api/donnees');S.docs=d.docs;S.contrats=d.contrats;S.biens=d.biens;S.fichiers=d.fichiers||{};status('');render()}
  catch(e){status('Données indisponibles : '+e.message)}
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&$('#login').hidden&&CATS.length)charger()});
async function save(coll,id,data){
  const r=id?await api(`/api/${coll}/${encodeURIComponent(id)}`,{method:'PUT',body:data}):await api(`/api/${coll}`,{method:'POST',body:data});
  await charger();return r;
}
async function del(coll,id){await api(`/api/${coll}/${encodeURIComponent(id)}`,{method:'DELETE'});await charger()}
function fileLink(o){
  if(!o?.assetId)return '';const f=fich(o),nom=f?.chemin||o.fileName||'ouvrir';
  if(f?.absent)return `<b style="color:var(--red)">Fichier introuvable</b> depuis le ${new Date(f.absent*1000).toLocaleDateString('fr-FR')} · dernier emplacement : ${esc(nom)}`;
  return `Fichier : <a href="/fichiers/${encodeURIComponent(o.assetId)}" target="_blank" rel="noopener">${esc(nom)}</a>`;
}
function arm(btn,label,confirme,fn){btn.dataset.arm='';btn.textContent=label;btn.onclick=async e=>{e.preventDefault();if(!btn.dataset.arm){btn.dataset.arm='1';btn.textContent=confirme;return}btn.disabled=true;try{await fn()}catch(x){status('Action impossible : '+x.message)}btn.disabled=false;btn.dataset.arm='';btn.textContent=label}}
const armDelete=(btn,fn)=>arm(btn,'Supprimer','Confirmer la suppression',fn);
/* choix d'un fichier de l'arborescence (plus d'envoi depuis le navigateur) */
function picker(input,res,onPick){
  let t=0;input.value='';res.innerHTML='';
  input.oninput=()=>{clearTimeout(t);const q=input.value.trim();if(q.length<2){res.innerHTML='';return}
    t=setTimeout(async()=>{try{const l=await api('/api/fichiers?q='+encodeURIComponent(q));if(input.value.trim()!==q)return;
      res.innerHTML=l.map((f,i)=>`<button type="button" data-i="${i}">${esc(f.chemin)}</button>`).join('')||'<span class="mute">Aucun fichier ne correspond.</span>';
      res.querySelectorAll('button').forEach(b=>b.onclick=()=>{res.innerHTML='';input.value='';onPick(l[+b.dataset.i])})}catch{}},300)};
}
function curFile(el,asset,onClear){
  if(!asset?.assetId){el.innerHTML='';return}
  el.innerHTML=`<div class="cur"><span>${fileLink(asset)}</span><button type="button">Détacher</button></div>`;
  el.querySelector('button').onclick=onClear;
}
const numOrNull=v=>v===''?null:+v;

/* ---------- document ---------- */
const dd=$('#dlg-doc');let docEdit=null,docAsset=null;
$('#d-cat').onchange=()=>{$('#d-sens').value=CAT[$('#d-cat').value]?.s||'out'};
function openDoc(d,pre={}){
  docEdit=d||null;$('#f-doc').reset();$('#d-lu').textContent='';
  docAsset=d?.assetId?{assetId:d.assetId,fileName:d.fileName,fileType:d.fileType}:null;
  $('#doc-h').textContent=d?.aClasser?'À classer : vérifie puis valide':d?'Modifier le document':'Nouveau document';
  $('#d-save').textContent=d?.aClasser?'Valider':'Enregistrer';
  $('#d-bien').innerHTML=bienOpts();
  const v=d||{date:TODAY,cat:'elec',sens:'out',...pre};
  $('#d-title').value=v.title||'';$('#d-cat').value=v.cat||'elec';$('#d-sens').value=v.sens||'out';$('#d-amt').value=v.montant??'';
  $('#d-date').value=v.date||TODAY;$('#d-from').value=v.emetteur||'';$('#d-bien').value=v.bienId||'';$('#d-notes').value=v.notes||'';
  majDocFile();picker($('#d-pick'),$('#d-pick-res'),choisirDoc);
  $('#d-del').hidden=!d;if(d)armDelete($('#d-del'),async()=>{await del('docs',d.id);dd.close()});
  dd.showModal();
}
const LU={texte:'texte du PDF',ocr:'reconnaissance des caractères (scan)',cache:'texte déjà lu',aucune:''};
function remplir(ch,tout){
  const set=(id,v)=>{const el=$(id);if(v==null||v==='')return;if(tout||!el.value)el.value=v};
  set('#d-title',ch.title);if(ch.cat&&(tout||!docEdit)){$('#d-cat').value=ch.cat;$('#d-sens').value=ch.sens||CAT[ch.cat]?.s||'out'}
  set('#d-amt',ch.montant);set('#d-date',ch.date);set('#d-from',ch.emetteur);set('#d-notes',ch.notes);
  if(ch.bienId&&(tout||!$('#d-bien').value))$('#d-bien').value=ch.bienId;
}
function majDocFile(){curFile($('#d-cur'),docAsset,()=>{docAsset=null;$('#d-lu').textContent='';majDocFile()})}
async function choisirDoc(f){
  docAsset={assetId:f.assetId,fileName:f.fileName,fileType:f.fileType};majDocFile();
  const msg=$('#d-lu'),btn=$('#d-save');btn.disabled=true;msg.textContent='Lecture du document…';
  try{
    const r=await api('/api/analyser/'+encodeURIComponent(f.assetId),{method:'POST'});
    remplir(r.champs,!docEdit);
    const n=Object.keys(r.champs).filter(k=>!['title','sens'].includes(k)&&r.champs[k]!==''&&r.champs[k]!=null).length;
    msg.textContent=r.methode==='aucune'||!r.caracteres?'Aucun texte lisible : champs devinés d\'après le dossier, complète à la main.':`Lu par ${LU[r.methode]||r.methode} : ${n} champ${n>1?'s':''} trouvé${n>1?'s':''}. Vérifie avant d'enregistrer.`;
  }catch(x){msg.textContent='Lecture impossible : '+x.message}
  btn.disabled=false;
}
$('#f-doc').addEventListener('submit',async e=>{
  if(e.submitter?.value!=='ok')return;e.preventDefault();
  const btn=$('#d-save');btn.disabled=true;btn.textContent='Enregistrement…';
  try{
    const data={...(docEdit||{}),title:$('#d-title').value.trim(),cat:$('#d-cat').value,sens:$('#d-sens').value,montant:numOrNull($('#d-amt').value),date:$('#d-date').value,emetteur:$('#d-from').value.trim(),bienId:$('#d-bien').value,notes:$('#d-notes').value.trim()};
    delete data.id;delete data.assetId;delete data.fileName;delete data.fileType;
    if(docAsset)Object.assign(data,docAsset);
    data.aClasser=false;
    await save('docs',docEdit?.id,data);dd.close();
  }catch(x){status('Enregistrement impossible : '+x.message)}
  btn.disabled=false;btn.textContent=docEdit?.aClasser?'Valider':'Enregistrer';
});

/* ---------- contrat ---------- */
const dc=$('#dlg-ct');let ctEdit=null,ctAsset=null;
function majCtFile(){curFile($('#c-cur'),ctAsset,()=>{ctAsset=null;majCtFile()})}
function openCt(c){
  ctEdit=c||null;ctAsset=c?.assetId?{assetId:c.assetId,fileName:c.fileName,fileType:c.fileType}:null;$('#f-ct').reset();$('#c-bien').innerHTML=bienOpts();
  $('#ct-h').textContent=c?'Modifier le contrat':'Nouveau contrat';
  const v=c||{type:'hab',per:12};
  $('#c-type').value=v.type||'hab';$('#c-four').value=v.fournisseur||'';$('#c-objet').value=v.objet||'';$('#c-num').value=v.numero||'';$('#c-amt').value=v.montant??'';
  $('#c-per').value=String(v.per||12);$('#c-ech').value=v.echeance||'';$('#c-bien').value=v.bienId||'';$('#c-contact').value=v.contact||'';$('#c-notes').value=v.notes||'';
  majCtFile();picker($('#c-pick'),$('#c-pick-res'),f=>{ctAsset={assetId:f.assetId,fileName:f.fileName,fileType:f.fileType};majCtFile()});
  $('#c-del').hidden=!c;if(c)armDelete($('#c-del'),async()=>{await del('contrats',c.id);dc.close()});
  dc.showModal();
}
$('#f-ct').addEventListener('submit',async e=>{
  if(e.submitter?.value!=='ok')return;e.preventDefault();
  try{
    const data={...(ctEdit||{}),type:$('#c-type').value,fournisseur:$('#c-four').value.trim(),objet:$('#c-objet').value.trim(),numero:$('#c-num').value.trim(),montant:numOrNull($('#c-amt').value),per:+$('#c-per').value,echeance:$('#c-ech').value,bienId:$('#c-bien').value,contact:$('#c-contact').value.trim(),notes:$('#c-notes').value.trim()};
    delete data.id;delete data.assetId;delete data.fileName;delete data.fileType;
    if(ctAsset)Object.assign(data,ctAsset);
    await save('contrats',ctEdit?.id,data);dc.close();
  }catch(x){status('Enregistrement impossible : '+x.message)}
});

/* ---------- bien ---------- */
const dbien=$('#dlg-bien');let bEdit=null;
function expRow(cat,n){const d=document.createElement('div');d.className='exp';d.innerHTML=`<select aria-label="Catégorie">${catOpts}</select><input type="number" min="1" max="52" aria-label="Nombre par an"><button type="button" aria-label="Retirer">✕</button>`;d.querySelector('select').value=cat;d.querySelector('input').value=n;d.querySelector('button').onclick=()=>d.remove();$('#b-exp').append(d)}
function setExp(list){$('#b-exp').innerHTML='';for(const e of list)expRow(e.cat??e[0],e.n??e[1])}
$('#b-add-exp').onclick=()=>expRow('travaux',1);
$('#b-reset-exp').onclick=()=>setExp(DEF[$('#b-reg').value]||[]);
$('#b-reg').onchange=()=>{$('#b-pinel-l').hidden=$('#b-reg').value!=='pinel';if(!bEdit)setExp(DEF[$('#b-reg').value]||[])};
function openBien(b){
  bEdit=b||null;$('#form-bien').reset();$('#b-h').textContent=b?'Modifier le bien':'Nouveau bien';
  const v=b||{regime:'lmnp'};
  $('#b-name').value=v.name||'';$('#b-reg').value=v.regime||'lmnp';$('#b-addr').value=v.adresse||'';$('#b-loc').value=v.locataire||'';$('#b-loyer').value=v.loyer??'';$('#b-charges').value=v.charges??'';
  $('#b-dossier').value=v.dossier||'';
  const doss=new Set();for(const f of Object.values(S.fichiers)){const p=f.chemin.split('/').slice(0,-1);for(let i=1;i<=Math.min(3,p.length);i++)doss.add(p.slice(0,i).join('/'))}
  $('#dossiers').innerHTML=[...doss].sort().map(x=>`<option value="${esc(x)}">`).join('');
  $('#b-bail').value=v.debutBail||'';$('#b-pinel').value=v.finPinel||'';$('#b-notes').value=v.notes||'';$('#b-pinel-l').hidden=v.regime!=='pinel';
  setExp(b?b.expected||[]:DEF.lmnp||[]);
  $('#b-del').hidden=!b;if(b)armDelete($('#b-del'),async()=>{await del('biens',b.id);dbien.close()});
  dbien.showModal();
}
$('#form-bien').addEventListener('submit',async e=>{
  if(e.submitter?.value!=='ok')return;e.preventDefault();
  const exp=[...$('#b-exp').children].map(r=>({cat:r.querySelector('select').value,n:Math.max(1,+r.querySelector('input').value||1)}));
  try{
    const data={...(bEdit||{}),name:$('#b-name').value.trim(),regime:$('#b-reg').value,adresse:$('#b-addr').value.trim(),locataire:$('#b-loc').value.trim(),loyer:numOrNull($('#b-loyer').value),charges:numOrNull($('#b-charges').value),debutBail:$('#b-bail').value,finPinel:$('#b-pinel').value,dossier:$('#b-dossier').value.trim().replace(/^\/+|\/+$/g,''),notes:$('#b-notes').value.trim(),expected:exp};
    delete data.id;const r=await save('biens',bEdit?.id,data);dbien.close();
    const n=r.fichesMisesAJour||0;if(n)status(`${n} fiche${n>1?'s':''} à classer rattachée${n>1?'s':''} à ${data.name}.`);
  }catch(x){status('Enregistrement impossible : '+x.message)}
});

/* ---------- clics ---------- */
document.addEventListener('click',e=>{
  const t=e.target.closest('[data-doc],[data-ct],[data-bien],[data-addfor]');if(!t)return;
  if(t.dataset.doc)openDoc(S.docs.find(d=>d.id===t.dataset.doc));
  else if(t.dataset.ct)openCt(S.contrats.find(c=>c.id===t.dataset.ct));
  else if(t.dataset.bien)openBien(S.biens.find(b=>b.id===t.dataset.bien));
  else if(t.dataset.addfor){const b=S.biens.find(x=>x.id===t.dataset.addfor);const cat=b?.expected?.[0]?.cat||'loyer';openDoc(null,{bienId:t.dataset.addfor,cat,sens:CAT[cat]?.s})}
});
$('#add').onclick=()=>$('#dlg-add').showModal();
$('#dlg-add').addEventListener('close',e=>{const v=e.target.returnValue;if(v==='doc')openDoc();else if(v==='ct')openCt();else if(v==='bien')openBien()});
$('#add-ct').onclick=()=>openCt();$('#add-bien').onclick=()=>openBien();

/* ---------- dossier de documents ---------- */
let EXCL=[];
function renderExcl(){
  $('#excl-list').innerHTML=EXCL.map(d=>`<div class="row" style="cursor:default"><span></span><span class="t" style="overflow-wrap:anywhere">${esc(d)}</span><button type="button" data-inclure="${esc(d)}">Ne plus exclure</button></div>`).join('')||'<p class="mute" style="margin:0">Aucun dossier exclu.</p>';
  $('#excl-list').querySelectorAll('[data-inclure]').forEach(b=>b.onclick=()=>exclure(EXCL.filter(x=>x!==b.dataset.inclure)));
  const doss=new Set();for(const f of Object.values(S.fichiers)){const p=f.chemin.split('/').slice(0,-1);for(let i=1;i<=p.length;i++)doss.add(p.slice(0,i).join('/'))}
  $('#dossiers-excl').innerHTML=[...doss].filter(d=>!EXCL.includes(d)).sort().map(x=>`<option value="${esc(x)}">`).join('');
}
async function exclure(liste){
  try{const r=await api('/api/exclusions',{method:'PUT',body:{dossiers:liste}});EXCL=r.exclus;renderExcl();
    status(r.lance?'Exclusions enregistrées : analyse du dossier en cours.':'Exclusions enregistrées : elles s\'appliqueront à la prochaine analyse.');scanAvant=true;setTimeout(suivreScan,500)}
  catch(x){status(x.message)}
}
$('#excl-add').onclick=()=>{const v=$('#excl-in').value.trim().replace(/^\/+|\/+$/g,'');if(!v)return;$('#excl-in').value='';exclure([...EXCL,v])};
let scanT=0,scanAvant=false,scanSig='';
const PHASE={inventaire:'inventaire des fichiers',lecture:'lecture des documents (texte et scans)'};
async function suivreScan(){
  clearTimeout(scanT);
  let e;try{e=await api('/api/scan')}catch{return}
  const c=e.compte||{};
  if(JSON.stringify(e.exclus||[])!==JSON.stringify(EXCL)){EXCL=e.exclus||[];renderExcl()}
  if(!e.configure)$('#sc-txt').innerHTML=`<b style="color:var(--red)">Dossier de documents non trouvé.</b> Ajoute le volume de ton dossier Google Drive dans docker-compose.yml (voir le README).`;
  else $('#sc-txt').innerHTML=`<b>${e.fichiers}</b> fichier${e.fichiers>1?'s':''} suivi${e.fichiers>1?'s':''}${e.introuvables?` · <b style="color:var(--red)">${e.introuvables} introuvable${e.introuvables>1?'s':''}</b>`:''}${e.fin?' · dernière analyse le '+new Date(e.fin*1000).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'}):''}`;
  $('#sc-run').hidden=!e.configure;$('#sc-run').disabled=e.enCours;
  if(e.enCours)$('#sc-prog').textContent=`Analyse en cours : ${PHASE[e.phase]||e.phase}… ${c.vus??0} fichiers vus, ${c.nouveaux??0} nouveaux${e.phase==='lecture'?`, ${c.lus??0} / ${c.aLire??0} lus`:''}.`;
  else if(e.erreur)$('#sc-prog').textContent='Erreur : '+e.erreur;
  else if(e.fin)$('#sc-prog').textContent=`Dernière analyse : ${c.nouveaux||0} nouveau${c.nouveaux>1?'x':''}, ${c.deplaces||0} déplacé${c.deplaces>1?'s':''} ou renommé${c.deplaces>1?'s':''}, ${c.modifies||0} modifié${c.modifies>1?'s':''}, ${c.introuvables||0} introuvable${c.introuvables>1?'s':''}, ${c.supprimees||0} fiche${c.supprimees>1?'s':''} à classer supprimée${c.supprimees>1?'s':''}${c.exclues?` (+ ${c.exclues} dans les dossiers exclus)`:''}, ${c.retrouves||0} retrouvé${c.retrouves>1?'s':''}.`;
  else $('#sc-prog').textContent='';
  const sig=[c.nouveaux,c.deplaces,c.introuvables,c.lus].join();
  if((e.enCours&&sig!==scanSig)||(scanAvant&&!e.enCours))await charger();
  scanAvant=e.enCours;scanSig=sig;
  if(e.enCours||location.hash==='#dossier')scanT=setTimeout(suivreScan,e.enCours?3000:30000);
}
$('#sc-run').onclick=async()=>{try{await api('/api/scan',{method:'POST'});scanAvant=true;setTimeout(suivreScan,500)}catch(x){status(x.message)}};

/* ---------- connexion ---------- */
let ETAT={};
function showLogin(){
  $('#login').hidden=false;
  $('#l-google').hidden=ETAT.auth!=='google';$('#l-mdp').hidden=ETAT.auth!=='motdepasse';
  const err=new URLSearchParams(location.search).get('erreur');
  if(err)$('#l-err').textContent=err==='refuse'?'Ce compte Google n\'est pas autorisé.':'La connexion Google a échoué.';
}
$('#f-login').addEventListener('submit',async e=>{
  e.preventDefault();$('#l-err').textContent='';
  try{await api('/api/login',{method:'POST',body:{password:$('#l-pass').value,code:$('#l-code').value}});$('#l-pass').value='';$('#l-code').value='';await demarrer()}
  catch(x){$('#l-err').textContent=x.message}
});
$('#r-logout').onclick=async()=>{await api('/api/logout',{method:'POST'}).catch(()=>{});location.reload()};

/* ---------- réglages ---------- */
function renderReglages(){
  const m=ETAT.maj||{};
  $('#r-version').textContent='Version installée : '+(m.version||'?')+(m.disponible?` · nouvelle version ${m.nouvelle.version} disponible`:'')+(m.verifie?` · vérifié le ${new Date(m.verifie*1000).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'})}`:'');
  $('#r-maj').hidden=!(m.disponible&&m.watchtower);
  $('#r-auth').textContent={google:'Connexion par compte Google'+(ETAT.user?' ('+ETAT.user+')':''),motdepasse:'Connexion par mot de passe + code',aucune:'Aucune connexion : à n\'utiliser qu\'en réseau local.'}[ETAT.auth]||'';
  $('#r-logout').hidden=ETAT.auth==='aucune';$('#r-secu').hidden=ETAT.auth!=='aucune';
  const b=$('#maj-bandeau');
  if(m.disponible){b.hidden=false;b.innerHTML=`<div><span>Nouvelle version ${esc(m.nouvelle.version)} disponible.</span>${m.watchtower?'<button id="b-maj">Mettre à jour</button>':''}<a href="#reglages" style="color:inherit">Détails</a></div>`;$('#b-maj')?.addEventListener('click',lancerMaj)}else b.hidden=true;
  if(m.disponible&&m.nouvelle?.notes)$('#r-maj-msg').textContent=m.nouvelle.notes;
}
async function lancerMaj(){
  $('#r-maj-msg').textContent='Mise à jour en cours…';
  try{const r=await api('/api/maj',{method:'POST'});$('#r-maj-msg').textContent=r.message;status(r.message)}catch(x){$('#r-maj-msg').textContent=x.message}
}
$('#r-maj').onclick=lancerMaj;
$('#r-verif').onclick=async()=>{
  const btn=$('#r-verif');btn.disabled=true;$('#r-maj-msg').textContent='Vérification sur GitHub…';
  try{const m=await api('/api/maj/verifier',{method:'POST'});ETAT.maj=m;renderReglages();
    $('#r-maj-msg').textContent=!m.joignable?'GitHub injoignable depuis le NAS : nouvel essai automatique dans 10 minutes.':m.disponible?(m.watchtower?`Version ${m.nouvelle.version} disponible : clique sur « Installer la mise à jour ».`:`Version ${m.nouvelle.version} disponible, mais le bouton de mise à jour demande WATCHTOWER_HTTP_API_TOKEN dans admin.env. Mets à jour depuis Container Manager.`):'Tu as la dernière version.';
  }catch(x){$('#r-maj-msg').textContent=x.message}
  btn.disabled=false;
};
$('#s-gen').onclick=async()=>{
  try{const r=await api('/api/securite/generer',{method:'POST',body:{password:$('#s-mdp').value}});
    $('#s-res').hidden=false;$('#s-lignes').textContent=r.lignes;
    const img=new Image();img.alt='QR code à scanner';img.src='data:image/svg+xml;base64,'+btoa(r.qr);$('#s-qr').replaceChildren(img);$('#s-mdp').value='';
  }catch(x){status(x.message)}
};
$('#s-copier').onclick=()=>navigator.clipboard.writeText($('#s-lignes').textContent).then(()=>{$('#s-copier').textContent='Copié'},()=>{});

async function demarrer(){
  try{ETAT=await api('/api/etat')}catch(e){status('Serveur injoignable.');return}
  if(!ETAT.connecte){showLogin();return}
  $('#login').hidden=true;
  if(location.search)history.replaceState(null,'',location.pathname+location.hash);
  try{setRef(await api('/api/referentiel'))}catch(e){return}
  renderReglages();await charger();suivreScan();
}
demarrer();
}
