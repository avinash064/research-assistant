// RIS Online: search-first workspace. All text from the API is escaped before insertion.
"use strict";
const view = document.getElementById("view");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Netron and exported graphs for every signed-in reader, on this Mac or another device: /arch (older blogs stored
// links into the engineers' Studio, which other readers cannot open). Only these two kinds of path are followed.
function archPath(p) {
  if (typeof p !== "string") return null;
  const view = p.match(/^\/studio\/#\/arch\/([\w.-]+)$/);
  if (view) return "/arch/view/" + view[1];
  const m = p.match(/^\/(?:studio|arch)\/(netron\/index\.html\?|models\/)(.*)$/);
  if (!m) return null;
  return "/arch/" + m[1] + m[2].replace(/%2Fstudio%2Fmodels%2F/g, "%2Farch%2Fmodels%2F");
}
const safeUrl = (u) => (/^https:\/\/[^\s"'<>]+$/.test(String(u || "")) ? u : null);

async function api(path, body, method = "POST") {
  const opt = body === undefined ? {} : { method, headers: { "Content-Type": "application/json", "X-RIS-Request": "1" }, body: JSON.stringify(body) };
  const r = await fetch(path, { credentials: "same-origin", ...opt });
  if (r.status === 401) { showLogin(); throw new Error("Please sign in"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || data.detail || `HTTP ${r.status}`);
  return data;
}

function showLogin(msg) {
  document.getElementById("who").textContent = "";
  document.getElementById("signout").hidden = true;
  document.getElementById("studio").hidden = true;
  view.innerHTML = `<div class="card" style="max-width:420px;margin:40px auto"><h2>Sign in</h2>
    ${msg ? `<p class="err">${esc(msg)}</p>` : ""}
    <form id="login"><p><input type="text" id="u" placeholder="User" autocomplete="username" required></p>
    <p><input type="password" id="p" placeholder="Password" autocomplete="current-password" required></p>
    <button type="submit">Sign in</button></form>
    <p class="muted">Access is per user. Being on the same network does not grant access.</p></div>`;
  document.getElementById("login").onsubmit = async (e) => {
    e.preventDefault();
    const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user: document.getElementById("u").value, password: document.getElementById("p").value }) });
    if (!r.ok) return showLogin("Invalid user or password.");
    const next = { workspace: "/workspace", studio: "/studio/" }[new URLSearchParams(location.search).get("next")];
    if (next) location.href = next + (next === "/studio/" && location.hash.startsWith("#/") ? location.hash : "");
    else route();
  };
}

// Analysis reads a paper's own source, which RIS fetches from arXiv only; other records cannot be analysed yet.
const analysable = (pid) => String(pid || "").startsWith("arxiv:");
const sourceLink = (pid) => {
  const [scheme, id] = String(pid || "").split(/:(.*)/s);
  return safeUrl(scheme === "doi" ? `https://doi.org/${id}` : scheme === "openalex" ? `https://openalex.org/${id}`
    : scheme === "arxiv" ? `https://arxiv.org/abs/${id}` : "");
};
const chipsFor = (k, isNew, pid) => [
  ...(k.available || []).map((a) => `<span class="chip ok">${esc({ "summary.quick": "Summary", "summary.extended": "Extended summary", blog: "Blog", representation: "Scientific representation" }[a] || a)} available</span>`),
  k.in_progress ? `<span class="chip run">Analysis in progress</span>` : "",
  !(k.available || []).length && !k.in_progress ? (pid && !analysable(pid)
    ? `<span class="chip" title="RIS analyses papers from their arXiv source">No arXiv source: cannot be analysed yet</span>`
    : `<span class="chip">Needs analysis</span>`) : "",
  isNew ? `<span class="chip new">New to shared memory</span>` : "",
].join("");

// Plan buttons for a paper in a list (All Papers, Search): start or reuse an analysis in place, then open the blog.
let account = null;
function planRow(pid) {
  if (!analysable(pid)) return "";
  const eng = (account?.roles || []).some(r=>["engineer","gemini"].includes(r));
  return `<div class="plans" data-pid="${esc(pid)}"><button class="ghost" data-run="c" title="Extractive, no model">Analyse · Plan C</button>
    <button class="ghost" data-run="l" title="Model running on this Mac; nothing is sent out">Plan L · local model</button>
    ${eng ? '<button class="ghost" data-run="a" title="Gemini, within the budget">Plan A · Gemini</button>' : ""}
    <span class="loc" data-st></span></div>`;
}
async function runFromList(btn) {
  const box = btn.closest("[data-pid]"), pid = box.dataset.pid, plan = btn.dataset.run;
  const st = box.querySelector("[data-st]"), buttons = [...box.querySelectorAll("button")];
  const open = () => { reader.pendingPlan = { c: "local", l: "local-llm", a: "gemini" }[plan]; location.hash = "#/blog/" + encodeURIComponent(pid); };
  buttons.forEach((b) => (b.disabled = true));
  st.textContent = plan === "l" ? "Starting the local model if needed… a first analysis takes a few minutes." : "Starting…";
  try {
    const r = await api(`/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}/analyze`, { kind: "blog.v3", plan });
    if (r.status === "ready" && r.fallback === "plan_l_unavailable") {
      st.innerHTML = `No local model could be started (none is downloaded, or it failed to load), so Plan C answered. Download or load one on the Models page.`;
      return;
    }
    if (r.status === "ready") return open();
    for (;;) {
      await new Promise((res) => setTimeout(res, 1500));
      if (!st.isConnected) return;
      const j = await api(`/api/jobs/${r.job_id}`);
      st.textContent = `${j.state.toLowerCase()} · ${(j.checkpoint || {}).stage || "queued"}`;
      if (j.state === "SUCCEEDED") { st.innerHTML = `Done · <a href="#/blog/${encodeURIComponent(pid)}">Read blog</a>`; return; }
      if (["FAILED", "CANCELLED", "DEADLINE_EXCEEDED"].includes(j.state)) { st.textContent = `Failed: ${j.error || j.state}`; return; }
    }
  } catch (err) { st.textContent = err.message; } finally { buttons.forEach((b) => (b.disabled = false)); }
}
view.addEventListener("click", (e) => { const b = e.target.closest("[data-run]"); if (b) runFromList(b); });

function showAccount(me) {
  account = me;
  document.getElementById("who").textContent = `${me.user} · ${me.analyses_today}/${me.daily_analyses} analyses today`;
  document.getElementById("signout").hidden = false;
  document.getElementById("studio").hidden = !(me.roles || []).includes("engineer");
  document.getElementById("limits").hidden = !(me.roles || []).includes("engineer");
  document.getElementById("models").hidden = !(me.roles || []).includes("engineer");
}

async function searchView() {
  showAccount(await api("/api/me"));
  view.innerHTML = `<div class="card"><form id="sf" class="searchrow">
      <input type="text" id="q" placeholder="Search any research topic, e.g. mixture of experts routing" required>
      <input type="date" id="from" title="Published from"><input type="text" id="author" placeholder="Author (optional)" style="width:170px">
      <button type="submit">Search</button></form>
      <p class="muted">Searches arXiv, OpenAlex, Semantic Scholar, Crossref and Hugging Face Papers. Results are never exhaustive.</p></div>
    <div id="out"></div>
    <div class="card"><h3>Ask shared memory</h3><form id="rf" class="searchrow"><input type="text" id="rq" placeholder="e.g. how are tokens routed to experts?" required><button class="ghost" type="submit">Retrieve</button></form><div id="rout"></div></div>`;
  document.getElementById("sf").onsubmit = async (e) => {
    e.preventDefault();
    const out = document.getElementById("out");
    out.innerHTML = `<div class="card muted">Searching…</div>`;
    try {
      const body = { query: document.getElementById("q").value };
      if (document.getElementById("from").value) body.date_from = document.getElementById("from").value;
      if (document.getElementById("author").value) body.author = document.getElementById("author").value;
      const r = await api("/api/search", body);
      out.innerHTML = `<div class="card"><div class="providers">${Object.entries(r.providers).map(([p, s]) => `<span>${esc(p)}: <b>${esc(s.status)}</b>${s.results !== undefined ? ` (${esc(s.results)})` : ""}</span>`).join("")}</div>
        <p class="muted">${esc(r.results)} works · ${esc(r.new_to_memory)} new to shared memory · ${esc(r.seconds)} s</p>
        ${r.hits.map((h) => `<div class="hit"><a class="title" href="#/paper/${encodeURIComponent(h.paper_id)}">${esc(h.title)}</a>
          <div class="muted">${esc(h.paper_id)} · ${esc(h.published)} · relevance ${esc(h.signals.relevance.score)} via ${esc(h.signals.relevance.providers.join(", "))}${h.signals.popularity.citations != null ? ` · ${esc(h.signals.popularity.citations)} citations` : ""}</div>
          <div class="chips">${chipsFor(h.knowledge, h.new_to_memory, h.paper_id)}</div>${planRow(h.paper_id)}</div>`).join("")}</div>`;
    } catch (err) { out.innerHTML = `<div class="card err">${esc(err.message)}</div>`; }
  };
  document.getElementById("rf").onsubmit = async (e) => {
    e.preventDefault();
    const box = document.getElementById("rout");
    box.innerHTML = `<p class="muted">Retrieving…</p>`;
    try {
      const r = await api(`/api/retrieve?q=${encodeURIComponent(document.getElementById("rq").value)}`);
      box.innerHTML = `${r.passages.map((p) => `<blockquote>${esc(p.passage)}<div class="loc">${esc(p.paper_title)} · ${esc(p.section)} · lexical #${esc(p.lexical_rank ?? "–")}, vector #${esc(p.vector_rank ?? "–")}</div></blockquote>`).join("") || `<p class="muted">No passages yet.</p>`}
        <p class="muted">${esc(r.note)}</p>`;
    } catch (err) { box.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
  };
}

function quotes(list) {
  return (list || []).map((q) => `<blockquote>${esc(q.text)}<div class="loc">${esc(q.section || "")} · ${esc(q.status)}</div></blockquote>`).join("");
}

function renderSummary(c) {
  const sec = (h, l) => `<h3>${h}</h3>${quotes(l) || `<p class="muted">Not stated in the paper text RIS read.</p>`}`;
  return `<div class="notice">${esc(c.notice)}</div>${sec("Research problem", c.research_problem)}${sec("Key idea", c.key_idea)}
    ${sec("Contributions", c.contributions)}${sec("Methodology", c.methodology)}${sec("Reported results", c.reported_results)}${sec("Limitations", c.limitations)}`;
}

function renderBlog(c) {
  return `<div class="notice">${esc(c.notice)}</div>` + c.blocks.map((b) => `<section><h3>${esc(b.heading)} <span class="kind">${esc(b.kind.replace("_", " "))}</span></h3>
    ${b.note ? `<p class="muted">${esc(b.note)}</p>` : ""}${quotes(b.quotes)}
    ${(b.equations || []).map((e) => `<pre>${esc(e.latex)}</pre>`).join("")}
    ${(b.figures || []).map((f) => `<figure>${f.image ? `<img src="/fig/${esc(f.image)}" alt="Figure ${esc(f.number)}">` : ""}
      <figcaption><b>Authors' caption${f.number ? ` · Figure ${esc(f.number)}` : ""}:</b> ${esc(f.caption)}${f.attribution ? `<br>${esc(f.attribution)}` : ""}</figcaption></figure>`).join("")}
    ${(b.links || []).map((l) => safeUrl(l.url) ? `<p><a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label || l.url)}</a></p>` : "").join("")}
    ${(b.papers || []).map((p) => `<p><a href="#/paper/${encodeURIComponent(p.paper_id)}">${esc(p.title)}</a> <span class="muted">similarity ${esc(p.similarity)}</span></p>`).join("")}
  </section>`).join("");
}

async function analyze(pid, kind) {
  const status = document.getElementById("status");
  const r = await api(`/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}/analyze`, { kind });
  if (r.status === "ready") return showArtifact(r.artifact_id, "Served from shared memory: no new generation.");
  status.textContent = `Analysis job ${r.job_id}: ${r.status}`;
  const poll = async () => {
    const j = await api(`/api/jobs/${r.job_id}`);
    if (!status.isConnected) return;
    status.textContent = `Job ${j.job_id}: ${j.state.toLowerCase()} · stage ${(j.checkpoint || {}).stage || "queued"} · ${j.requesters} requester(s)`;
    if (j.state === "SUCCEEDED") { const again = await api(`/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}/analyze`, { kind }); return showArtifact(again.artifact_id, "Generated just now and stored in shared memory."); }
    if (j.state === "FAILED") { status.innerHTML = `<span class="err">Failed: ${esc(j.error)}</span>`; return; }
    setTimeout(poll, 1500);
  };
  setTimeout(poll, 1500);
}

async function showArtifact(id, note) {
  const a = await api(`/api/artifacts/${id}`);
  document.getElementById("status").textContent = `${note} Tokens: ${a.generation.input_tokens ?? 0} in / ${a.generation.output_tokens ?? 0} out.`;
  document.getElementById("art").innerHTML = `<div class="card">${a.kind === "blog" ? renderBlog(a.content) : renderSummary(a.content)}</div>`;
}

// ------------------------------------------------------------------ unified paper reader (PB12)
// Cached artifacts open at once. Author quotations, RIS explanations (Plan A) and sections without evidence look
// different on purpose. Equations are pandoc's MathML from the server, rebuilt here through an allowlist of MathML
// elements and attributes, so nothing else from a paper can reach the page.
const MATHML = new Set(["math", "mrow", "mi", "mn", "mo", "ms", "mtext", "mspace", "msub", "msup", "msubsup", "mfrac",
  "msqrt", "mroot", "mover", "munder", "munderover", "mtable", "mtr", "mtd", "mstyle", "mpadded", "mphantom",
  "menclose", "semantics", "annotation", "mfenced", "mlabeledtr"]);
const MATHML_ATTR = new Set(["display", "mathvariant", "stretchy", "fence", "separator", "form", "lspace", "rspace",
  "accent", "accentunder", "movablelimits", "largeop", "symmetric", "columnalign", "rowspacing", "columnspacing",
  "displaystyle", "scriptlevel", "width", "height", "depth", "linethickness", "encoding", "notation", "open", "close",
  "minsize", "maxsize"]);
function safeMath(src) {
  if (!src) return null;
  const doc = new DOMParser().parseFromString(src, "application/xml");
  if (doc.getElementsByTagName("parsererror").length) return null;
  const build = (n) => {
    if (!MATHML.has(n.localName)) return null;
    const el = document.createElementNS("http://www.w3.org/1998/Math/MathML", n.localName);
    for (const a of n.attributes) if (MATHML_ATTR.has(a.localName)) el.setAttribute(a.localName, a.value);
    for (const c of n.childNodes) {
      if (c.nodeType === 3) el.appendChild(document.createTextNode(c.nodeValue));
      else if (c.nodeType === 1) { const k = build(c); if (k) el.appendChild(k); }
    }
    return el;
  };
  return build(doc.documentElement);
}

const READER_TABS = [
  ["s1", "Quick Summary"], ["s2", "Technical Summary"], ["s3", "Research Summary"], ["blog", "Full Technical Blog"],
  ["paper", "Original Paper"], ["math", "Mathematics"], ["figures", "Scientific Figures"],
  ["arch", "Architecture and Netron"], ["code", "Implementation"], ["results", "Experimental Results"],
  ["related", "Related Research"], ["versions", "Version History"]];
const TAB_BLOCKS = { math: ["math", "math_steps"], figures: ["arch_figures", "figure_reading"],
  arch: ["reconstructed", "dimensions", "netron"], code: ["code", "training"], results: ["results", "ablations"],
  related: ["related", "directions", "references"] };
const reader = { pid: null, paper: null, me: null, cache: {}, plan: null };  // plan: provider chosen with the plan buttons
const PLANS = [  // [provider, button label when it exists, button label to start it, plan code]
  ["local", "Plan C · no model", "Analyse (Plan C)", "c"],
  ["local-llm", "Plan L · local model", "Local model analysis (Plan L)", "l"],
  ["gemini", "Plan A · Gemini", "Deeper analysis (Plan A)", "a"],
];

async function artifact(id) {
  if (!reader.cache[id]) reader.cache[id] = await api(`/api/artifacts/${id}`);
  return reader.cache[id];
}

function chosen(kind) {  // the newest revision's artifact of the chosen plan; by default a model's over Plan C
  let arts = (reader.paper.artifacts || []).filter((a) => a.kind === kind);
  if (reader.plan && arts.some((a) => a.provider === reader.plan)) arts = arts.filter((a) => a.provider === reader.plan);
  const rev = (a) => parseInt(String(a.revision || "v0").slice(1), 10) || 0;
  const model = (a) => (a.provider === "gemini" || a.provider === "local-llm" ? 1 : 0);  // a model's explanation first
  arts.sort((x, y) => rev(y) - rev(x) || model(y) - model(x) || y.created_utc.localeCompare(x.created_utc));
  return arts[0] || null;
}

function renderBlocks(blocks, eqSlots) {
  return blocks.map((b) => {
    const head = `<h3>${b.n ? esc(b.n) + ". " : ""}${esc(b.heading)}${b.revision_change ? ` <span class="kind">${esc(b.revision_change)}</span>` : ""}</h3>`;
    if (b.status !== "available" && !(b.ris || []).length) return `${head}<p class="na">${esc(b.status === "needs_plan_a" ? "Needs Plan A: " : "Not applicable: ")}${esc(b.reason)}</p>`;
    const parts = [];
    for (const r of b.ris || []) parts.push(`<div class="ris"><span class="kind">RIS explanation · ${esc(r.generator)}</span><p>${esc(r.text)}</p>${r.rationale ? `<p class="loc">Rationale: ${esc(r.rationale)}</p>` : ""}<div class="loc">from sections ${esc((r.sources || []).join(", ") || "–")}${(r.numbers_unsupported || []).length ? ` · removed unsupported numbers: ${esc(r.numbers_unsupported.join(", "))}` : ""}</div></div>`);
    for (const q of b.author || []) parts.push(`<blockquote>${esc(q.text)}<div class="loc">${esc(q.section || "")}</div></blockquote>`);
    for (const e of b.equations || []) {
      eqSlots.push(e.mathml);
      parts.push(`<div class="eq" data-eq="${eqSlots.length - 1}"><code>${esc(e.display_latex)}</code></div>` +
        (e.variables || []).map((v) => `<div class="loc"><code>${esc(v.symbol)}</code>: ${esc(v.meaning)} (author)</div>`).join("") +
        ((e.dimensions || []).length ? `<div class="loc">Shapes stated by the authors: ${e.dimensions.map((d) => `<code>${esc(d.symbol)}</code> ∈ ℝ^${esc(d.shape)}`).join(", ")}</div>` : "") +
        ((e.dimension_check || {}).status === "consistent" || (e.dimension_check || {}).status === "inconsistent" ? `<div class="loc">Dimension check: ${esc(e.dimension_check.status)} (${esc(e.dimension_check.products_checked)} adjacent products)</div>` : ""));
    }
    for (const f of b.figures || []) parts.push(`<figure>${f.image || f.local_image ? `<img src="/fig/${esc(f.image || f.local_image)}" alt="${esc(f.caption)}">` : ""}${!f.image && f.local_image ? `<div class="loc">Shown for reading on this Mac only (license)</div>` : ""}<figcaption>${esc(f.caption)} ${f.attribution ? `<span class="loc">${esc(f.attribution)}</span>` : ""}${f.page_url && safeUrl(f.page_url) ? ` <a href="${esc(f.page_url)}" target="_blank" rel="noopener noreferrer">page</a>` : ""}</figcaption>${(f.mentions || []).map((m) => `<blockquote>${esc(m)}</blockquote>`).join("")}</figure>`);
    if ((b.observations || []).length) parts.push(`<table class="obs"><tr><th>Model or variant</th><th>Column</th><th>Value</th><th>Dataset</th><th>Table</th></tr>${b.observations.map((o) => `<tr><td>${esc(o.model_variant)}</td><td>${esc(o.column)}</td><td>${esc(o.value)}</td><td>${esc(o.dataset || "not stated")}</td><td>${esc(o.table)}</td></tr>`).join("")}</table><p class="loc">Author-reported values as printed; conditions are the table captions.</p>`);
    for (const p of b.papers || []) parts.push(`<div><a href="#/paper/${encodeURIComponent(p.paper_id)}">${esc(p.title)}</a> <span class="loc">${esc(p.paper_id)}</span></div>`);
    const shown = new Set();
    for (const l of b.links || []) {
      const arch = archPath(l.path || l.studio_path);
      if (arch && shown.has(arch)) continue;  // older blogs list one Studio link per exported file: one graph here
      if (arch) shown.add(arch);
      const label = arch && arch.startsWith("/arch/view/") ? "Exported ONNX graph in Netron" : String(l.label).replace(" (Studio)", "");
      if (arch) parts.push(`<div><a href="${esc(arch)}" target="_blank" rel="noopener">${esc(label)}</a></div>`);
      else if (safeUrl(l.url)) parts.push(`<div><a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label)}</a></div>`);
    }
    for (const [k, v] of Object.entries(b.facts || {})) parts.push(`<div class="loc">${esc(k)}: ${esc(v)}</div>`);
    if (b.note) parts.push(`<p class="loc">${esc(b.note)}</p>`);
    return head + parts.join("");
  }).join("");
}

function mountMath(el, eqSlots) {
  el.querySelectorAll("[data-eq]").forEach((d) => {
    const m = safeMath(eqSlots[+d.dataset.eq]);
    if (m) { d.textContent = ""; d.appendChild(m); }
  });
}

async function readerTab(tab) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  const box = document.getElementById("tab");
  const p = reader.paper;
  if (tab === "paper") {
    const source = p.paper_id.startsWith("doi:") ? "https://doi.org/" + p.paper_id.slice(4)
      : p.paper_id.startsWith("openalex:") ? "https://openalex.org/" + p.paper_id.slice(9) : null;
    const id = p.paper_id.startsWith("arxiv:") ? p.paper_id.slice(6) : null;
    box.innerHTML = `<p>${esc(p.abstract || "No abstract stored.")}</p>${id ? `<p><a href="https://arxiv.org/abs/${esc(id)}" target="_blank" rel="noopener noreferrer">arXiv page</a> · <a href="https://arxiv.org/pdf/${esc(id)}" target="_blank" rel="noopener noreferrer">PDF</a></p>` : ""}`;
    if (source) box.insertAdjacentHTML("beforeend", `<a href="${esc(source)}" target="_blank" rel="noopener">Open publication</a>`);
    return;
  }
  if (tab === "versions") {
    const rows = (p.artifacts || []).filter((a) => /^(summary\.s[123]|blog\.v3|blog|summary\.(quick|extended)|representation)$/.test(a.kind));
    box.innerHTML = `<table class="obs"><tr><th>Artifact</th><th>Revision</th><th>Mode</th><th>Pipeline</th><th>Created</th><th></th></tr>${rows.map((a) => `<tr><td>${esc(a.kind)}</td><td>${esc(a.revision)}</td><td>${esc(a.provider === "gemini" ? "Plan A · " + a.model : a.provider === "local-llm" ? "Plan L · " + a.model : "Plan C")}</td><td class="loc">${esc(a.pipeline)}</td><td class="loc">${esc(String(a.created_utc).slice(0, 19))}</td><td><button class="ghost" data-open="${esc(a.artifact_id)}">Open</button></td></tr>`).join("")}</table><p class="loc">Every version stays stored. A new revision regenerates only the blocks whose source sections changed.</p><div id="vbody"></div>`;
    box.querySelectorAll("[data-open]").forEach((b) => (b.onclick = async () => {
      const a = await artifact(b.dataset.open), slots = [];
      const v = document.getElementById("vbody");
      v.innerHTML = `<h3>${esc(a.kind)} · ${esc(a.content.revision || "")}</h3>` + (a.kind === "blog" ? renderBlog(a.content) : a.content.blocks ? renderBlocks(a.content.blocks, slots) : `<pre>${esc(JSON.stringify(a.content, null, 1).slice(0, 4000))}</pre>`);
      mountMath(v, slots);
    }));
    return;
  }
  const kind = { s1: "summary.s1", s2: "summary.s2", s3: "summary.s3" }[tab] || "blog.v3";
  const meta = chosen(kind);
  if (!meta && tab === "blog" && chosen("blog")) {
    const old = await artifact(chosen("blog").artifact_id);
    box.innerHTML = "<h3>Technical blog · V2</h3>" + renderBlog(old.content);
    return;
  }
  if (!meta) { box.innerHTML = `<p class="na">Not analysed yet. Use “Analyse” above; existing results are reused.</p>`; return; }
  const a = await artifact(meta.artifact_id);
  let blocks = a.content.blocks || [];
  if (TAB_BLOCKS[tab]) blocks = blocks.filter((b) => TAB_BLOCKS[tab].includes(b.id));
  const original = ["blog", "figures"].includes(tab) && p.original?.count ? p.original : null;
  if (original && original.revision === meta.revision) {
    // Keep V3 text and mentions. Show each original image once with its verified printed caption.
    const images = new Set(original.figures.map(f => f.image));
    blocks = blocks.map(b => b.figures ? {...b, figures: b.figures.map(f =>
      images.has(f.image) ? {...f, image: null} : images.has(f.local_image) ? {...f, local_image: null} : f)} : b);
  }
  const slots = [];
  const hist = a.content.history || {};
  const split = original ? blocks.findIndex(b => b.id === "arch_figures") : -1;
  const content = split < 0 ? renderBlocks(blocks, slots) + (original ? originalGallery(original) : "")
    : renderBlocks(blocks.slice(0, split), slots) + originalGallery(original) + renderBlocks(blocks.slice(split), slots);
  box.innerHTML = `<p class="notice">${esc(a.content.notice)}</p>` +
    (tab === "blog" && hist.previous ? `<p class="loc">Revision ${esc(a.content.revision)} after ${esc(hist.previous_revision)}: ${esc((hist.unchanged_blocks || []).length)} sections unchanged, ${esc((hist.regenerated_blocks || []).length)} regenerated${hist.review_required ? " · editorial review required" : ""}.</p>` : "") +
    ((a.content.flags || []).includes("withdrawn") ? `<p class="err">The authors marked this paper as withdrawn.</p>` : "") +
    (a.content.flags || []).filter((f) => f.startsWith("analysed ")).map((f) => `<p class="muted">${esc(f[0].toUpperCase() + f.slice(1))}.</p>`).join("") +
    content;
  mountMath(box, slots);
}

async function catalogView() {
  const [me, papers] = await Promise.all([api("/api/me"), api("/api/catalog")]);
  if (location.hash !== "#/catalog") return;
  showAccount(me);
  view.innerHTML = `<section class="card"><h1>All Papers</h1>
    <p class="muted">${papers.length} saved records · ${papers.filter(p => p.analysed).length} with technical blogs</p>
    <div class="searchrow"><input id="catalog-query" type="text" aria-label="Filter saved papers" placeholder="Search by title, author or identifier">
    <select id="catalog-type" aria-label="Filter papers"><option value="">All records</option><option value="blog">With blog</option>
    <option value="paper">Without blog</option></select></div></section>
    <section class="card" id="catalog-results"></section>`;
  const q = view.querySelector("#catalog-query"), type = view.querySelector("#catalog-type");
  function draw() {
    const term = q.value.trim().toLowerCase();
    const results = papers.filter(p => (!type.value || (p.analysed ? "blog" : "paper") === type.value) &&
      [p.title, p.paper_id, ...p.authors].join(" ").toLowerCase().includes(term));
    view.querySelector("#catalog-results").innerHTML = results.map(p => `<article class="hit">
      <a class="title" href="#/paper/${encodeURIComponent(p.paper_id)}">${esc(p.title || p.paper_id)}</a>
      ${p.analysed ? `<a class="chip ok" href="#/blog/${encodeURIComponent(p.paper_id)}">Read blog</a>` : ""}
      <div class="muted">${esc([p.published, p.paper_id, ...p.authors.slice(0,3)].filter(Boolean).join(" · "))}</div>
      ${analysable(p.paper_id) ? planRow(p.paper_id) : `<span class="chip" title="RIS analyses papers from their arXiv source">No arXiv source: cannot be analysed yet</span>`}
    </article>`).join("") || "No matching papers.";
  }
  q.oninput = type.onchange = draw;
  draw();
}

async function libraryView() {
  const [me, data] = await Promise.all([api("/api/me"), api("/api/blog")]);
  if (location.hash !== "#/blog") return;
  showAccount(me);
  view.innerHTML = `<section class="card"><h1>Paper Blog</h1>
    <p class="muted">New analyses appear here automatically. Open a paper for the full blog and earlier versions.</p>
    <div class="searchrow"><input id="filter" type="text" aria-label="Filter posts" placeholder="Filter by title or paper ID">
    <select id="edition" aria-label="Edition"><option value="">All editions</option><option value="blog.v3">V3</option>
    <option value="blog">V2</option></select></div></section>
    <p id="count" aria-live="polite" class="muted"></p><div class="posts"></div>`;
  const filter = view.querySelector("#filter"), edition = view.querySelector("#edition");
  let posts = data.posts, retrying = false;
  function draw() {
    const visible = posts.filter(p => (!edition.value || edition.value === p.kind) &&
      (p.title + " " + p.paper_id).toLowerCase().includes(filter.value.trim().toLowerCase()));
    view.querySelector("#count").textContent = `${visible.length} of ${posts.length} papers · newest analyses first`;
    view.querySelector(".posts").innerHTML = visible.map(p => `
      <a class="card post" href="#/blog/${encodeURIComponent(p.paper_id)}">
        ${p.original?.cover ? `<img src="/studio/fig/${esc(p.original.cover)}" alt="">` : ""}
        <span><span class="chip ${p.kind === "blog.v3" ? "ok" : ""}">${p.kind === "blog.v3" ? "V3" : "V2"}</span>
          ${p.original ? `<span class="chip">${p.original.count} original figures</span>` : ""}
          <strong>${esc(p.title)}</strong>
          <span class="muted">${esc(p.paper_id)} · ${esc(p.revision)} · ${esc(p.created_utc.slice(0, 10))}</span></span>
      </a>`).join("") || '<p>No matching posts. <a href="#/search">Search for a paper</a></p>';
  }
  filter.oninput = edition.onchange = draw;
  draw();
  async function refresh() {
    if (!filter.isConnected) return;
    if (!document.hidden) {
      try {
        const next = await api("/api/blog");
        if (!filter.isConnected) return;
        if (retrying || JSON.stringify(next.posts) !== JSON.stringify(posts)) { posts = next.posts; retrying = false; draw(); }
      } catch (err) {
        retrying = true;
        if (filter.isConnected) view.querySelector("#count").textContent = "Refresh failed. Retrying shortly.";
      }
    }
    setTimeout(refresh, 15000);
  }
  setTimeout(refresh, 15000);
}

function originalGallery(o) {
  return `<section class="originals"><h2>Original figures · ${esc(o.revision)}</h2>
    <p class="loc">For local study. Captions and images come from the authors’ paper.
    <a href="/studio/#/original/${esc(o.aid)}">Read the original illustrated explainer</a></p>
    ${o.figures.map(f => `<figure><a href="/studio/fig/${esc(f.image)}">
      <img src="/studio/fig/${esc(f.image)}" alt="Figure ${esc(f.printed_number)}"></a>
      <figcaption>${esc(f.caption)}<br><span class="loc">${esc(f.attribution)}</span>
      <a href="https://arxiv.org/pdf/${esc(o.aid)}${esc(o.revision)}#page=${esc(f.page)}">Page ${esc(f.page)}</a></figcaption></figure>`).join("")}</section>`;
}

async function paperView(pid, full = false) {
  const opened=reader.pid!==pid;
  if (opened) reader.plan = reader.pendingPlan || null;
  reader.pendingPlan = null;
  reader.pid = pid; reader.cache = {};
  const path = `/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}`;
  [reader.paper, reader.me] = await Promise.all([api(path), api("/api/me")]);
  if(opened)api("/api/workspace/preferences",{history:{[pid]:new Date().toISOString()}},"PATCH").catch(()=>{});
  showAccount(reader.me);
  const p = reader.paper;
  const blog = chosen("blog.v3");
  const supported = pid.startsWith("arxiv:");
  const engineer = (reader.me.roles || []).includes("engineer");
  const has = (prov) => (p.artifacts || []).some((a) => a.kind === "blog.v3" && a.provider === prov);
  const planButtons = !supported ? "" : PLANS.map(([prov, shown, start, code]) => {
    if (has(prov)) return `<button class="${blog && blog.provider === prov ? "" : "ghost"}" data-show="${prov}" title="Show this analysis">${esc(shown)}</button> `;
    if (code === "a" && !engineer && !reader.me.roles.includes("gemini")) return "";
    return `<button class="ghost" data-plan="${code}" title="${code === "l" ? "Written by a model running on this Mac; nothing is sent out" : code === "a" ? "Uses Gemini within the budget" : "Extractive, no model"}">${esc(start)}</button> `;
  }).join("");
  let cov = "";
  if (blog) {
    const a = await artifact(blog.artifact_id);
    const c = a.content.coverage || {};
    cov = `<span class="chip ok">${esc(c.available)} of 19 sections with evidence</span><span class="chip">${esc(c.needs_plan_a)} need Plan A</span><span class="chip">${esc(c.not_applicable)} not applicable</span><span class="chip">${esc(blog.provider === "gemini" ? "Plan A · " + blog.model : blog.provider === "local-llm" ? "Plan L · local " + blog.model : "Plan C · no model")}</span><span class="chip">revision ${esc(blog.revision)}</span><span class="chip">${esc(a.content.license || "")}</span>`;
  }
  view.innerHTML = `<div class="card"><a href="#/search">← Search</a> · <a href="#/blog">Paper Blog</a><h2>${esc(p.title)}</h2>
    <div class="muted">${esc((p.authors || []).slice(0, 6).join(", "))} · ${esc(p.published)} · ${esc(p.paper_id)}</div>
    <div class="chips">${chipsFor(p.knowledge, false, pid)}${cov}</div>
    <p class="loc">Verification: author quotations are located in the paper and not independently verified; RIS explanations had their numbers checked against the sections they used, not their reasoning.</p>
    <p>${planButtons}${supported ? '<button class="ghost" id="follow">Follow for new revisions</button>' : ''}</p>
    ${supported ? "" : `<p class="muted">No analysis buttons here: RIS analyses a paper from its arXiv source, and this record (${esc(pid.split(":")[0].toUpperCase())}) has no arXiv version, so it cannot be analysed yet.${sourceLink(pid) ? ` <a href="${esc(sourceLink(pid))}" target="_blank" rel="noopener noreferrer">Open the paper</a>` : ""}</p>`}
    <div id="status" class="muted"></div></div>
    <div class="card"><div class="tabs">${READER_TABS.map(([k, l]) => `<button class="ghost" data-tab="${k}">${esc(l)}</button>`).join("")}</div><div id="tab"></div></div>`;
  view.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => readerTab(b.dataset.tab)));
  view.querySelectorAll("[data-plan]").forEach((b) => (b.onclick = () => analyzeV3(pid, b.dataset.plan)));
  view.querySelectorAll("[data-show]").forEach((b) => (b.onclick = () => {
    reader.plan = b.dataset.show;
    paperView(pid, location.hash.startsWith("#/blog/"));
  }));
  if (supported) followButton(pid);
  await readerTab(full ? "blog" : blog ? "s1" : "paper");
}

async function followButton(pid) {  // PB13: followed papers are checked for new arXiv revisions
  const btn = document.getElementById("follow");
  const home = await api("/api/workspace/home");
  const alias = Object.keys(home.papers).find(k => "arxiv:" + home.papers[k].id === pid);
  let following;
  function label(profile) {
    following = profile.followed.includes(pid) || profile.followed.includes(alias);
    btn.textContent = following ? "Following: new revisions are analysed" : "Follow for new revisions";
  }
  label(home.profile);
  btn.onclick = async () => {
    const followed = {[pid]: !following};
    if (alias) followed[alias] = false;
    btn.disabled = true;
    try {
      label(await api("/api/workspace/preferences", {followed}, "PATCH"));
    } catch (err) {
      if (btn.isConnected) document.getElementById("status").textContent = err.message;
    } finally { btn.disabled = false; }
  };
  async function refresh() {
    if (!btn.isConnected) return;
    if (!document.hidden && !btn.disabled) {
      const next = await api("/api/workspace/home");
      if (!btn.disabled) label(next.profile);
    }
    setTimeout(refresh, 15000);
  }
  setTimeout(refresh, 15000);
}

async function analyzeV3(pid, plan) {
  const status = document.getElementById("status");
  reader.plan = { c: "local", l: "local-llm", a: "gemini" }[plan];  // show this plan's result when it is ready
  const path = `/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}/analyze`;
  if (plan === "l") status.textContent = "Starting the local model if needed… a first analysis takes a few minutes.";
  const r = await api(path, { kind: "blog.v3", plan });
  if (!status.isConnected) return;
  if (r.fallback === "plan_l_unavailable") reader.plan="local";
  if (r.status === "ready" && r.fallback === "plan_l_unavailable") {  // Plan C answered: say so instead of passing it off as Plan L
    status.innerHTML = `<span class="err">No local model could be started (none is downloaded, or it failed to load), so this is the Plan C analysis. An engineer can download or load one on the Models page.</span>`;
    return;
  }
  if (r.status === "ready") return paperView(pid, location.hash.startsWith("#/blog/"));
  const poll = async () => {
    const j = await api(`/api/jobs/${r.job_id}`);
    if (!status.isConnected) return;
    status.textContent = `Job ${j.job_id}: ${j.state.toLowerCase()} · stage ${(j.checkpoint || {}).stage || "queued"} · ${j.requesters} requester(s)`;
    if (j.state === "SUCCEEDED") {
      const fallback=j.result?.plan_a?.fallback;
      if(fallback)reader.plan=fallback==="extractive"?"local":"local-llm";
      return paperView(pid, location.hash.startsWith("#/blog/"));
    }
    if (j.state === "FAILED") { status.innerHTML = `<span class="err">Failed: ${esc(j.error)}</span>`; return; }
    setTimeout(poll, 1500);
  };
  setTimeout(poll, 1000);
}

async function limitsView() {  // engineers on this machine: each account's daily analysis limit
  showAccount(await api("/api/me"));
  const d = await api("/api/admin/limits");
  view.innerHTML = `<div class="card"><h2>Daily analysis limits</h2>
    <p class="muted">New analyses each account may start per UTC day. Reading cached results never counts. Leave a field empty for the default (${esc(d.default)}); 0 allows cached results only.</p>
    <table class="obs"><tr><th>Account</th><th>Used today</th><th>Limit</th><th></th></tr>${d.users.map((u) => `<tr>
      <td>${esc(u.user)}${u.name && u.name !== u.user ? ` <span class="muted">${esc(u.name)}</span>` : ""}${u.disabled ? ' <span class="chip">disabled</span>' : ""}</td>
      <td>${esc(u.used_today)}</td>
      <td><input type="number" min="0" max="${esc(d.max)}" step="1" style="width:90px" data-u="${esc(u.user)}" value="${u.limit === null ? "" : esc(u.limit)}" placeholder="${esc(d.default)}"></td>
      <td><button class="ghost" data-save="${esc(u.user)}">Save</button> <span class="loc" data-msg="${esc(u.user)}"></span></td></tr>`).join("")}</table></div>`;
  view.querySelectorAll("[data-save]").forEach((b) => (b.onclick = async () => {
    const who = b.dataset.save;
    const input = [...view.querySelectorAll("[data-u]")].find((i) => i.dataset.u === who);
    const msg = [...view.querySelectorAll("[data-msg]")].find((m) => m.dataset.msg === who);
    const raw = input.value.trim();
    try {
      const r = await api(`/api/admin/limits/${encodeURIComponent(who)}`, { limit: raw === "" ? null : Number(raw) }, "PUT");
      msg.textContent = `saved: ${r.limit} a day`;
      showAccount(await api("/api/me"));
    } catch (err) { msg.textContent = err.message; }
  }));
}

const gb = (b) => `${(b / 1e9).toFixed(1)} GB`;

async function modelsView() {  // engineers on this Mac: local models; a model not on this Mac is downloaded only after asking
  showAccount(await api("/api/me"));
  const d = await api("/api/admin/models");
  const busy = ["downloading", "loading"].includes(d.task.state);
  const prog = Object.values(d.downloads).find((x) => x.status === "downloading");
  const status = d.task.state ? `<p class="${d.task.state === "failed" ? "err" : "muted"}">${esc(d.task.key)} ${esc(d.task.variant || "")}: ${esc(d.task.state)}${prog ? ` · ${gb(prog.done_bytes)} of ${gb(prog.total_bytes)}` : ""}${d.task.error ? ` · ${esc(d.task.error)}` : ""}</p>` : "";
  view.innerHTML = `<div class="card"><h2>Local models</h2>
    <p class="muted">This Mac: ${esc(Math.round(d.machine.memory_bytes / 2 ** 30))} GB memory, ${gb(d.machine.disk_free_bytes)} free disk. One model runs at a time, on this Mac only. ${d.running ? `Running: <b>${esc(d.running.model_key)}</b> ${esc(d.running.variant || "")} (${esc(d.running.quantization || "")}) <button class="ghost" id="mstop">Stop</button>` : "No model is running."}</p>${status}</div>
    <div id="ask"></div>
    ${d.models.map((m) => {
      const inst = m.variants.filter((v) => v.installed);
      const pick = inst[0] || [...m.variants].reverse().find((v) => v.suggested && v.fit.ok) || m.variants.find((v) => v.fit.ok) || m.variants[0];
      return `<div class="card"><h3>${esc(m.name)} <span class="kind">${esc(m.runtime)}</span></h3>
        <p class="muted">${esc(m.about)} · <span class="loc">${esc(m.repo)}</span> · license ${esc(m.license || "unknown")}</p>
        <p>${inst.length ? `<span class="chip ok">On this Mac: ${inst.map((v) => esc(v.id)).join(", ")}</span>` : `<span class="chip">Not downloaded</span>`}
        <select data-var="${esc(m.key)}">${m.variants.map((v) => `<option value="${esc(v.id)}" ${v.id === pick.id ? "selected" : ""}>${esc(v.id)} · ${esc(v.kind === "full" ? "full precision" : "quantized")} · ${gb(v.bytes)}${v.installed ? " · on this Mac" : v.fit.ok ? "" : " · does not fit"}</option>`).join("")}</select>
        <button data-load="${esc(m.key)}" ${busy ? "disabled" : ""}>Load</button></p></div>`;
    }).join("")}`;
  const ask = document.getElementById("ask");
  document.getElementById("mstop")?.addEventListener("click", async () => { await api("/api/admin/models/stop", {}); modelsView(); });
  view.querySelectorAll("[data-load]").forEach((b) => (b.onclick = async () => {
    const key = b.dataset.load;
    const variant = [...view.querySelectorAll("[data-var]")].find((x) => x.dataset.var === key).value;
    const r = await fetch("/api/admin/models/load", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-RIS-Request": "1" }, body: JSON.stringify({ key, variant }) });
    const body = await r.json().catch(() => ({}));
    if (r.ok) return modelsView();
    if (r.status !== 409 || !body.needs_download) { ask.innerHTML = `<div class="card err">${esc(body.detail || body.error || r.status)}</div>`; return; }
    const group = (kind, title) => {
      const opts = body.options.filter((o) => o.kind === kind);
      return opts.length ? `<h4>${title}</h4>` + opts.map((o) => `<label class="opt"><input type="radio" name="dv" value="${esc(o.id)}" ${o.id === body.chosen && o.fit.ok ? "checked" : ""} ${o.fit.ok ? "" : "disabled"}>
        <b>${esc(o.id)}</b> · ${gb(o.bytes)} · download ${gb(o.download_bytes)}${o.suggested ? " · recommended" : ""}
        <span class="${o.fit.ok ? "muted" : "err"}">${o.fit.ok ? "fits this Mac" : "does not fit: " + esc(o.fit.reasons.join("; "))}</span></label>`).join("<br>") : "";
    };
    ask.innerHTML = `<div class="card"><h3>${esc(body.name)} is not on this Mac</h3>
      <p>Do you want to download it? Choose a quantized version (smaller and faster, slightly less accurate) or the full-precision original.</p>
      ${group("quantized", "Quantized")}${group("full", "Full precision (original weights)")}
      <p><label><input type="checkbox" id="dok"> Download the selected files from Hugging Face (<span class="loc">${esc(body.repo)}</span>) to this Mac</label></p>
      <p><button id="dgo" disabled>Download and load</button> <button class="ghost" id="dno">Cancel</button> <span id="dsz" class="muted"></span></p></div>`;
    const sel = () => ask.querySelector('input[name="dv"]:checked');
    const upd = () => {
      const o = sel() && body.options.find((x) => x.id === sel().value);
      document.getElementById("dsz").textContent = o ? `${gb(o.download_bytes)} will be downloaded` : "Choose a variant that fits";
      document.getElementById("dgo").disabled = !(o && document.getElementById("dok").checked);
    };
    ask.querySelectorAll("input").forEach((i) => (i.onchange = upd)); upd();
    document.getElementById("dno").onclick = () => { ask.innerHTML = ""; };
    document.getElementById("dgo").onclick = async () => {
      try { await api("/api/admin/models/download", { key, variant: sel().value, approve: true }); modelsView(); }
      catch (err) { ask.insertAdjacentHTML("beforeend", `<p class="err">${esc(err.message)}</p>`); }
    };
  }));
  if (busy && location.hash === "#/models") setTimeout(() => { if (location.hash === "#/models" && !document.getElementById("dok")) modelsView(); }, 2000);
}

async function route() {
  const h = location.hash || "#/search";
  try {
    if (h === "#/catalog") await catalogView();
    else if (h === "#/limits") await limitsView();
    else if (h === "#/models") await modelsView();
    else if (h === "#/blog") await libraryView();
    else if (h.startsWith("#/blog/")) await paperView(decodeURIComponent(h.slice(7)), true);
    else if (h.startsWith("#/paper/")) await paperView(decodeURIComponent(h.slice(8)));
    else await searchView();
  } catch (err) { if (err.message !== "Please sign in") view.innerHTML = `<div class="card err">${esc(err.message)}</div>`; }
}
window.addEventListener("hashchange", route);
// A figure kept for reading on this Mac only is refused to other computers: drop the broken picture, keep the caption.
document.addEventListener("error", (e) => {
  if (e.target instanceof HTMLImageElement && new URL(e.target.src).pathname.startsWith("/fig/")) e.target.remove();
}, true);
document.getElementById("signout").onclick = async () => {
  await fetch("/api/logout", { method: "POST", credentials: "same-origin", headers: { "X-RIS-Request": "1" } });
  showLogin();
};
route();
