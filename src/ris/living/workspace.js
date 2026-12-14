const $=q=>document.querySelector(q), panel=$('article'), status=$('#status');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const array=s=>s.split(',').map(v=>v.trim()).filter(Boolean);
const fields=['My Research Fields','Personalized Discovery Feed','Research Library','Paper Blog','Architecture Explorer','Scientific Figure Explorer','Research Comparison','Custom Book Generator','Research Assistant','Book Edition History'];
let home,profile,active=-1,refreshView=null,saving=0,dirty=false,generation=0;
let pending=Promise.resolve();
async function api(path,data,method=data?'POST':'GET'){
 // One login with RIS Online: the HttpOnly session cookie authenticates; X-RIS-Request marks writes as same-site.
 const r=await fetch(path.startsWith('/api/')?path:'/api/workspace/'+path,{method,credentials:'same-origin',headers:{'X-RIS-Request':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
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
async function save(change){
 saving++;generation++;
 status.textContent='Saving…';
 const request=pending.then(()=>api('preferences',change,'PATCH'));
 pending=request.catch(()=>{});
 try{
  profile=await request;
  status.textContent='Saved to your account';
 }finally{saving--;generation++}
}
function preferences(){
 panel.innerHTML=`<p>Choose any combination of fields and subfields. Custom topics and exclusions refine your local feed.</p>
 <form><div class="grid">${Object.entries(home.fields).map(([field,children])=>`<section><h2>${check('interest',field,field,profile.interests.includes(field))}</h2>${children.map(c=>check('interest',c,c,profile.interests.includes(c))).join('')}</section>`).join('')}</div>
 ${input('topics','Custom topics, comma separated',profile.topics)}${input('excluded','Excluded topics',profile.excluded)}
 ${input('content','Preferred content, e.g. code, experiments',profile.content)}${input('subscriptions','Book subscription job IDs, comma separated',profile.subscriptions)}
 Reading depth ${choice('depth',depth,profile.depth)} <button>Save interests</button></form>`;
 panel.querySelector('form').oninput=()=>{dirty=true};
 panel.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const f=new FormData(e.target);
  const changes={interests:f.getAll('interest'),depth:f.get('depth')};
  for(const k of ['topics','excluded','content','subscriptions'])changes[k]=array(f.get(k));
  for(const k of Object.keys(changes))if(JSON.stringify(changes[k])===JSON.stringify(profile[k]))delete changes[k];
  const form=e.target;
  await save(changes);
  if(form.isConnected){dirty=false;preferences()}
 };
}
function literature(){
 panel.innerHTML=`<p>Ranked by your interests. Daily and weekly listings come from Hugging Face Papers.</p>
 <form id="listing">${choice('cadence',['weekly','daily'])} <button>Refresh feed</button>
 <span id="feed-status" role="status"></span></form>
 <form id="history"><summary>Historical search</summary><p>Only the terms you submit here go to the chosen public service.</p><input required placeholder="Public keywords">${choice('source',['arxiv','openalex'])} <button>Search</button></form>
 <div id="rows"></div><button id="more">Show more</button>`;
 const rows=$('#rows'),more=$('#more'),form=$('#listing'),message=$('#feed-status');
 let serial=0,history=false,signature='',limit=25,lastCheck=0;
 async function show(refresh=false){
  const id=++serial, cadence=form.elements.cadence.value;
  history=false;
  if(refresh){
   message.textContent='Checking current listings…';
   lastCheck=Date.now();
   try{
    const r=await api('refresh?cadence='+cadence,{});
    if(id!==serial || !rows.isConnected)return;
    message.textContent=r.records?`Checked ${r.period} · ${r.records} entries`:'No submissions yet. Showing saved listings.';
   }catch(error){if(id===serial)message.textContent=error.message}
  }
  if(id!==serial || !rows.isConnected)return;
  const items=await api('feed?cadence='+cadence);
  if(id!==serial || !rows.isConnected)return;
  const next=JSON.stringify([cadence,items,profile.bookmarks]);
  if(next===signature)return;
  signature=next;
  const latest=items.reduce((v,r)=>r.period>v?r.period:v,'');
  function draw(){
   rows.innerHTML=`<p>${items.length} papers · latest listing ${esc(latest||'unavailable')} · source ranks retained</p>`+
    items.slice(0,limit).map((r,i)=>`<section>
     <small>${esc(r.window)} · SOURCE #${esc(r.rank)} · ${esc(r.upvotes)} UPVOTES</small>
     <h2>${esc(r.title)}</h2><p>${esc(r.labels.join(' / ')||'Unclassified')} · ${esc(r.uncertainty)}</p>
     Relevance ${r.score.toFixed(3)} · <button data-pin="${i}">${profile.bookmarks.includes(r.paper_key)?'Remove bookmark':'Bookmark'}</button></section>`).join('');
   more.hidden=limit>=items.length;
  }
  more.onclick=()=>{limit+=25;draw()};
  rows.onclick=async e=>{
   if(!e.target.hasAttribute('data-pin'))return;
   const key=items[+e.target.dataset.pin].paper_key;
   await save({bookmarks:{[key]:!profile.bookmarks.includes(key)}});
   if(id===serial)draw();
  };
  draw();
 }
 form.onsubmit=e=>{e.preventDefault();limit=25;show(true)};
 form.elements.cadence.onchange=()=>{limit=25;show(true)};
 $('#history').onsubmit=async e=>{
  e.preventDefault();const id=++serial;history=true;signature='';
  const results=await api('history-search',{source:$('#history select').value,query:$('#history input').value});
  if(id!==serial || !rows.isConnected)return;
  more.hidden=true;rows.innerHTML=results.map(r=>`<section>${esc(r.year)} · ${esc(r.title)}<p>${esc(r.id)}</p></section>`).join('')||'No matches';
 };
 refreshView=()=>{if(!history && message.textContent!=='Checking current listings…')return show(Date.now()-lastCheck>300000)};
 show().then(()=>{if(rows.isConnected && !history && !lastCheck)show(true)});
}

function library(){
 panel.innerHTML=`<form id="filters"><input type="search" placeholder="Title, author or paper ID" aria-label="Search library">
 <select aria-label="Library filter"><option value="all">All papers</option><option value="blog">With analysis</option>
 <option value="follow">Following</option><option value="pin">Bookmarks</option></select>
 <p id="total"></p></form><div id="library" class="grid"></div><button id="show-more">Show more</button>`;
 const grid=$('#library'),total=$('#total'),more=$('#show-more'),q=$('#filters input'),filter=$('#filters select');
 const aliases=new Map(Object.entries(home.papers).map(([mid,p])=>['arxiv:'+p.id,mid]));
 const follows=pid=>profile.followed.includes(pid)||profile.followed.includes(aliases.get(pid));
 let papers=[],limit=24,serial=0,signature='';
 function draw(){
  const visible=papers.filter(p=>{
   const pid=p.paper_id;
   const match={all:true,blog:p.analysed,follow:follows(pid),pin:profile.bookmarks.includes(pid)};
   return match[filter.value] && [p.title,pid,...(p.authors||[])].join(' ').toLowerCase().includes(q.value.trim().toLowerCase());
  });
  total.textContent=`${visible.length} matching · ${papers.filter(p=>p.catalog).length} catalog records · ${papers.filter(p=>p.analysed).length} blogs · ${profile.bookmarks.length} bookmarks`;
  grid.innerHTML=visible.slice(0,limit).map(p=>{
   const pid=p.paper_id,aid=pid.startsWith('arxiv:')?pid.slice(6):null;
   const progress=profile.progress[pid]??profile.progress[aliases.get(pid)]??0;
   return `<section data-paper="${esc(pid)}"><small>${esc(pid)}</small><h2>${esc(p.title||pid)}</h2>
   ${p.catalog?`<a href="/#/paper/${encodeURIComponent(pid)}">Open paper</a>`:aid?`<a href="https://arxiv.org/abs/${encodeURIComponent(aid)}" target="_blank" rel="noopener">Open on arXiv</a>`:''}
   ${p.analysed?` · <a href="/#/blog/${encodeURIComponent(pid)}">Read blog</a>`:''}
   ${aid && p.catalog?check('follow',pid,'Follow revisions',follows(pid)):''}
   ${check('pin',pid,'Bookmark',profile.bookmarks.includes(pid))}
   <label>Read (%)<input type="number" name="progress" min="0" max="100" value="${Math.round(progress*100)}"></label></section>`;
  }).join('')||'<p>No matching papers.</p>';
  more.hidden=limit>=visible.length;
 }
 $('#filters').onsubmit=e=>e.preventDefault();
 q.oninput=filter.onchange=()=>{limit=24;draw()};
 more.onclick=()=>{limit+=24;draw()};
 grid.onchange=async e=>{
  const el=e.target,pid=el.closest('section').dataset.paper;
  if(!el.reportValidity())return;
  const change=el.name==='progress'?{progress:{[pid]:Number(el.value)/100}}:
   el.name==='pin'?{bookmarks:{[pid]:el.checked}}:{followed:{[pid]:el.checked}};
  if(change.followed && aliases.has(pid))change.followed[aliases.get(pid)]=false;
  try{await save(change)}finally{if(grid.isConnected)draw()}
 };
 refreshView=async()=>{
  const id=++serial;
  const [catalog,titles]=await Promise.all([api('/api/catalog'),api('bookmarks')]);
  if(id!==serial||!grid.isConnected||saving||grid.contains(document.activeElement))return;
  const next=JSON.stringify([catalog,titles,profile.bookmarks,profile.followed,profile.progress]);
  if(next===signature)return;
  signature=next;
  const records=new Map(catalog.map(p=>[p.paper_id,{...p,catalog:true}]));
  for(const key of profile.bookmarks)if(!records.has(key))records.set(key,{paper_id:key,title:titles[key]||key});
  papers=[...records.values()];draw();
 };
 refreshView();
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
  box.querySelector('button').onclick=async()=>{const {job}=await api('books',spec);if(box.isConnected)openView(9,job)};
 };
}
function assistant(){
 panel.innerHTML='<form><h2>Find supporting passages</h2><p>Local retrieval from the five papers. Check the original page before citing a claim.</p><input required placeholder="How does deformable attention work?"><button>Find evidence</button></form><div id="answers"></div>';
 panel.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const refs=await api('assistant',{query:panel.querySelector('input').value});
  $('#answers').innerHTML=refs.map(([,id,s,url])=>`<section>${esc(s)}<p><a target="_blank" rel="noopener" href="${esc(url)}">${esc(id)} ↗</a></p></section>`).join('')||'No supporting passage found.';
 };
}
function editions(selected){
 panel.innerHTML='<button>Refresh jobs</button><p>Local drafts require editorial review before publication.</p><div id="books" aria-live="polite">Loading editions…</div>';
 const box=$('#books'),cards=new Map();
 let serial=0,timer;
 async function submit(button,path,args){
  button.disabled=true;
  try{
   const {job}=await api(path,args);
   if(box.isConnected){selected=job;await refresh();window.scrollTo(0,0)}
  }finally{button.disabled=false}
 }
 function card(j){
  const section=document.createElement('section');
  section.dataset.job=j.job;
  const label=j.kind==='reference'?'Reference edition':j.kind==='living_patch'?
   'Chapter update · '+j.base+' · '+j.arxiv_id:'Study draft';
  const links=Object.entries(j.result?.outputs||{}).map(([k,v])=>{
   const file=v.file.split('/').map(encodeURIComponent).join('/');
   return `<a target="_blank" rel="noopener" href="/workspace/edition/${encodeURIComponent(j.result.job)}/${file}">${esc(k.toUpperCase())}</a>`;
  });
  section.innerHTML=`<small>${esc(label)} · ${esc(j.job)}</small>
   <h2>${esc(j.result?.title||j.topic||'Detector study edition')}</h2>
   <p><strong>${esc(j.state)}</strong> · ${esc(new Date(j.updated).toLocaleString())}</p>
   ${links.join(' · ')}`;
  if(j.kind==='living_book'&&!['PENDING','RUNNING'].includes(j.state)){
   const button=document.createElement('button');
   button.textContent=j.state==='SUCCEEDED'?'Build next edition':'Retry build';
   button.onclick=()=>submit(button,'books/'+j.job+'/rebuild',{});
   section.append(' ',button);
   if(j.state==='SUCCEEDED'){
    section.insertAdjacentHTML('beforeend','<details><summary>Propose a chapter update</summary><form><p>Retrieve a public paper from arXiv by ID. No automatic publication.</p><input required placeholder="arXiv identifier"><button>Request review draft</button></form></details>');
    section.querySelector('form').onsubmit=e=>{
     e.preventDefault();
     submit(e.currentTarget.querySelector('button'),'updates',{base:j.job,arxiv_id:section.querySelector('input').value.trim()});
    };
   }
  }
  return section;
 }
 async function refresh(){
  clearTimeout(timer);
  const id=++serial;
  let jobs;
  try{jobs=await api('books')}
  catch(error){
   if(box.isConnected&&id===serial)status.textContent='Could not refresh jobs. '+error.message;
   return;
  }
  if(!box.isConnected||id!==serial)return;
  const match=jobs.find(j=>j.job===selected);
  status.textContent=match?'Requested job '+selected+' · '+match.state:
    jobs.length+' jobs and editions · Updated '+new Date().toLocaleTimeString();
  if(match)jobs=[match,...jobs.filter(j=>j!==match)];
  const visible=new Set(jobs.map(j=>j.job));
  for(const [key,entry] of cards)if(!visible.has(key)){entry.node.remove();cards.delete(key)}
  if(!cards.size)box.textContent=jobs.length?'':'No editions yet';
  // Leave unchanged cards in place so polling never resets an open chapter form.
  jobs.forEach((j,i)=>{
   const signature=JSON.stringify(j);
   let entry=cards.get(j.job);
   if(entry?.signature!==signature){
    entry?.node.remove();
    entry={signature,node:card(j)};
    cards.set(j.job,entry);
   }
   if(box.children[i]!==entry.node)box.insertBefore(entry.node,box.children[i]||null);
  });
  if(jobs.some(j=>['PENDING','RUNNING'].includes(j.state))){
   timer=setTimeout(()=>{if(box.isConnected&&!document.hidden)refresh()},2500);
  }
 }
 panel.querySelector('button').onclick=()=>refresh();
 refreshView=refresh;
 refresh();
}
function openView(i,selected){
 if(i===3){location.href='/#/blog';return}
 if(i>=4 && i<=6 && home.studio){
  location.href=home.studio+(i===4?'/#/arch':'/#/figures');
  return;
 }
 generation++;active=i;refreshView=null;dirty=false;
 document.querySelectorAll('nav button').forEach((b,k)=>b.classList.toggle('active',k===i));
 $('h1').textContent=fields[i];panel.innerHTML='';status.textContent='';
 if(i===0)preferences();else if(i===1)literature();else if(i===2)library();
 else if(i<7)panel.textContent='Open Studio with an engineer account on the host Mac.';
 else if(i===7)generator();else if(i===8)assistant();else editions(selected);
 window.scrollTo(0,0);
}
async function sync(){
 if(!home||saving||document.hidden)return;
 const request=++generation;
 const next=await api('home');
 if(request!==generation||saving)return;
 if(next.user!==home.user||next.studio!==home.studio){location.reload();return}
 const changed=JSON.stringify(profile)!==JSON.stringify(next.profile);
 if(changed && dirty){status.textContent='Changes on another device. Save your edits to merge.';return}
 home=next;profile=home.profile;
 if(changed && active===0)preferences();
 if(refreshView)await refreshView();
}
async function start(){
 home=await api('home');profile=home.profile;if(home.studio)$('#console').href=home.studio;else $('#console').remove();$('#who').textContent=home.user.toUpperCase();
 fields.forEach((label,i)=>{const b=document.createElement('button');b.textContent=label;b.onclick=()=>openView(i);$('nav').append(b)});
 openView(0);
 window.addEventListener('focus',sync);
 document.addEventListener('visibilitychange',sync);
 window.addEventListener('pageshow',e=>{if(e.persisted)sync()});
 setInterval(sync,15000);
}
$('#signout').onclick=async()=>{await fetch('/api/logout',{method:'POST',credentials:'same-origin',headers:{'X-RIS-Request':'1'}});location.href='/'};
delete sessionStorage.risAccess;
start();
