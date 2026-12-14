// RIS Online: search-first workspace. All text from the API is escaped before insertion.
"use strict";
const view = document.getElementById("view");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const safeUrl = (u) => (/^https:\/\/[^\s"'<>]+$/.test(String(u || "")) ? u : null);

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-RIS-Request": "1" }, body: JSON.stringify(body) };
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
    if (next) location.href = next;
    else { location.hash = "#/search"; route(); }
  };
}

const chipsFor = (k, isNew) => [
  ...(k.available || []).map((a) => `<span class="chip ok">${esc({ "summary.quick": "Summary", "summary.extended": "Extended summary", blog: "Blog", representation: "Scientific representation" }[a] || a)} available</span>`),
  k.in_progress ? `<span class="chip run">Analysis in progress</span>` : "",
  !(k.available || []).length && !k.in_progress ? `<span class="chip">Needs analysis</span>` : "",
  isNew ? `<span class="chip new">New to shared memory</span>` : "",
].join("");

async function searchView() {
  const me = await api("/api/me");
  document.getElementById("who").textContent = `${me.user} · ${me.analyses_today}/${me.daily_analyses} analyses today`;
  document.getElementById("signout").hidden = false;
  document.getElementById("studio").hidden = !(me.roles || []).includes("engineer");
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
          <div class="chips">${chipsFor(h.knowledge, h.new_to_memory)}</div></div>`).join("")}</div>`;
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

async function paperView(pid) {
  const p = await api(`/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}`);
  const link = pid.startsWith("arxiv:") ? `https://arxiv.org/abs/${pid.slice(6)}` : null;
  view.innerHTML = `<div class="card"><a href="#/search">← Search</a><h2>${esc(p.title)}</h2>
    <div class="muted">${esc((p.authors || []).slice(0, 6).join(", "))} · ${esc(p.published)} · ${esc(p.paper_id)}
    ${link ? ` · <a href="${esc(link)}" target="_blank" rel="noopener noreferrer">Original paper</a>` : ""}</div>
    <div class="chips">${chipsFor(p.knowledge, false)}</div>
    <p>${esc(p.abstract || "")}</p>
    <p><button data-k="summary.quick">Summary</button> <button class="ghost" data-k="summary.extended">Extended summary</button> <button class="ghost" data-k="blog">Technical blog</button></p>
    <div id="status" class="muted"></div></div><div id="art"></div>`;
  view.querySelectorAll("[data-k]").forEach((b) => (b.onclick = () => analyze(pid, b.dataset.k)));
}

async function analyze(pid, kind) {
  const status = document.getElementById("status");
  const r = await api(`/api/papers/${encodeURIComponent(pid).replace(/%3A/gi, ":")}/analyze`, { kind });
  if (r.status === "ready") return showArtifact(r.artifact_id, "Served from shared memory: no new generation.");
  status.textContent = `Analysis job ${r.job_id}: ${r.status}`;
  const poll = async () => {
    const j = await api(`/api/jobs/${r.job_id}`);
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

async function route() {
  const h = location.hash || "#/search";
  try {
    if (h.startsWith("#/paper/")) await paperView(decodeURIComponent(h.slice(8)));
    else await searchView();
  } catch (err) { if (err.message !== "Please sign in") view.innerHTML = `<div class="card err">${esc(err.message)}</div>`; }
}
window.addEventListener("hashchange", route);
document.getElementById("signout").onclick = async () => {
  await fetch("/api/logout", { method: "POST", credentials: "same-origin", headers: { "X-RIS-Request": "1" } });
  showLogin();
};
route();
