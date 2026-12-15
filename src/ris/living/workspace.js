const $=q=>document.querySelector(q), panel=$('article'), status=$('#status');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const array=s=>s.split(',').map(v=>v.trim()).filter(Boolean);
const fields=['My Research Fields','Personalized Discovery Feed','Research Library','Paper Blog','Architecture Explorer','Scientific Figure Explorer','Research Comparison','Custom Book Generator','Research Assistant','Book Edition History'];
let home,profile,active=-1,refreshView=null,saving=0,dirty=false,generation=0;
let pending=Promise.resolve();
async function api(path,data,method=data?'POST':'GET'){
 // One login with RIS Online: the HttpOnly session cookie authenticates; X-RIS-Request marks writes as same-site.
 const r=await fetch(path.startsWith('/')?path:'/api/workspace/'+path,{method,credentials:'same-origin',headers:{'X-RIS-Request':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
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
function policies(){
 const opts=[["EXTRACTIVE","Plan C · Extractive"],["LOCAL_ONLY","Plan L · Local only"]];
 if(home.gemini)opts.push(["HYBRID","Plan A · Gemini with local fallback"]);
 return '<select name="policy" aria-label="Reasoning policy">'+opts.map(([key,label])=>`<option value="${key}" ${key===profile.policy?'selected':''}>${label}</option>`).join('')+'</select>';
}
function preferences(){
 panel.innerHTML=`<p>Choose any combination of fields and subfields. Custom topics and exclusions refine your local feed.</p>
 <form><div class="grid">${Object.entries(home.fields).map(([field,children])=>`<section><h2>${check('interest',field,field,profile.interests.includes(field))}</h2>${children.map(c=>check('interest',c,c,profile.interests.includes(c))).join('')}</section>`).join('')}</div>
 ${input('topics','Custom topics, comma separated',profile.topics)}${input('excluded','Excluded topics',profile.excluded)}
 ${input('content','Preferred content, e.g. code, experiments',profile.content)}${input('subscriptions','Book subscription job IDs, comma separated',profile.subscriptions)}
 Reading depth ${choice('depth',depth,profile.depth)} <p>Preferred book policy ${policies()}</p><button>Save interests</button></form>`;
 panel.querySelector('form').oninput=()=>{dirty=true};
 panel.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const f=new FormData(e.target);
  const changes={interests:f.getAll('interest'),depth:f.get('depth'),policy:f.get('policy')};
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
 <option value="follow">Following</option><option value="pin">Bookmarks</option><option value="recent">Recently read</option></select>
 <p id="total"></p></form><div id="library" class="grid"></div><button id="show-more">Show more</button>`;
 const grid=$('#library'),total=$('#total'),more=$('#show-more'),q=$('#filters input'),filter=$('#filters select');
 const aliases=new Map(Object.entries(home.papers).map(([mid,p])=>['arxiv:'+p.id,mid]));
 const follows=pid=>profile.followed.includes(pid)||profile.followed.includes(aliases.get(pid));
 let papers=[],limit=24,serial=0,signature='';
 function draw(){
  const visible=papers.filter(p=>{
   const pid=p.paper_id;
   const match={recent:!!profile.history?.[pid],all:true,blog:p.analysed,follow:follows(pid),pin:profile.bookmarks.includes(pid)};
   return match[filter.value] && [p.title,pid,...(p.authors||[])].join(' ').toLowerCase().includes(q.value.trim().toLowerCase());
  });
  if(filter.value==="recent")visible.sort((a,b)=>profile.history[b.paper_id].localeCompare(profile.history[a.paper_id]));
  total.textContent=`${visible.length} matching · ${papers.filter(p=>p.catalog).length} catalog records · ${papers.filter(p=>p.analysed).length} blogs · ${profile.bookmarks.length} bookmarks`;
  grid.innerHTML=visible.slice(0,limit).map(p=>{
   const pid=p.paper_id,aid=pid.startsWith('arxiv:')?pid.slice(6):null;
   const progress=profile.progress[pid]??profile.progress[aliases.get(pid)]??0;
   return `<section data-paper="${esc(pid)}"><small>${esc(pid)}</small><h2>${esc(p.title||pid)}</h2>
   ${p.catalog?`<a href="/#/paper/${encodeURIComponent(pid)}">Open paper</a>`:aid?`<a href="https://arxiv.org/abs/${encodeURIComponent(aid)}" target="_blank" rel="noopener">Open on arXiv</a>`:''}
   ${p.analysed?` · <a href="/#/blog/${encodeURIComponent(pid)}">Read blog</a>`:''}
   ${aid && p.catalog?check('follow',pid,'Follow revisions',follows(pid)):''}
   ${check('pin',pid,'Bookmark',profile.bookmarks.includes(pid))}
   <label>Private note<textarea name="notes" maxlength="300">${esc(profile.notes?.[pid])}</textarea></label>
   <label>Collection<input name="collections" maxlength="80" value="${esc(profile.collections?.[pid])}"></label>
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
  const change=['notes','collections'].includes(el.name)?{[el.name]:{[pid]:el.value}}:el.name==='progress'?{progress:{[pid]:Number(el.value)/100}}:
   el.name==='pin'?{bookmarks:{[pid]:el.checked}}:{followed:{[pid]:el.checked}};
  if(change.followed && aliases.has(pid))change.followed[aliases.get(pid)]=false;
  try{await save(change)}finally{if(grid.isConnected)draw()}
 };
 refreshView=async()=>{
  const id=++serial;
  const [catalog,titles]=await Promise.all([api('/api/catalog'),api('bookmarks')]);
  if(id!==serial||!grid.isConnected||saving||grid.contains(document.activeElement))return;
  const next=JSON.stringify([catalog,titles,profile.bookmarks,profile.followed,profile.progress,profile.notes,profile.collections,profile.history]);
  if(next===signature)return;
  signature=next;
  const records=new Map(catalog.map(p=>[p.paper_id,{...p,catalog:true}]));
  for(const key of profile.bookmarks)if(!records.has(key))records.set(key,{paper_id:key,title:titles[key]||key});
  papers=[...records.values()];draw();
 };
 refreshView();
}
function generator(){
 panel.innerHTML=`<div id="modes"><button type="button" aria-pressed="true">From my library</button>
 <button type="button" aria-pressed="false">Detector study</button></div><div id="editor"></div>`;
 const editor=$('#editor'),buttons=[...$('#modes').children];
 function choose(i){
  buttons.forEach((btn,k)=>btn.setAttribute('aria-pressed',String(k===i)));
  editor.replaceChildren();
  if(i===0)libraryGenerator(editor);else detectorGenerator(editor);
 }
 buttons.forEach((btn,i)=>btn.onclick=()=>choose(i));
 choose(0);
}
function buildControls(form,specification,reader=false){
 const plan=form.querySelector('#plan');
 plan.insertAdjacentHTML('beforebegin','<button>Preview contents</button> <button type="button" id="build">Build draft</button>');
 const build=form.querySelector('#build');
 let version=0;
 form.oninput=()=>{version++;plan.textContent=''};
 async function run(submit){
  if(!form.reportValidity())return;
  const spec=specification();
  if(!spec.papers.length||!spec.formats.length){
   plan.textContent='Choose at least one paper and one output format.';return;
  }
  const id=++version;
  const path=(reader?'reader/':'')+(submit?'books':'plan');
  plan.textContent=submit?'Submitting draft…':'Checking available material…';
  build.disabled=true;
  try{
   const result=await api(path,spec);
   if(!form.isConnected)return;
   if(submit){openView(9,result.job);return}
   if(id!==version)return;
   plan.innerHTML='<h3>Chapter plan</h3><ol>'+result.map(ch=>{
    if(!reader)return '<li>'+esc(home.papers[ch]?.title||ch)+'</li>';
    const parts=[ch.abstract&&'Abstract',ch.notes&&ch.notes+' excerpts and notes',
      ch.figures&&ch.figures+' figures',ch.architecture&&ch.architecture+' architecture images'].filter(Boolean);
    if(spec.deep)parts.push(spec.policy==='LOCAL_ONLY'?'Local evidence at build time':'Gemini source check at build time');
    return '<li>'+esc(ch.title)+'<br><small>'+esc(parts.join(' · ')||'Citation only')+'</small></li>';
   }).join('')+'</ol>';
  }catch(err){plan.textContent=err.message}
  finally{build.disabled=false}
 }
 form.onsubmit=e=>{e.preventDefault();run(false)};
 build.onclick=()=>run(true);
}
async function libraryGenerator(editor){
 const fieldsList=Object.keys(home.fields);
 editor.innerHTML=`<form id="reader"><h2>Make a reading collection</h2>
 <p>Pick up to 50 papers across fields. Each paper becomes a chapter. Field and topic label the book. Search below to narrow the list.</p>
 <div class="grid"><div><label>Research field ${choice('field',[...fieldsList,'Custom field'],profile.interests[0])}</label>
 <input name="custom" hidden placeholder="Enter your field" maxlength="200" aria-label="Custom field"></div>
 <label>Topic or book title<input required maxlength="200" name="topic" value="${esc(profile.topics[0]||'My reading collection')}"></label></div>
 <h3>Choose papers</h3><input id="findpaper" type="search" placeholder="Search by title, author or paper ID" aria-label="Search library">
 ${choice('filter',['All papers','Analysed','Bookmarks','Following',...new Set(Object.values(profile.collections||{}).map(x=>'Collection · '+x))])} <small id="matches"></small>
 <div id="picker">Loading library…</div>
 <h3>Chapter order</h3><div id="chapters"></div>
 <h3>Include when available</h3><div class="grid">
 ${[['abstracts','Abstracts'],['analysis','Paper Blog excerpts and notes'],['figures','Scientific figures'],['architecture','Architecture images and notes']].map(([k,v])=>check(k,k,v,true)).join('')}</div>
 <h3>Reasoning policy</h3>${policies()}
 <p>Plan C uses saved material. Plan L analyses local evidence on this Mac. ${home.gemini?'Plan A sends public passages to Gemini and falls back to Plan L. Your field, topic and private notes stay local.':''} Preview makes no model calls.</p>
 <p>Preview shows saved material. Papers without usable evidence may remain citation only. For interactive Netron graphs, use Detector study.</p>
 <h3>Formats</h3>${['html','epub','pdf'].map(k=>check('formats',k,k.toUpperCase(),k==='html')).join('')}
 <div id="plan" role="status"></div></form>`;
 const form=$('#reader'),picker=$('#picker'),chapters=$('#chapters'),matches=$('#matches');
 const selected=new Map();
 form.elements.field.onchange=()=>{
  const custom=form.elements.custom;
  custom.hidden=form.elements.field.value!=='Custom field';
  custom.required=!custom.hidden;
  if(!custom.hidden)custom.focus();
 };
 buildControls(form,()=>{
  const f=new FormData(form);
  return {field:f.get('field')==='Custom field'?f.get('custom'):f.get('field'),topic:f.get('topic'),papers:[...selected.keys()],formats:f.getAll('formats'),
   policy:f.get('policy'),deep:f.get('policy')!=='EXTRACTIVE',abstracts:f.has('abstracts'),analysis:f.has('analysis'),figures:f.has('figures'),architecture:f.has('architecture')};
 },true);
 let papers=[];
 function show(){
  const query=form.elements.findpaper.value.toLowerCase().trim(),filter=form.elements.filter.value;
  const rows=papers.filter(p=>{
   if(filter.startsWith('Collection · ')&&filter!=='Collection · '+profile.collections[p.paper_id])return false;
   if(filter==='Analysed'&&!p.analysed)return false;
   if(filter==='Bookmarks'&&!profile.bookmarks.includes(p.paper_id))return false;
   if(filter==='Following'&&!profile.followed.includes(p.paper_id))return false;
   return [p.title,p.paper_id,...(p.authors||[])].join(' ').toLowerCase().includes(query);
  });
  matches.textContent=rows.length+' matches · '+selected.size+' selected';
  picker.innerHTML=rows.map(p=>check('paper',p.paper_id,(p.title||p.paper_id)+(p.analysed?' · Analysed':''),selected.has(p.paper_id))).join('')||'No matching papers';
 }
 function order(){
  const list=[...selected];
  chapters.innerHTML=list.map(([id,name],i)=>`<div><span>${i+1}. ${esc(name)}</span>
    <button type="button" data-index="${i}" data-move="-1" aria-label="Move up" ${i?'':'disabled'}>↑</button>
    <button type="button" data-index="${i}" data-move="1" aria-label="Move down" ${i+1<list.length?'':'disabled'}>↓</button>
    <button type="button" data-index="${i}" data-move="0">Remove</button></div>`).join('')||'Select papers above to arrange chapters.';
 }
 picker.onchange=e=>{
  const el=e.target;
  if(el.checked&&selected.size>=50){el.checked=false;form.querySelector('#plan').textContent='Choose up to 50 papers.';return}
  if(el.checked)selected.set(el.value,papers.find(p=>p.paper_id===el.value).title);
  else selected.delete(el.value);
  matches.textContent=picker.children.length+' matches · '+selected.size+' selected';order();
 };
 chapters.onclick=e=>{
  const btn=e.target.closest('button');if(!btn)return;
  const i=Number(btn.dataset.index),move=Number(btn.dataset.move),list=[...selected];
  const item=list.splice(i,1)[0];if(move)list.splice(i+move,0,item);
  selected.clear();list.forEach(([id,name])=>selected.set(id,name));
  form.oninput();order();show();
 };
 form.elements.findpaper.oninput=show;form.elements.filter.onchange=show;
 form.elements.findpaper.onkeydown=e=>{if(e.key==='Enter')e.preventDefault()};
 order();
 let serial=0,signature='';
 refreshView=async()=>{
  const id=++serial,rows=await api('/api/catalog');
  if(!form.isConnected||id!==serial)return;
  const next=JSON.stringify([rows,profile.bookmarks,profile.followed]);
  if(signature===next)return;
  signature=next;papers=rows;show();
 };
 await refreshView();
}
function detectorGenerator(editor){
 refreshView=null;
 const s=home.selection;
 editor.innerHTML=`<form><h2>Detector study edition</h2><p>Available evidence covers Computer Vision / Object detection. Choose From my library for other fields.</p>
 ${input('topic','Reading topic',s.topic)} Depth ${choice('depth',depth,profile.depth)} Coverage ${choice('coverage',['selected','foundations','extended'],s.coverage)}
 <div class="grid">${['papers','repositories'].map(key=>`<div><h3>${key}</h3>${Object.entries(home.papers).map(([m,p])=>check(key,m,p.title,true)).join('')}</div>`).join('')}</div>
 <h3>Include</h3>${['originals','diagrams','maths','code','netron','experiments'].map(k=>check(k,k,k,true)).join('')}
 <h3>Formats</h3>${['html','epub','pdf'].map(k=>check('formats',k,k,k!=='pdf')).join('')}
 Requested update interval ${choice('frequency',['manual','daily','weekly','monthly'])}
 <p>Draft only. To request updates from newly ingested papers, add the finished job ID under My Research Fields. Only public arXiv IDs are retrieved. Each update needs review.</p><div id="plan"></div></form>`;
 const form=editor.querySelector('form');
 buildControls(form,()=>{
  const f=new FormData(form),spec={...s};
  for(const k in s)if(f.has(k)||Array.isArray(s[k])||typeof s[k]==='boolean')spec[k]=Array.isArray(s[k])?f.getAll(k):typeof s[k]==='boolean'?f.has(k):f.get(k);
  return spec;
 });
}
async function assistant(){
 const current=generation;
 const [catalog,books]=await Promise.all([api('/api/catalog'),api('books')]);
 if(current!==generation)return;
 const targets=[['All indexed passages',{}],
  ...new Set(Object.values(profile.collections||{}))].map(x=>typeof x==='string'?['Collection · '+x,{collection:x}]:x);
 for(const j of books)if(j.result?.outputs?.html&&j.kind!=='living_patch')targets.push(['Book · '+(j.result.title||j.job),{book:j.result.job||j.job}]);
 for(const p of catalog)targets.push([p.title||p.paper_id,{paper:p.paper_id}]);
 panel.innerHTML=`<form><h2>Ask about your research</h2>
 <label>Source<select name="target">${targets.map(([title],i)=>`<option value="${i}">${esc(title)}</option>`).join('')}</select></label>
 <label>Question<input name="query" minlength="2" maxlength="600" required></label>
 <label><input type="checkbox" name="local"> Plan L · Interpret evidence on this Mac</label>
 <button>Find evidence</button><p>Plan C returns passages. Check the original source before citing.</p></form><div id="answers" aria-live="polite"></div>`;
 const form=panel.querySelector('form'),answers=$('#answers'),button=form.querySelector('button');
 let previous='';
 form.elements.target.onchange=()=>{previous='';answers.replaceChildren()};
 form.onsubmit=async e=>{
  e.preventDefault();
  const f=new FormData(form),query=f.get('query');
  button.disabled=form.elements.target.disabled=true;
  try{
   const r=await api('question',{...targets[Number(f.get('target'))][1],query,local:f.has('local'),previous});
   previous=(query+' '+(r.interpretation||'')).slice(0,1200);
   answers.insertAdjacentHTML('afterbegin',`<section><h3>${esc(query)}</h3><strong>${esc(r.plan)}</strong>
   <p>${esc(r.interpretation||r.reason||(!r.sources.length?'No supporting passages found.':''))}</p>
   <ol>${r.sources.map(s=>`<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a><p>${esc(s.passage)}</p></li>`).join('')}</ol></section>`);
  }finally{button.disabled=form.elements.target.disabled=false}
 };
}
async function researchExplorer(i){
 const current=generation;
 if(i===4){
  const {models}=await api('/arch/api/architectures');
  if(current!==generation)return;
  panel.innerHTML=models.map(m=>{
   const id=encodeURIComponent(m.id);
   return `<section><h2>${esc(m.label||m.id)}</h2><p>${esc(m.status)}</p>
   ${m.artifacts.length?`<a href="/arch/view/${id}" target="_blank" rel="noopener">Open Netron</a>`:''}
   <a href="/arch/api/architectures/${id}/ir" target="_blank" rel="noopener">Inspect architecture JSON</a></section>`;
  }).join('')||'No registered architectures.';
  return;
 }
 const {posts}=await api('/api/blog');
 if(current!==generation)return;
 panel.classList.add('grid');
 for(let k=0;k<(i===6?2:1);k++){
  const box=document.createElement('section');
  box.innerHTML=`<select aria-label="Paper ${k+1}">${posts.map((p,n)=>`<option value="${n}">${esc(p.title)}</option>`).join('')}</select><div></div>`;
  panel.append(box);
  const pick=box.querySelector('select'),out=box.querySelector('div');
  pick.value=String(Math.min(k,posts.length-1));
  pick.onchange=async()=>{
   const p=posts[pick.value];
   if(!p)return;
   out.textContent='Loading…';
   const a=await api('/api/artifacts/'+encodeURIComponent(p.artifact_id));
   if(p!==posts[pick.value])return;
   const figures=(a.content.blocks||[]).flatMap(b=>b.figures||[]).filter(f=>/^[a-f0-9]{64}$/.test(f.image));
   out.innerHTML=`<a href="/#/blog/${encodeURIComponent(p.paper_id)}">${esc(p.title)} · ${esc(p.revision)}</a>`+
    (figures.map(f=>`<figure><img width="100%" loading="lazy" src="/fig/${esc(f.image)}" alt="${esc(f.caption)}"><figcaption>${esc(f.caption)} ${esc(f.attribution)}</figcaption></figure>`).join('')||'<p>No shareable figures for this revision.</p>');
  };
  pick.onchange();
 }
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
  const label=j.kind==='deep_book'?'Deep analysis collection':j.kind==='library_book'?'Library collection':j.kind==='reference'?'Reference edition':j.kind==='living_patch'?
   'Chapter update · '+j.base+' · '+j.arxiv_id:'Study draft';
  const links=Object.entries(j.result?.outputs||{}).map(([k,v])=>{
   const file=v.file.split('/').map(encodeURIComponent).join('/');
   return `<a target="_blank" rel="noopener" href="/workspace/edition/${encodeURIComponent(j.result.job)}/${file}">${esc(k.toUpperCase())}</a>`;
  });
  section.innerHTML=`<small>${esc(label)} · ${esc(j.job)}</small>
   <h2>${esc(j.result?.title||j.topic||'Detector study edition')}</h2>
   <p><strong>${esc(j.state)}</strong> · ${esc(new Date(j.updated).toLocaleString())}</p>
   ${links.join(' · ')}`;
  if(j.kind==='deep_book'){
   const rows=j.result?.coverage||[];
   if(j.state==='RUNNING'&&j.progress)section.insertAdjacentHTML('beforeend',`<p>Analysing chapter ${esc(j.progress.chapter)} of ${esc(j.progress.total)}</p>`);
   if(rows.length){
    const count=rows.filter(r=>r.points).length;
    section.insertAdjacentHTML('beforeend',`<details><summary>Analysis coverage · ${count} of ${rows.length} chapters</summary>
     <ol>${rows.map(r=>`<li>${esc(r.title)}<br><small>${esc(r.status)} · ${esc(r.source)} · ${esc(r.points)} points</small></li>`).join('')}</ol></details>`);
   }
   if((home.gemini||j.policy==='LOCAL_ONLY')&&(j.state==='FAILED'||rows.some(r=>!r.points))){
    const retry=document.createElement('button');
    retry.textContent='Retry missing analysis';
    retry.onclick=()=>submit(retry,'reader/'+j.job+'/retry',{});
    section.append(retry);
   }
  }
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
 panel.classList.remove('grid');
 generation++;active=i;refreshView=null;dirty=false;
 document.querySelectorAll('nav button').forEach((b,k)=>b.classList.toggle('active',k===i));
 $('h1').textContent=fields[i];panel.innerHTML='';status.textContent='';
 if(i===0)preferences();else if(i===1)literature();else if(i===2)library();
 else if(i<7)researchExplorer(i);
 else if(i===7)generator();else if(i===8)assistant();else editions(selected);
 window.scrollTo(0,0);
}
async function sync(){
 if(!home||saving||document.hidden)return;
 const request=++generation;
 const next=await api('home');
 if(request!==generation||saving)return;
 if(next.user!==home.user||next.studio!==home.studio||next.gemini!==home.gemini){location.reload();return}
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
