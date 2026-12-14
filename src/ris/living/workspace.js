const $=q=>document.querySelector(q), panel=$('article'), status=$('#status');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const array=s=>s.split(',').map(v=>v.trim()).filter(Boolean);
const fields=['My Research Fields','Personalized Discovery Feed','Research Library','Paper Blog','Architecture Explorer','Scientific Figure Explorer','Research Comparison','Custom Book Generator','Research Assistant','Book Edition History'];
let home,profile;
async function api(path,data,method=data?'POST':'GET'){
 // One login with RIS Online: the HttpOnly session cookie authenticates; X-RIS-Request marks writes as same-site.
 const r=await fetch('/api/workspace/'+path,{method,credentials:'same-origin',headers:{'X-RIS-Request':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
 if(r.status===401){location.href='/?next=workspace';throw Error('Please sign in');}
 const json=await r.json();
 if(!r.ok) throw Error(typeof json.detail==='string'?json.detail:'Review the selected fields and values.');
 return json;
}
window.addEventListener('unhandledrejection',e=>status.textContent=e.reason.message);
const check=(name,value,label,selected)=>`<label><input type="checkbox" name="${name}" value="${esc(value)}" ${selected?'checked':''}>${esc(label)}</label>`;
const input=(name,label,items)=>`<label>${label}<input name="${name}" value="${esc(items)}"></label>`;
const choice=(name,items,current)=>`<select aria-label="${name}" name="${name}">${items.map(x=>`<option ${x===current?'selected':''}>${esc(x)}</option>`).join('')}</select>`;
const depth=['overview','technical','advanced'];
async function save(){profile=await api('preferences',profile,'PUT');status.textContent='Saved to your account'}
function preferences(){
 panel.innerHTML=`<p>Choose any combination of fields and subfields. Custom topics and exclusions refine your local feed.</p>
 <form><div class="grid">${Object.entries(home.fields).map(([field,children])=>`<section><h2>${check('interest',field,field,profile.interests.includes(field))}</h2>${children.map(c=>check('interest',c,c,profile.interests.includes(c))).join('')}</section>`).join('')}</div>
 ${input('topics','Custom topics, comma separated',profile.topics)}${input('excluded','Excluded topics',profile.excluded)}
 ${input('content','Preferred content, e.g. code, experiments',profile.content)}${input('subscriptions','Book subscription job IDs, comma separated',profile.subscriptions)}
 Reading depth ${choice('depth',depth,profile.depth)} <button>Save interests</button></form>`;
 panel.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const f=new FormData(e.target);
  profile.interests=f.getAll('interest');profile.depth=f.get('depth');
  for(const k of ['topics','excluded','content','subscriptions'])profile[k]=array(f.get(k));
  await save();
 };
}
function literature(){
 panel.innerHTML=`<p>Ranked by interest, independent of scientific quality. Daily and weekly views retain original source windows.</p>
 <form>${choice('cadence',['weekly','daily'])} <button>Refresh local feed</button></form>
 <form id="history"><summary>Historical search</summary><p>Only the terms you submit here go to the chosen public service.</p><input required placeholder="Public keywords">${choice('source',['arxiv','openalex'])} <button>Search</button></form>
 <div id="rows"></div><button id="more">Show more</button>`;
 const rows=$('#rows'),more=$('#more');
 async function show(){
  const items=await api('feed?cadence='+$('select').value);let offset=0;
  rows.innerHTML=`<p>${items.length} papers · source ranks retained</p>`;
  more.onclick=()=>{
   rows.insertAdjacentHTML('beforeend',items.slice(offset,offset+25).map((r,i)=>`<section>
   <small>${esc(r.period)} · ${esc(r.window)} · SOURCE #${esc(r.rank)} · ${esc(r.upvotes)} UPVOTES</small>
   <h2>${esc(r.title)}</h2><p>${esc(r.labels.join(' / ')||'Unclassified')} · ${esc(r.uncertainty)}</p>
   Relevance ${r.score.toFixed(3)} · <button data-pin="${offset+i}">${profile.bookmarks.includes(r.paper_key)?'Remove bookmark':'Bookmark'}</button></section>`).join(''));
   offset+=25;more.hidden=offset>=items.length;
  };
  rows.onclick=async e=>{
   if(!e.target.hasAttribute('data-pin'))return;
   const key=items[+e.target.dataset.pin].paper_key;
   const pinned=profile.bookmarks.includes(key);
   profile.bookmarks=pinned?profile.bookmarks.filter(k=>k!==key):[...profile.bookmarks,key];
   await save();e.target.textContent=pinned?'Bookmark':'Remove bookmark';
  };more.click();
 }
 panel.querySelector('form').onsubmit=e=>{e.preventDefault();show()};
 $('#history').onsubmit=async e=>{
  e.preventDefault();const results=await api('history-search',{source:$('#history select').value,query:$('#history input').value});
  more.hidden=true;rows.innerHTML=results.map(r=>`<section>${esc(r.year)} · ${esc(r.title)}<p>${esc(r.id)}</p></section>`).join('')||'No matches';
 };show();
}
async function library(i){
 const route=['','','blog/','blog/','arch/','figures/','figures/'][i];
 panel.innerHTML=`<div class="grid">${Object.entries(home.papers).map(([mid,p])=>`<section><small>arXiv ${p.id}</small>
 <h2>${esc(p.title)}</h2>${i===2?`<a href="/#/blog/arxiv:${encodeURIComponent(p.id)}">Read blog</a>`:home.studio?`<a href="${home.studio}/#/${route}${i===4?mid:p.id}${i===6?'/'+(p.id==='2005.12872'?'2010.04159':'2005.12872'):''}" target="_blank" rel="noopener">Open ${esc(fields[i])} ↗</a>`:'<p>Opens in the Studio, which needs the engineer role.</p>'}
 ${i===2?`${check('follow',mid,'Follow',profile.followed.includes(mid))}<label>Read (%)<input type="number" min="0" max="100" data-id="${mid}" value="${Math.round(100*(profile.progress[mid]||0))}"></label>`:''}</section>`).join('')}</div>`;
 if(i===2){
  panel.insertAdjacentHTML('beforeend','<button>Save library</button><h2>Bookmarks</h2><div id="saved"></div>');
  panel.querySelector('button').onclick=async()=>{
   profile.followed=[...panel.querySelectorAll(':checked')].map(x=>x.value);
   panel.querySelectorAll('[data-id]').forEach(x=>profile.progress[x.dataset.id]=Number(x.value)/100);await save();
  };
  const saved=$('#saved'),items=await api('feed');
  saved.innerHTML=profile.bookmarks.map(k=>`<section>${esc(items.find(x=>x.paper_key===k)?.title||k)}</section>`).join('');
 }
}
function generator(){
 const s=home.selection;
 panel.innerHTML=`<form><h2>Detector study edition</h2><p>Available evidence covers Computer Vision / Object detection. Other fields remain available for discovery.</p>
 ${input('topic','Reading topic',s.topic)} Depth ${choice('depth',depth,profile.depth)} Coverage ${choice('coverage',['selected','foundations','extended'],s.coverage)}
 <div class="grid">${['papers','repositories'].map(key=>`<div><h3>${key}</h3>${Object.entries(home.papers).map(([m,p])=>check(key,m,p.title,true)).join('')}</div>`).join('')}</div>
 <h3>Include</h3>${['originals','diagrams','maths','code','netron','experiments'].map(k=>check(k,k,k,true)).join('')}
 <h3>Formats</h3>${['html','epub','pdf'].map(k=>check('formats',k,k,k!=='pdf')).join('')}
 Requested update interval ${choice('frequency',['manual','daily','weekly','monthly'])}
 <p>Draft only. To request updates from newly ingested papers, add the finished job ID under My Research Fields. Only public arXiv IDs are retrieved. Each update needs review.</p><button>Preview contents</button><div id="plan"></div></form>`;
 const form=panel.querySelector('form');
 form.oninput=()=>$('#plan').innerHTML='';
 form.onsubmit=async e=>{
  e.preventDefault();const f=new FormData(form),spec={...s},box=$('#plan');
  for(const k in s)if(f.has(k)||Array.isArray(s[k])||typeof s[k]==='boolean')spec[k]=Array.isArray(s[k])?f.getAll(k):typeof s[k]==='boolean'?f.has(k):f.get(k);
  const list=await api('plan',spec);
  box.innerHTML='<ol>'+list.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ol><button type="button">Build draft</button>';
  box.querySelector('button').onclick=async()=>{await api('books',spec);openView(9)};
 };
}
function assistant(){
 panel.innerHTML='<form><h2>Find supporting passages</h2><p>Local retrieval from the five papers. Check the original page before citing a claim.</p><input required placeholder="How does deformable attention work?"><button>Find evidence</button></form><div id="answers"></div>';
 panel.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const refs=await api('assistant',{query:panel.querySelector('input').value});
  $('#answers').innerHTML=refs.map(([,id,s,url])=>`<section>${esc(s)}<p><a target="_blank" rel="noopener" href="${esc(url)}">${esc(id)} ↗</a></p></section>`).join('')||'No supporting passage found.';
 };
}
async function editions(){
 panel.innerHTML='<button>Refresh jobs</button><p>Local drafts require editorial review before publication.</p><div id="books"></div>';
 panel.querySelector('button').onclick=editions;
 const box=$('#books'),jobs=await api('books');
 box.innerHTML=jobs.map(j=>`<section><small>${esc(j.state)} · ${esc(j.job)}</small><h2>${esc(j.result?.title||'Detector study edition')}</h2>
 ${Object.entries(j.result?.outputs||{}).map(([k,v])=>`<a target="_blank" rel="noopener" href="/workspace/edition/${esc(j.result.job)}/${esc(v.file)}">${esc(k.toUpperCase())}</a>`).join(' · ')}</section>`).join('')||'No editions yet';
 for(const [i,section] of [...box.children].entries()){
   const j=jobs[i];
   if(!j.result?.job.startsWith('J-')||j.state!=='SUCCEEDED')continue;
   section.insertAdjacentHTML('beforeend','<details><summary>Propose a chapter update</summary><form><p>Retrieve a public paper from arXiv by ID. No automatic publication.</p><input required placeholder="arXiv identifier"><button>Request review draft</button></form></details>');
   section.querySelector('form').onsubmit=async e=>{
     e.preventDefault();await api('updates',{base:j.job,arxiv_id:section.querySelector('input').value.trim()});editions();
   };
 }
}
function openView(i){
 if(i===3){location.href='/#/blog';return}
 document.querySelectorAll('nav button').forEach((b,k)=>b.classList.toggle('active',k===i));
 $('h1').textContent=fields[i];panel.innerHTML='';status.textContent='';
 if(i===0)preferences();else if(i===1)literature();else if(i<7)library(i);else if(i===7)generator();else if(i===8)assistant();else editions();
 window.scrollTo(0,0);
}
async function start(){
 home=await api('home');profile=home.profile;if(home.studio)$('#console').href=home.studio;else $('#console').remove();$('#who').textContent=home.user.toUpperCase();
 fields.forEach((label,i)=>{const b=document.createElement('button');b.textContent=label;b.onclick=()=>openView(i);$('nav').append(b)});
 openView(0);
}
$('#signout').onclick=async()=>{await fetch('/api/logout',{method:'POST',credentials:'same-origin',headers:{'X-RIS-Request':'1'}});location.href='/'};
delete sessionStorage.risAccess; // the old per-tab workspace key is no longer used
start();
