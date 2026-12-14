import { cover, illustrate } from "./blog-images.js";
// RIS Studio client. Read-only views over /api. Every value from the API is escaped before it reaches the DOM:
// paper titles and repository links come from external sources and are untrusted.

// The Studio runs at "/" on its own and at "/studio/" inside RIS Online: every URL is built from the page's base.
const BASE = new URL(".", location.href.split("#")[0]).pathname;
const at = (p) => BASE + String(p).replace(/^\//, "");
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);
const api = async (path) => {
  const r = await fetch(at(path), { headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
};
// Only the authenticated package mounts this endpoint. Standalone Studio remains offline.
async function collection() {
  return BASE === "/studio/" ? api("/api/collection") : [];
}

let refreshTimer;
function followCollection(rows) {
  if (BASE !== "/studio/") return;
  const current = location.hash;
  const signature = items => JSON.stringify(items.map(p => p.versions));
  const before = signature(rows);
  clearTimeout(refreshTimer);
  async function check() {
    if (location.hash !== current) return;
    if (!document.hidden) {
      try {
        const next = await collection();
        if (location.hash !== current) return;
        if (signature(next) !== before) {
          const search = $("#arch-search")?.value, filter = $("#arch-filter")?.value;
          await render();
          if (location.hash === current && search !== undefined && $("#arch-search")) {
            $("#arch-search").value = search;
            $("#arch-filter").value = filter;
            $("#arch-search").oninput();
          }
          return;
        }
      } catch (err) {
        if (location.hash === current) view.textContent = err.message;
        return;
      }
    }
    refreshTimer = setTimeout(check, 20000);
  }
  refreshTimer = setTimeout(check, 20000);
}

function architectureIndex(models, papers, book) {
  const ids = new Set(models.map(m => m.arxiv_id));
  const extra = papers.filter(p => !ids.has(p.arxiv_id));
  const graphCount = models.filter(m => m.artifacts?.some(a => a.graph)).length;
  const diagram = p => p.figures.find(f => f.display && f.category === "architecture");
  const illustrated = extra.filter(diagram);
  const items = [
    ...models.map(m => ({type: m.artifacts?.some(a => a.graph) ? "graph" : "paper",
      text: [m.label,m.arxiv_id,m.paper,m.id].join(" "), html: () => archCard(m)})),
    ...extra.map(p => {
      const fig = diagram(p);
      const blog = "/#/blog/" + encodeURIComponent(p.paper_id);
      const figures = p.arxiv_id && p.figures.length ? "#/figures/" + encodeURIComponent(p.arxiv_id) : null;
      return {type: fig ? "diagram" : "paper", text: p.title + " " + p.paper_id, html: () =>
        `<article class="post-card arch-card">
          <div class="kicker">${esc(p.paper_id)} · ${esc(p.revision)} · ${p.kind === "blog.v3" ? "V3" : "V2"}</div>
          <h2><a href="${blog}">${esc(p.title)}</a></h2>
          <div class="post-meta"><span class="tag">${fig ? "Paper diagram" : "Paper only"}</span> No exported graph</div>
          ${fig && figures ? `<a href="${figures}"><img class="arch-preview" loading="lazy" src="/fig/${fig.display.sha256}" alt="${esc(fig.caption)}"></a>` : ""}
          ${p.method ? `<details><summary>Method from the paper</summary><blockquote>${esc(p.method)}</blockquote></details>` : ""}
          <div class="post-meta">${figures ? `<a href="${figures}">Figures (${p.figures.length})</a>` : ""}<a href="${blog}">Read analysis →</a></div>
        </article>`};
    })
  ];
  const order = {diagram: 0, graph: 1, paper: 2};
  items.sort((a,b) => order[a.type] - order[b.type]);
  view.innerHTML = `<div class="notice"><b>${items.length} entries</b> · ${graphCount} with computational graphs · ${illustrated.length} additional papers with architecture diagrams.
    Netron opens exported models. Diagrams and method excerpts come from the papers.
    ${book ? `<a href="${at("/arch-book/")}" target="_blank" rel="noopener">Architecture book →</a>` : ""}</div>
    <div class="fig-tools"><input type="search" id="arch-search" placeholder="Find a model, title or paper ID" aria-label="Find architecture">
    <select id="arch-filter" aria-label="Architecture evidence"><option value="">All entries</option><option value="graph">Computational graphs</option>
    <option value="diagram">Paper diagrams</option><option value="paper">Paper only</option></select>
    <span class="muted" id="arch-count"></span></div><div class="arch-grid"></div>`;
  const search = $("#arch-search"), filter = $("#arch-filter");
  function draw() {
    const matches = items.filter(i => (!filter.value || filter.value === i.type) && i.text.toLowerCase().includes(search.value.trim().toLowerCase()));
    $("#arch-count").textContent = matches.length + " shown";
    $(".arch-grid").innerHTML = matches.map(i => i.html()).join("") || '<p class="empty">No matching entries.</p>';
  }
  search.oninput = filter.onchange = draw;
  draw();
}

const fmtTime = (ts) => (ts ? new Date(ts).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "");
const compact = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}K` : `${n}`);

const PHASE_NAMES = {
  P0: "Audit and baselines", P1: "Discovery and persistence", P2: "Scientific extraction",
  P3: "Implementation intelligence", P4: "Knowledge and retrieval", P5: "Research reasoning",
  P6: "Book construction", P7: "Operations and release",
};
const STATES = {
  PASSED: ["s-good", "✓", "Passed"], FAILED: ["s-critical", "✕", "Failed"], BLOCKED: ["s-critical", "⊘", "Blocked"],
  REVIEW_REQUIRED: ["s-serious", "!", "Review required"], IN_PROGRESS: ["s-accent", "●", "In progress"],
  IMPLEMENTED: ["s-accent", "◐", "Implemented"], VALIDATING: ["s-accent", "◑", "Validating"],
  READY: ["s-neutral", "○", "Ready"], PENDING: ["s-neutral", "·", "Pending"], DEFERRED: ["s-neutral", "‖", "Deferred"],
};
const chip = (state) => {
  const [cls, ic, label] = STATES[state] || ["s-neutral", "·", state || "unknown"];
  return `<span class="chip ${cls}"><span class="ic" aria-hidden="true">${ic}</span>${esc(label)}</span>`;
};
// Segmented bar groups (status colours, fixed order, always with a legend).
const STATE_GROUPS = [
  ["Passed", ["PASSED"], "var(--good)"],
  ["In flight", ["IN_PROGRESS", "IMPLEMENTED", "VALIDATING"], "var(--accent)"],
  ["Review required", ["REVIEW_REQUIRED"], "var(--serious)"],
  ["Blocked or failed", ["BLOCKED", "FAILED"], "var(--critical)"],
  ["Ready or pending", ["READY", "PENDING"], "var(--axis)"],
];

// ---------------------------------------------------------------- tooltip
const tip = $("#tip");
document.addEventListener("mousemove", (e) => {
  const t = e.target.closest("[data-tip]");
  if (!t) { tip.classList.remove("show"); return; }
  tip.textContent = t.dataset.tip;
  tip.classList.add("show");
  const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  tip.style.left = `${x}px`;
  tip.style.top = `${e.clientY + 16}px`;
});

// ---------------------------------------------------------------- drawer
const drawer = $("#drawer");
const openDrawer = (title, html) => {
  $("#drawer-title").textContent = title;
  $("#drawer-body").innerHTML = html;
  drawer.classList.add("open");
  drawer.setAttribute("aria-hidden", "false");
};
const closeDrawer = () => { drawer.classList.remove("open"); drawer.setAttribute("aria-hidden", "true"); };
$("#drawer-close").addEventListener("click", closeDrawer);
document.addEventListener("keydown", (e) => e.key === "Escape" && closeDrawer());

async function showTask(id) {
  const t = await api(`/api/tasks/${encodeURIComponent(id)}`);
  const evidence = t.evidence.length
    ? `<div class="table-wrap"><table><thead><tr><th>Kind</th><th>Summary</th><th class="num">Exit</th><th>Recorded</th></tr></thead><tbody>${t.evidence
        .map((e) => `<tr><td><span class="tag">${esc(e.kind)}</span></td><td>${esc(e.summary)}<div class="muted mono" data-tip="${esc(e.sha256)}">${esc(e.evidence_id)}</div></td><td class="num">${esc(e.exit_code ?? "–")}</td><td>${esc(fmtTime(e.recorded_utc))}</td></tr>`)
        .join("")}</tbody></table></div>`
    : `<p class="empty">No evidence recorded in this epoch or earlier.</p>`;
  const events = t.events
    .map((e) => `<li><div class="what"><b>${esc(e.event_type)}</b> ${e.new_state ? `→ ${chip(e.new_state)}` : ""}<div class="why">${esc(e.reason)}</div></div><span class="muted" style="font-size:12px">${esc(fmtTime(e.ts_utc))}</span></li>`)
    .join("");
  openDrawer(`${t.task_id} · ${t.title}`, `
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">${chip(t.state)}
      ${(t.profiles || []).map((p) => `<span class="tag">Plan ${esc(p)}</span>`).join("")}
      <span class="tag">${t.mandatory ? "mandatory" : "optional"}</span><span class="tag">weight ${esc(t.weight)}</span></div>
    ${t.blocked_reason ? `<section><h3>Why it is blocked</h3><p>${esc(t.blocked_reason)}</p></section>` : ""}
    ${t.description ? `<section><h3>Source</h3><p>${esc(t.description)}</p></section>` : ""}
    <section><h3>Acceptance criteria</h3><ul>${(t.acceptance || []).map((a) => `<li>${esc(a)}</li>`).join("") || "<li class='muted'>Gate task: every mandatory applicable task in the phase passes.</li>"}</ul></section>
    <section><h3>Depends on</h3><p>${(t.depends_on || []).map((d) => `<a href="#/tasks" data-task="${esc(d)}">${esc(d)}</a>`).join(", ") || "<span class='muted'>nothing</span>"}</p></section>
    <section><h3>Required evidence</h3><p>${(t.required_evidence || []).map((k) => `<span class="tag">${esc(k)}</span>`).join(" ")}</p></section>
    <section><h3>Evidence</h3>${evidence}</section>
    <section><h3>History</h3><ul class="list">${events}</ul></section>`);
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-task]");
  if (el) { e.preventDefault(); showTask(el.dataset.task); }
});

// ---------------------------------------------------------------- markdown (escape first, then a small safe subset)
function md(src) {
  const inline = (s) => esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, href) => {
      const h = href.replace(/&amp;/g, "&");
      if (/^https?:\/\//i.test(h)) return `<a href="${esc(h)}" target="_blank" rel="noopener noreferrer">${text}</a>`;
      const doc = h.match(/^(?:\.\.\/)?(adr|architecture|experiments|qualification)?\/?([\w.-]+)\.md$/i);
      if (doc) return `<a href="#/documents" data-doc-ref="${esc(doc[2])}">${text}</a>`;
      return text;
    });
  const lines = src.replace(/\r/g, "").split("\n");
  let out = "", i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (/^```/.test(l)) {
      const buf = []; i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      out += `<pre><code>${esc(buf.join("\n"))}</code></pre>`; i++; continue;
    }
    const h = l.match(/^(#{1,4})\s+(.*)$/);
    if (h) { const n = Math.min(h[1].length, 3); out += `<h${n}>${inline(h[2])}</h${n}>`; i++; continue; }
    if (/^\|.*\|\s*$/.test(l)) {
      const rows = [];
      while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().slice(1, -1).split("|").map((c) => c.trim());
      const body = rows.filter((r, k) => !(k === 1 && /^\|[\s:|-]+\|$/.test(r.trim())));
      out += `<div class="table-wrap"><table><thead><tr>${cells(body[0]).map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${body
        .slice(1).map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {
      const ordered = /^\s*\d+\./.test(l); const items = [];
      while (i < lines.length && (/^\s*([-*]|\d+\.)\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
        if (/^\s*([-*]|\d+\.)\s+/.test(lines[i])) items.push(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ""));
        else items[items.length - 1] += " " + lines[i].trim();
        i++;
      }
      out += `<${ordered ? "ol" : "ul"}>${items.map((x) => `<li>${inline(x)}</li>`).join("")}</${ordered ? "ol" : "ul"}>`;
      continue;
    }
    if (!l.trim()) { i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\||\s*([-*]|\d+\.)\s)/.test(lines[i])) para.push(lines[i++]);
    out += `<p>${inline(para.join(" "))}</p>`;
  }
  return out;
}

// ---------------------------------------------------------------- views
const routes = {
  async overview() {
    const o = await api("/api/overview");
    const ev = await api("/api/events?limit=12");
    const byState = o.progress.tasks_by_state || {};
    const total = Object.values(byState).reduce((a, b) => a + b, 0);
    const passed = byState.PASSED || 0;
    const blocked = (byState.BLOCKED || 0) + (byState.FAILED || 0);
    const cur = o.current_phase;
    setHead("Overview", `Plan ${o.profile} is the active profile · progress counts only evidence-verified tasks`);
    const groups = STATE_GROUPS.map(([name, states, color]) => [name, states.reduce((a, s) => a + (byState[s] || 0), 0), color]);
    const seg = groups.filter(([, n]) => n > 0).map(([name, n, color]) =>
      `<span style="flex:${n};background:${color}" data-tip="${esc(name)}: ${n} of ${total} tasks"></span>`).join("");
    const phaseRows = o.phases.map((p) => {
      const done = p.required - p.not_passed.length;
      const pct = p.required ? (100 * done) / p.required : 0;
      const gate = p.qualifies ? chip("PASSED").replace("Passed", "Gate qualifies") : (p.phase === cur ? chip("IN_PROGRESS").replace("In progress", "Current") : chip("PENDING").replace("Pending", "Not yet"));
      const left = p.not_passed.length ? `Still open: ${p.not_passed.join(", ")}` : "All mandatory tasks passed";
      return `<div class="phase-row" data-tip="${esc(p.phase)} · ${done} of ${p.required} mandatory tasks passed\n${esc(left)}">
        <div class="name">${esc(p.phase)} ${esc(PHASE_NAMES[p.phase] || "")}<small>${p.tasks} tasks · ${p.verified_weighted_pct}% weighted</small></div>
        <div class="meter" role="meter" aria-valuemin="0" aria-valuemax="${p.required}" aria-valuenow="${done}" aria-label="${esc(p.phase)} mandatory tasks passed"><span style="width:${pct}%"></span></div>
        <div class="count">${done} / ${p.required}</div><div>${gate}</div></div>`;
    }).join("");
    const needs = [
      ...o.needs_you.map((t) => ({ t: `${t.task_id} needs your sign-off`, why: t.title, task: t.task_id })),
      ...o.proposed_adrs.map((a) => ({ t: `${a.title.split(":")[0]} awaits approval`, why: a.title.split(":").slice(1).join(":").trim(), doc: a.id })),
      ...o.blocked.map((t) => ({ t: `${t.task_id} is blocked`, why: t.blocked_reason || t.title, task: t.task_id })),
    ];
    view.innerHTML = `
      <div class="tiles">
        ${tile("Verified progress", `${o.progress.verification_completion_pct}%`, "weighted, P0–P7, evidence-gated")}
        ${tile("Tasks passed", `${passed} <span class="muted" style="font-size:15px">of ${total}</span>`, `applicable to Plan ${esc(o.profile)}, excluding deferred`)}
        ${tile("Current phase", esc(cur), esc(PHASE_NAMES[cur] || ""))}
        ${tile("Blocked or failed", blocked, blocked ? "see Needs you" : "nothing blocked")}
        ${tile("Open issues", o.open_issues, "risks, debt, discrepancies")}
      </div>
      <div class="grid cols-2">
        <div class="grid" style="align-content:start">
          <div class="card"><header><h2>Phase gates</h2><span class="muted">mandatory tasks for Plan ${esc(o.profile)}</span></header>${phaseRows}</div>
          <div class="card"><header><h2>Task states</h2><span class="muted">${total} tasks in the ledger</span></header>
            <div class="seg" role="img" aria-label="Task state distribution">${seg}</div>
            <div class="legend">${groups.map(([name, n, color]) => `<span><i style="background:${color}"></i>${esc(name)} ${n}</span>`).join("")}</div>
          </div>
        </div>
        <div class="grid" style="align-content:start">
          <div class="card"><header><h2>Needs you</h2><span class="muted">${needs.length} items</span></header>
            ${needs.length ? `<ul class="list">${needs.map((n) => `<li class="clickable" ${n.task ? `data-task="${esc(n.task)}"` : `data-doc="${esc(n.doc)}"`}><div class="what"><b>${esc(n.t)}</b><div class="why">${esc(n.why)}</div></div></li>`).join("")}</ul>` : `<p class="empty">Nothing waiting on you.</p>`}</div>
          <div class="card"><header><h2>Next ready</h2><span class="muted">dependencies met</span></header>
            ${o.next_ready.length ? `<ul class="list">${o.next_ready.map((t) => `<li class="clickable" data-task="${esc(t.task_id)}"><div class="what"><b>${esc(t.task_id)}</b> ${esc(t.title)}</div>${chip(t.state)}</li>`).join("")}</ul>` : `<p class="empty">No task is ready.</p>`}</div>
          <div class="card"><header><h2>Recent activity</h2><a href="#/activity">All activity</a></header>${eventList(ev)}</div>
        </div>
      </div>`;
    document.querySelectorAll("[data-doc]").forEach((el) => el.addEventListener("click", () => { location.hash = `#/documents/${el.dataset.doc}`; }));
  },

  async tasks() {
    setHead("Tasks and gates", "The Task Ledger is the authority: a task passes only with fresh, hash-verified evidence");
    const all = await api("/api/tasks");
    const phases = [...new Set(all.map((t) => t.phase_id))];
    const states = Object.keys(STATES).filter((s) => all.some((t) => t.state === s));
    view.innerHTML = `
      <div class="filters">
        <select id="f-phase"><option value="">All phases</option>${phases.map((p) => `<option>${esc(p)}</option>`).join("")}</select>
        <select id="f-state"><option value="">All states</option>${states.map((s) => `<option value="${s}">${esc(STATES[s][2])}</option>`).join("")}</select>
        <input id="f-q" type="search" placeholder="Search tasks" aria-label="Search tasks">
      </div>
      <div class="table-wrap"><table><thead><tr><th>Task</th><th>Title</th><th>State</th><th>Profiles</th><th>Evidence</th></tr></thead><tbody id="rows"></tbody></table></div>
      <p class="count-note" id="count"></p>`;
    const draw = () => {
      const ph = $("#f-phase").value, st = $("#f-state").value, q = $("#f-q").value.toLowerCase();
      const rows = all.filter((t) => (!ph || t.phase_id === ph) && (!st || t.state === st) && (!q || `${t.task_id} ${t.title}`.toLowerCase().includes(q)));
      $("#rows").innerHTML = rows.map((t) => `<tr class="clickable" data-task="${esc(t.task_id)}"><td class="mono">${esc(t.task_id)}</td>
        <td>${esc(t.title)}${t.mandatory ? "" : ' <span class="tag">optional</span>'}${t.blocked_reason ? `<div class="muted" style="font-size:12px">${esc(t.blocked_reason).slice(0, 160)}</div>` : ""}</td>
        <td>${chip(t.state)}</td><td>${(t.profiles || []).map((p) => `<span class="tag">${esc(p)}</span>`).join("")}</td>
        <td>${(t.required_evidence || []).map((k) => `<span class="tag">${esc(k)}</span>`).join("")}</td></tr>`).join("");
      $("#count").textContent = `${rows.length} of ${all.length} tasks`;
    };
    ["#f-phase", "#f-state", "#f-q"].forEach((s) => $(s).addEventListener("input", draw));
    draw();
  },

  async discovery() {
    setHead("Discovery feed", "Hugging Face paper selections captured by durable discovery jobs (raw snapshots in the artifact store)");
    const sources = await api("/api/discovery/sources");
    const withData = sources.filter((s) => s.records > 0);
    if (!withData.length) { view.innerHTML = `<div class="card"><p class="empty">No discovery records yet. Run <code>ris discover hf --kind daily --period YYYY-MM-DD</code>.</p></div>`; return; }
    view.innerHTML = `
      <div class="notice">Ordered by the source rank Hugging Face returned (upvotes). Window listings only: the trending sort ignores the date window, so it is never used for coverage (ADR-0005 D1).</div>
      <div class="filters">
        <select id="f-db">${withData.map((s) => `<option value="${s.db}">${esc(s.label)} · ${s.records} records</option>`).join("")}</select>
        <select id="f-period"></select>
        <input id="f-q" type="search" placeholder="Search titles or arXiv ids" aria-label="Search papers">
      </div>
      <div class="table-wrap" style="max-height:calc(100vh - 260px)"><table><thead><tr><th class="num">Rank</th><th class="num">Upvotes</th><th>Paper</th><th>Code</th></tr></thead><tbody id="rows"></tbody></table></div>
      <p class="count-note" id="count"></p>`;
    const fillPeriods = () => {
      const s = withData.find((x) => `${x.db}` === $("#f-db").value);
      $("#f-period").innerHTML = s.groups.map((g) => `<option value="${esc(g.source)}|${esc(g.period)}">${esc(g.source)} · ${esc(g.period)} · ${g.n}</option>`).join("");
    };
    const draw = async () => {
      const [source, period] = $("#f-period").value.split("|");
      const q = $("#f-q").value.trim();
      const rows = await api(`/api/discovery/records?db=${encodeURIComponent($("#f-db").value)}&source=${encodeURIComponent(source)}&period=${encodeURIComponent(period)}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
      const max = Math.max(1, ...rows.map((r) => r.upvotes || 0));
      $("#rows").innerHTML = rows.map((r) => {
        const id = (r.arxiv_id || r.paper_key.replace(/^arxiv:/, "")).replace(/[^\w.\-/]/g, "");
        const gh = safeUrl(r.github_repo);
        return `<tr><td class="num">${esc(r.rank ?? "–")}</td>
          <td class="num"><div class="bar-cell" data-tip="${esc(r.upvotes ?? 0)} upvotes"><span class="num-v">${esc(compact(r.upvotes || 0))}</span><span class="track"><span class="b" style="width:${(100 * (r.upvotes || 0)) / max}%"></span></span></div></td>
          <td><a href="https://huggingface.co/papers/${esc(id)}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a>
            <div class="muted mono">${esc(r.paper_key)} · <a href="https://arxiv.org/abs/${esc(id)}" target="_blank" rel="noopener noreferrer">arXiv</a></div></td>
          <td>${gh ? `<a href="${esc(gh)}" target="_blank" rel="noopener noreferrer">repository</a>` : '<span class="muted" style="white-space:nowrap">none listed</span>'}</td></tr>`;
      }).join("");
      $("#count").textContent = `${rows.length} papers shown`;
    };
    $("#f-db").addEventListener("change", () => { fillPeriods(); draw(); });
    $("#f-period").addEventListener("change", draw);
    let deb; $("#f-q").addEventListener("input", () => { clearTimeout(deb); deb = setTimeout(draw, 200); });
    fillPeriods(); draw();
  },

  async corpus() {
    setHead("Corpus and parsing", "Frozen development and held-out corpora, with the document parser baseline (P0.09, P0.10)");
    const [c, p] = await Promise.all([api("/api/corpus"), api("/api/parser")]);
    const paperTable = (rows) => `<div class="table-wrap"><table><thead><tr><th>Paper</th><th>arXiv</th><th>Published</th><th>Chapter</th><th class="num">PDF</th></tr></thead><tbody>${(rows || []).map((r) => `
      <tr><td>${esc(r.title)}<div class="muted" style="font-size:12px">${esc(r.first_author || "")}</div></td>
      <td class="mono"><a href="https://arxiv.org/abs/${esc(r.arxiv_id)}v${esc(r.latest_version)}" target="_blank" rel="noopener noreferrer">${esc(r.arxiv_id)}v${esc(r.latest_version)}</a></td>
      <td>${esc(r.published || "")}</td><td>${esc(r.chapter_hint || "")}</td>
      <td class="num" data-tip="sha256 ${esc(r.pdf?.sha256 || "not stored")}">${r.pdf ? `${(r.pdf.size_bytes / 1048576).toFixed(1)} MB` : "–"}</td></tr>`).join("")}</tbody></table></div>`;
    const parserRows = (p.papers || []).map((r) => `<tr><td>${esc(r.title)}</td><td class="num">${esc(r.native?.pages)}</td>
      <td class="num">${esc(r.native?.locators_verified)}</td><td class="num">${esc(r.docling?.tables)}</td><td class="num">${esc(r.docling?.formulas)}</td>
      <td class="num">${esc(r.docling?.pictures)}</td><td class="num">${esc(r.docling?.seconds)} s</td><td>${chip(r.docling?.status === "SUCCESS" ? "PASSED" : "FAILED").replace("Passed", "Success")}</td></tr>`).join("");
    view.innerHTML = `
      <div class="tiles" style="grid-template-columns:repeat(4,minmax(0,1fr))">
        ${tile("Development papers", (c.development || []).length, "used for tuning")}
        ${tile("Held-out papers", (c.held_out || []).length, "never used for tuning")}
        ${tile("Blueprint target", "30", "papers + 5 pinned repositories (P0.16)")}
        ${tile("Native locators", p.native_all_ok ? "All verified" : "Check", "every page re-found in its PDF")}
      </div>
      <div class="grid">
        <div class="card"><header><h2>Development corpus</h2><span class="muted">${esc(c.corpus_id || "")} · frozen ${esc(fmtTime(c.frozen_utc))}</span></header>${paperTable(c.development)}</div>
        <div class="card"><header><h2>Held-out corpus</h2><span class="muted">disjoint evaluation set</span></header>${paperTable(c.held_out)}</div>
        <div class="card"><header><h2>Parser baseline</h2><span class="muted">native text (pypdfium2) + Docling, CPU · run ${esc(fmtTime(p.run_utc))}</span></header>
          <div class="table-wrap"><table><thead><tr><th>Paper</th><th class="num">Pages</th><th class="num">Locators</th><th class="num">Tables</th><th class="num">Formulas</th><th class="num">Figures</th><th class="num">Docling time</th><th>Status</th></tr></thead><tbody>${parserRows}</tbody></table></div>
          ${p.note ? `<p class="count-note">${esc(p.note)}</p>` : ""}</div>
      </div>`;
  },

  async providers() {
    setHead("Providers", "Plan A, B and C share one evidence schema and the same gates; fallback happens per stage, not by rebuilding");
    const pr = await api("/api/providers");
    const label = { A: "Plan A · Google (ADK + Gemini)", B: "Plan B · NVIDIA (Nemotron)", C: "Plan C · Local, deterministic" };
    const factList = (f) => {
      if (!f || typeof f !== "object") return "";
      const entries = Object.entries(f).filter(([, v]) => v !== null && v !== "").slice(0, 8);
      return `<dl class="kv">${entries.map(([k, v]) => `<dt>${esc(k.replace(/_/g, " "))}</dt><dd>${esc(typeof v === "object" ? (Array.isArray(v) ? v.join(", ") : Object.entries(v).map(([a, b]) => `${a}: ${typeof b === "object" ? JSON.stringify(b) : b}`).join("; ")) : v)}</dd>`).join("")}</dl>`;
    };
    view.innerHTML = `<div class="grid cols-3">${["A", "B", "C"].map((plan) => `
      <div class="plan"><h2>${esc(label[plan])} ${pr.active_profile === plan ? '<span class="active-badge">Active</span>' : ""}</h2>
        ${pr.plans[plan].map((c) => `<div class="card ${c.task_id ? "clickable" : ""}" ${c.task_id ? `data-task="${esc(c.task_id)}"` : ""}>
          <header style="margin-bottom:4px"><h2 style="font-size:14px">${esc(c.name)}</h2>${c.state ? chip(c.state) : '<span class="tag">tooling</span>'}</header>
          ${c.task_id ? `<div class="muted mono">${esc(c.task_id)}</div>` : ""}
          ${c.blocked_reason ? `<p class="why" style="font-size:12.5px">${esc(c.blocked_reason)}</p>` : ""}
          ${factList(c.fact)}</div>`).join("")}
      </div>`).join("")}</div>
      <p class="count-note">Credentials live only in <code>.env</code> and <code>config/local</code>, which this dashboard never reads. Facts shown here pass through secret redaction.</p>`;
  },

  async memory() {
    setHead("Issues and decisions", "Known issues, recorded failures and architecture decisions from the Task Ledger");
    const m = await api("/api/memory");
    const issues = m.issues.map((i) => `<tr><td class="mono">${esc(i.issue_id)}</td><td><span class="tag">${esc(i.kind)}</span></td><td>${esc(i.title)}<div class="muted" style="font-size:12px">${esc(i.detail || "").slice(0, 240)}</div></td><td>${i.status === "open" ? chip("REVIEW_REQUIRED").replace("Review required", "Open") : chip("PASSED").replace("Passed", "Resolved")}</td><td class="mono">${esc(i.task_id || "")}</td></tr>`).join("");
    const failures = m.failures.map((f) => `<tr><td class="mono">${esc(f.failure_id)}</td><td>${esc(f.title)}<div class="muted" style="font-size:12px">${esc(f.root_cause_hypothesis || f.actual || "").slice(0, 220)}</div></td><td>${(f.categories || [f.category]).filter(Boolean).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}</td><td>${f.status === "resolved" ? chip("PASSED").replace("Passed", "Resolved") : chip("BLOCKED").replace("Blocked", esc(f.status))}</td><td class="mono">${esc(f.task_id || "")}</td></tr>`).join("");
    const decisions = m.decisions.map((d) => `<tr><td class="mono">${esc(d.adr_id || "")}</td><td>${esc(d.title || "")}<div class="muted" style="font-size:12px">${esc(d.summary || "").slice(0, 240)}</div></td><td>${esc(d.status || "")}</td></tr>`).join("");
    view.innerHTML = `<div class="grid">
      <div class="card"><header><h2>Issues</h2><span class="muted">${m.issues.length}</span></header>${issues ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Kind</th><th>Issue</th><th>Status</th><th>Task</th></tr></thead><tbody>${issues}</tbody></table></div>` : '<p class="empty">No issues.</p>'}</div>
      <div class="card"><header><h2>Failures</h2><span class="muted">${m.failures.length} recorded, including resolved</span></header>${failures ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Failure</th><th>Category</th><th>Status</th><th>Task</th></tr></thead><tbody>${failures}</tbody></table></div>` : '<p class="empty">No failures.</p>'}</div>
      <div class="card"><header><h2>Decisions</h2><span class="muted">${m.decisions.length}</span></header>${decisions ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Decision</th><th>Status</th></tr></thead><tbody>${decisions}</tbody></table></div>` : '<p class="empty">No decisions recorded in the ledger.</p>'}</div>
    </div>`;
  },

  async activity() {
    setHead("Activity", "Append-only ledger events, newest first");
    const ev = await api("/api/events?limit=200");
    view.innerHTML = `<div class="table-wrap"><table><thead><tr><th class="num">#</th><th>When</th><th>Event</th><th>Task</th><th>State</th><th>Reason</th></tr></thead><tbody>${ev.map((e) => `
      <tr><td class="num">${e.seq}</td><td style="white-space:nowrap">${esc(fmtTime(e.ts_utc))}</td><td>${esc(e.event_type)}</td>
      <td class="mono">${e.task_id ? `<a href="#/activity" data-task="${esc(e.task_id)}">${esc(e.task_id)}</a>` : ""}</td>
      <td>${e.new_state ? chip(e.new_state) : ""}</td><td>${esc(e.reason).slice(0, 200)}</td></tr>`).join("")}</tbody></table></div>`;
  },

  async original(arg) { return blogPost(decodeURIComponent(arg)); },
  async blog(arg) {
    if (BASE === "/studio/") {
      location.replace("/#/blog" + (arg ? "/" + encodeURIComponent("arxiv:" + decodeURIComponent(arg)) : ""));
      return;
    }
    if (arg) return blogPost(decodeURIComponent(arg));
    setHead("Paper blog", "Plain-language explainers of the corpus papers. AI-written; every number checked against the PDF");
    const [b, images] = await Promise.all([api("/api/blog"), api("/api/figures").catch(() => null)]);
    if (!b.posts.length) {
      view.innerHTML = `<div class="card"><p class="empty">No posts yet. Run <code>ris blog</code> to write them.</p></div>`;
      return;
    }
    const [hero, ...rest] = b.posts;
    view.innerHTML = `<div class="blog-index">${postCard(hero, images, true)}<div class="post-grid">${rest.map((p) => postCard(p, images)).join("")}</div></div>`;
  },

  async figures(arg) {
    setHead("Figures", "Explore original paper figures and compare exported graphs");
    const { showFigures } = await import("./figures.js");
    const papers = await collection();
    if (!location.hash.startsWith("#/figures")) return;
    await showFigures({ view, api, esc, arg, analyses: papers });
    if (location.hash.startsWith("#/figures")) followCollection(papers);
  },
  async arch(arg) {
    if (arg) {
      const [id, tab] = arg.split("/");
      return archModel(decodeURIComponent(id), tab);
    }
    setHead("Architectures", "Computational graphs, published diagrams and methods from analysed papers");
    const [a, papers] = await Promise.all([api("/api/architectures"), collection()]);
    if (!["#/arch", "#/arch/"].includes(location.hash)) return;
    architectureIndex(a.models, papers, a.book);
    followCollection(papers);
  },

  async documents(arg) {
    setHead("Blueprint and docs", "The design baseline, architecture decisions and qualification records");
    const d = await api("/api/docs");
    const groups = { adr: "Architecture decisions", architecture: "Architecture", experiments: "Experiments", qualification: "Qualification" };
    view.innerHTML = `<div class="docs">
      <div class="card doc-list"><h3>Design baseline</h3>
        ${d.blueprint ? `<a href="#/documents/blueprint" data-open="blueprint">Engineering Blueprint 1.0 (PDF)</a>` : ""}
        <a href="#/documents/architecture:blueprint-reconciliation">Blueprint reconciliation</a>
        ${d.book ? `<a href="#/documents/book">Quarto sample book</a>` : ""}
        ${Object.entries(groups).map(([g, name]) => `<h3>${esc(name)}</h3>${d.docs.filter((x) => x.group === g).map((x) => `<a href="#/documents/${esc(x.id)}">${esc(x.title)}</a>`).join("")}`).join("")}
      </div>
      <div class="card" id="doc-view"><p class="empty">Choose a document.</p></div></div>`;
    const target = arg || "architecture:blueprint-reconciliation";
    document.querySelectorAll(".doc-list a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#/documents/${target}`));
    const pane = $("#doc-view");
    if (target === "blueprint") pane.innerHTML = `<iframe class="viewer" src="${at("/files/blueprint.pdf")}" title="RIS Engineering Blueprint 1.0"></iframe>`;
    else if (target === "book") pane.innerHTML = `<p style="margin:0 0 10px"><a href="${at("/book/")}" target="_blank" rel="noopener">Open the book in a new tab</a></p><iframe class="viewer" src="${at("/book/")}" title="Quarto sample book"></iframe>`;
    else {
      const doc = await api(`/api/docs/${encodeURIComponent(target)}`).catch(() => null);
      pane.innerHTML = doc ? `<article class="prose">${md(doc.markdown)}</article>` : `<p class="empty">Document not found.</p>`;
      pane.querySelectorAll("[data-doc-ref]").forEach((a) => {
        const hit = d.docs.find((x) => x.id.endsWith(`:${a.dataset.docRef}`));
        if (hit) a.setAttribute("href", `#/documents/${hit.id}`);
      });
    }
  },
};

// ---------------------------------------------------------------- architectures
const PLAN = { "A+B": ["s-good", "✓", "Plan A + B"], B: ["s-good", "✓", "Plan B"], A: ["s-accent", "◐", "Plan A only"],
  C: ["s-warning", "!", "Plan C"], blocked: ["s-critical", "⊘", "Blocked"] };
const planChip = (m) => { const [c, i, l] = PLAN[m.status === "blocked" ? "blocked" : m.plan] || ["s-neutral", "·", m.plan || "none"];
  return `<span class="chip ${c}"><span class="ic" aria-hidden="true">${i}</span>${esc(l)}</span>`; };
const fmtNum = (n) => (n == null ? "–" : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : `${n}`);
const shortCls = (c) => (c ? String(c).split(".").pop() : "");
const netronUrl = (a) => `${at("/netron/index.html")}?url=${encodeURIComponent(at(`/models/${a.id}/${a.name}`))}&identifier=${encodeURIComponent(a.name)}`;

function archCard(m) {
  const s = m.ir_summary || {}, rs = s.runtime_shapes || {};
  const graph = (m.artifacts || []).find((a) => a.graph && a.name.endsWith(".onnx")) || (m.artifacts || []).find((a) => a.graph);
  return `<a class="post-card arch-card" href="#/arch/${encodeURIComponent(m.id)}">
    <div class="kicker">${esc(m.arxiv_id)}</div><h2>${esc(m.label)}</h2>
    <div class="post-meta" style="margin-top:0">${planChip(m)}<span>${esc((m.status || "").replace(/_/g, " "))}</span></div>
    ${m.status_reason ? `<p class="dek" style="font-family:inherit;font-size:13px">${esc(m.status_reason.length > 200 ? `${m.status_reason.slice(0, 200).replace(/\s+\S*$/, "")}…` : m.status_reason)}</p>` : ""}
    ${s.nodes ? `<div class="arch-stats"><div><b>${fmtNum(s.nodes)}</b><span>operators</span></div><div><b>${fmtNum(s.parameter_count)}</b><span>parameters</span></div>
      <div><b>${fmtNum(s.modules)}</b><span>modules</span></div><div><b>${rs.checked ? Math.round(100 * rs.verified / rs.checked) : 0}%</b><span>shapes verified at runtime</span></div></div>` : ""}
    <div class="post-meta">${(m.artifacts || []).map((a) => `<span class="tag">${esc(a.name.split(".").slice(1).join(".") || a.name)}</span>`).join("")}
      ${graph ? `<span>Open in Netron →</span>` : ""}</div></a>`;
}

async function archModel(id, tab, pick) {
  const all = await api("/api/architectures");
  const m = all.models.find((x) => x.id === id);
  if (!m) { view.innerHTML = `<div class="card"><p class="empty">Unknown model.</p></div>`; return; }
  tab = tab || ((m.artifacts || []).length ? "netron" : "align");
  setHead(m.label, m.paper || "");
  const arts = m.artifacts || [];
  const chosen = arts.find((a) => a.id === pick) || arts.find((a) => a.graph && a.name.endsWith(".onnx")) || arts[0];
  const src = m.source || {}, off = m.official_repository || {};
  view.innerHTML = `<div class="arch-head card">
      <div><a class="back" href="#/arch">← All models</a></div>
      <div class="post-meta" style="margin:6px 0 0">${planChip(m)}<span>${esc((m.status || "").replace(/_/g, " "))}</span>
        ${m.init === "random_init" ? `<span class="chip s-warning"><span class="ic">!</span>random weights</span>` : ""}</div>
      <table class="kv"><tbody>
        <tr><th>Official code</th><td>${off.canonical ? `${esc(off.canonical)} <span class="mono muted">@${esc((off.commit || "").slice(0, 12))}</span> · ${esc(off.license_spdx || "")}` : "–"}</td></tr>
        <tr><th>Weights source</th><td>${src.hf_repo ? `${esc(src.hf_repo)} <span class="mono muted">@${esc((src.revision || "").slice(0, 12))}</span> · ${esc((src.classification || "").replace(/_/g, " "))}${src.ported_by ? ` · ported by ${esc(src.ported_by.split(" (")[0])}` : ""}` : "–"}</td></tr>
        ${m.status_reason ? `<tr><th>Note</th><td>${esc(m.status_reason)}</td></tr>` : ""}
      </tbody></table>
      <div class="tabs" role="tablist">${[["netron", "Netron"], ["align", "Paper alignment"], ["ir", "IR explorer"], ["checks", "Artifacts and checks"]].map(([k, l]) =>
        `<button class="tab${k === tab ? " active" : ""}" data-tab="${k}" role="tab">${l}</button>`).join("")}</div></div>
    <div id="arch-body"></div>`;
  view.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => archModel(id, b.dataset.tab, chosen && chosen.id)));
  const body = $("#arch-body");
  if (tab === "netron") {
    if (!all.netron) { body.innerHTML = `<div class="card"><p class="empty">Netron is not installed locally. Use the IR explorer.</p></div>`; return; }
    if (!chosen) { body.innerHTML = `<div class="card"><p class="empty">No artifact can be opened for this model. ${esc(m.status_reason || "")}</p></div>`; return; }
    body.innerHTML = `<div class="card"><div class="artifact-pick">${arts.map((a) => `<button class="btn${a.id === chosen.id ? " primary" : ""}" data-art="${esc(a.id)}">${esc(a.label)}${a.netron_ok === false ? " · Netron cannot open" : ""}</button>`).join("")}</div>
      ${chosen.netron_ok === false ? `<div class="notice">The pinned Netron cannot open this file: ${esc(((chosen.netron || {}).error || (chosen.netron || {}).message || "").slice(0, 200))}. The file itself passed its checks; pick another format to see the graph.</div>` : ""}
      <p class="muted" style="font-size:12px;margin:8px 0">${esc(chosen.name)} · ${esc(chosen.provenance)} · sha256 <span class="mono">${esc(chosen.sha256.slice(0, 16))}</span> ·
        ${chosen.graph ? "computational graph" : "weights only (Netron lists tensors; there is no graph in this file)"} ·
        <a href="${esc(netronUrl(chosen))}" target="_blank" rel="noopener">open full window</a></p>
      <iframe class="viewer netron" src="${esc(netronUrl(chosen))}" title="Netron: ${esc(chosen.name)}"></iframe></div>`;
    body.querySelectorAll("[data-art]").forEach((b) => b.addEventListener("click", () => archModel(id, "netron", b.dataset.art)));
    body.querySelector("iframe").addEventListener("load", () => setTimeout(() => window.scrollTo(0, 0), 300)); // Netron focuses itself
  } else if (tab === "ir") {
    await irExplorer(body, m, pick);
  } else if (tab === "align") {
    await alignmentView(body, m);
  } else {
    const man = await api(`/api/architectures/${encodeURIComponent(id)}/manifest`).catch(() => null);
    body.innerHTML = man ? checksView(man) : `<div class="card"><p class="empty">No manifest.</p></div>`;
  }
}

const OUTCOME = { ok: ["s-good", "✓", "OK"], failed: ["s-critical", "✕", "Failed"], unavailable: ["s-neutral", "○", "Unavailable"] };
function checksView(man) {
  const rows = (man.results || []).map((r) => { const [c, i, l] = OUTCOME[r.outcome] || ["s-neutral", "·", r.outcome];
    const par = r.parity ? Object.entries(r.parity.max_abs_diff).map(([k, v]) => `${esc(k)} ${Number(v).toExponential(1)}`).join(", ") : "";
    return `<tr><td><b>${esc(r.adapter)}</b></td><td><span class="chip ${c}"><span class="ic">${i}</span>${l}</span></td><td>${esc(r.format || "")}</td>
      <td>${r.parity ? `${r.parity.passed ? "✓" : "✕"} ${par}` : ""}</td><td>${r.files.map((f) => `<span class="mono">${esc(f.name)}</span>`).join("<br>")}</td>
      <td class="why">${esc(r.reason || Object.entries(r.config || {}).filter(([k]) => k !== "failed_attempts").map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join("; ")).slice(0, 260)}</td></tr>`; }).join("");
  const ck = man.official_checkpoint || {}, files = (man.source || {}).files || [];
  return `<div class="card"><header><h2>Adapters</h2><span class="muted">${esc(man.generated_utc || "")}</span></header>
    <div class="table-wrap"><table><thead><tr><th>Adapter</th><th>Outcome</th><th>Format</th><th>Parity vs PyTorch</th><th>Files</th><th>Configuration or reason</th></tr></thead><tbody>${rows}</tbody></table></div></div>
    <div class="card" style="margin-top:var(--gap)"><header><h2>Identity</h2></header><table class="kv"><tbody>
      ${files.map((f) => `<tr><th>${esc(f.name)}</th><td class="mono">${esc(f.sha256)}${f.identity ? `<br><span class="muted">${esc(f.identity)}</span>` : ""}</td></tr>`).join("")}
      ${ck.sha256 ? `<tr><th>${esc(ck.name)}</th><td class="mono">${esc(ck.sha256)}<br><span class="muted">${esc(ck.identity)}</span></td></tr>` : ""}
      <tr><th>Versions</th><td class="mono">${Object.entries(man.versions || {}).map(([k, v]) => `${esc(k)} ${esc(v)}`).join(" · ")}</td></tr>
    </tbody></table></div>`;
}

const ALN = { proposed: ["s-accent", "◐", "Proposed: awaits review"], training_only: ["s-neutral", "○", "Training only"],
  not_in_graph: ["s-neutral", "○", "Not in this graph"], folded_at_export: ["s-warning", "!", "Folded at export"],
  disabled_in_checkpoint: ["s-neutral", "○", "Disabled in checkpoint"], no_naming_evidence: ["s-warning", "!", "Not named in code"],
  conceptual: ["s-warning", "!", "Conceptual (paper only)"] };
const alnChip = (k) => { const [c, i, l] = ALN[k] || ["s-neutral", "·", k]; return `<span class="chip ${c}"><span class="ic" aria-hidden="true">${i}</span>${esc(l)}</span>`; };

async function alignmentView(body, m) {
  body.innerHTML = `<div class="card"><p class="empty">Loading…</p></div>`;
  const ir = m.ir_summary ? await api(`/api/architectures/${encodeURIComponent(m.id)}/ir`).catch(() => null) : null;
  const doc = ir || await api(`/api/architectures/${encodeURIComponent(m.id)}/concepts`).catch(() => null);
  if (!doc) { body.innerHTML = `<div class="card"><p class="empty">No alignment yet. Run <code>python -m ris.modelarch.align</code>.</p></div>`; return; }
  const eqs = new Map((doc.equations || []).map((e) => [e.id, e]));
  const items = ir ? (ir.alignments || []) : (doc.concepts || []).map((c) => ({ ...c, status: "conceptual", paper: { equations: c.equations, passages: c.passages } }));
  const eqHtml = (id) => { const e = eqs.get(id); if (!e) return ""; const l = e.locator;
    return `<div class="eq"><div class="eq-meta mono">${esc(l.file)}:${esc(l.line_start)}${e.label ? ` · ${esc(e.label)}` : ""}${e.section ? ` · §${esc(e.section)}` : ""}</div><pre><code>${esc(e.latex)}</code></pre></div>`; };
  body.innerHTML = `<div class="notice">${ir ? `Paper → equation → module → operator → source. A link appears only when both the paper and the exported graph contain it;
      otherwise the reason is shown. Every link is <b>proposed</b> until a named reviewer accepts it.`
      : `This model has no inspectable graph (${esc(m.status_reason || m.status)}). Below is the architecture as the paper states it, with page and LaTeX locators (Plan C).`}</div>
    <div class="aln-list">${items.map((r) => `<article class="card aln" id="${esc(r.id)}">
      <header><h2>${esc(r.name)}</h2>${alnChip(r.status === "unaligned" ? r.reason : r.status)}</header>
      ${r.note ? `<p class="muted" style="margin:-4px 0 10px;font-size:12.5px">${esc(r.note)}${r.class_evidence ? ` · ${esc(r.class_evidence)}` : ""}</p>` : ""}
      <div class="aln-cols">
        <div><h3>Paper</h3>${(r.paper.equations || []).slice(0, 3).map(eqHtml).join("")}
          ${(r.paper.passages || []).slice(0, 2).map((p) => `<blockquote><span class="tag">p. ${esc(p.page)}</span> ${esc(p.quote)}</blockquote>`).join("")}</div>
        <div><h3>Graph</h3>${(r.modules || []).length ? `<p>${r.modules.slice(0, 8).map((x) => `<button class="tag linkish" data-goto-mod="${esc(x.path)}">${esc(x.path || "(root)")}</button>`).join(" ")}${r.modules.length > 8 ? ` <span class="muted">+${r.modules.length - 8} more</span>` : ""}</p>
            <p class="muted" style="font-size:12.5px">${esc(r.operator_count)} operators: ${Object.entries(r.op_types || {}).slice(0, 6).map(([k, v]) => `${esc(k)} ${esc(v)}`).join(" · ")}</p>` : `<p class="muted">–</p>`}
          ${(r.source || []).length ? `<h3>Source</h3><ul class="src">${r.source.slice(0, 5).map((s) => `<li class="mono">${esc(s.package)}@${esc(String(s.revision).slice(0, 12))} ${esc(s.file)}:${esc(s.line)} <span class="muted">${esc(s.symbol)}</span></li>`).join("")}</ul>` : ""}</div>
      </div></article>`).join("")}</div>`;
  body.querySelectorAll("[data-goto-mod]").forEach((b) => b.addEventListener("click", () => archModel(m.id, "ir", `mod:${b.dataset.gotoMod}`)));
}

async function irExplorer(body, m, pick) {
  if (!m.ir_summary) { body.innerHTML = `<div class="card"><p class="empty">No Architecture IR for this model. ${esc(m.status_reason || "")}</p></div>`; return; }
  body.innerHTML = `<div class="card"><p class="empty">Loading the IR…</p></div>`;
  const ir = await api(`/api/architectures/${encodeURIComponent(m.id)}/ir`);
  const g = ir.graph, mods = new Map(g.modules.map((x) => [x.path, x]));
  const kids = new Map(); g.modules.forEach((x) => { if (x.parent != null) { if (!kids.has(x.parent)) kids.set(x.parent, []); kids.get(x.parent).push(x.path); } });
  const tensors = new Map(g.tensors.map((t) => [t.name, t])), params = new Map(g.parameters.map((p) => [p.name, p]));
  const shape = (n) => { const t = tensors.get(n) || params.get(n); return t ? `[${(t.runtime_shape || t.shape || []).join("×")}]` : ""; };
  const prov = (p) => `<span class="prov p-${esc(p)}">${esc((p || "").replace("_", " "))}</span>`;
  const tree = (path, depth) => { const x = mods.get(path); const ch = (kids.get(path) || []).filter((c) => (mods.get(c) || {}).ops > 0);
    return `<li><button class="mod" data-mod="${esc(path)}" style="padding-left:${6 + depth * 12}px">${ch.length ? "▸ " : "· "}<b>${esc(path.split(".").pop() || "(root)")}</b>
      <span class="muted">${esc(shortCls(x.class))}</span><span class="n">${fmtNum(x.ops)}</span></button>${depth < 1 && ch.length ? `<ul>${ch.map((c) => tree(c, depth + 1)).join("")}</ul>` : ""}</li>`; };
  const s = ir.summary, rs = s.runtime_shapes || {};
  body.innerHTML = `<div class="ir">
    <div class="card ir-tree"><header><h2>Modules</h2><span class="muted">${fmtNum(s.modules)}</span></header><ul class="tree">${tree("", 0)}</ul></div>
    <div class="card ir-detail" id="ir-detail"></div></div>`;
  const show = (path) => {
    const x = mods.get(path) || {}; const direct = g.nodes.filter((n) => n.module_path === path || (n.module_path || "").startsWith(path ? `${path}.` : ""));
    const ch = (kids.get(path) || []).filter((c) => (mods.get(c) || {}).ops > 0);
    $("#ir-detail").innerHTML = `<header><h2 class="mono" style="font-size:14px">${esc(path || "(root)")}</h2><span class="muted">${esc(x.class || "")}</span></header>
      <div class="arch-stats"><div><b>${fmtNum(x.ops)}</b><span>operators</span></div><div><b>${fmtNum(x.parameters)}</b><span>parameters</span></div>
        <div><b>${s.source_coverage != null ? Math.round(100 * s.source_coverage) : 0}%</b><span>operators with source (model)</span></div>
        <div><b>${rs.checked ? `${rs.verified}/${rs.checked}` : "–"}</b><span>tensor shapes verified at runtime (model)</span></div></div>
      ${ch.length ? `<p class="submods">${ch.map((c) => `<button class="tag linkish" data-mod="${esc(c)}">${esc(c.split(".").pop())} · ${fmtNum((mods.get(c) || {}).ops)}</button>`).join(" ")}</p>` : ""}
      <div class="table-wrap"><table><thead><tr><th>Operator</th><th>Module</th><th>Inputs → outputs</th><th>Source</th><th>Provenance</th></tr></thead><tbody>
      ${direct.slice(0, 400).map((n) => `<tr><td><b>${esc(n.op_type)}</b><div class="muted mono" style="font-size:11px">${esc(n.aten_op || "")}</div></td>
        <td class="mono" style="font-size:11.5px">${esc((n.module_path || "").slice(path ? path.length + 1 : 0) || "·")}</td>
        <td class="mono" style="font-size:11.5px">${n.inputs.filter(Boolean).map((i) => esc(shape(i))).join(" ")} → ${n.outputs.map((o) => esc(shape(o))).join(" ")}</td>
        <td class="mono" style="font-size:11.5px">${n.source ? `${esc(n.source.package)}@${esc(String(n.source.revision).slice(0, 12))}<br>${esc(n.source.file)}:${esc(n.source.line)}` : "–"}</td>
        <td>${prov(n.provenance)} ${n.outputs.some((o) => (tensors.get(o) || {}).provenance === "runtime_verified") ? prov("runtime_verified") : ""}
          ${(n.alignments || []).map((a) => `<button class="tag linkish" data-goto-aln="${esc(a)}">↔ ${esc(a.split(":").pop().replace(/_/g, " "))}</button>`).join("")}</td></tr>`).join("")}
      </tbody></table></div>${direct.length > 400 ? `<p class="muted">Showing 400 of ${direct.length} operators; choose a smaller module.</p>` : ""}`;
    body.querySelectorAll(".ir [data-mod]").forEach((b) => b.classList.toggle("active", b.dataset.mod === path));
    $("#ir-detail").querySelectorAll("[data-mod]").forEach((b) => b.addEventListener("click", () => show(b.dataset.mod)));
    $("#ir-detail").querySelectorAll("[data-goto-aln]").forEach((b) => b.addEventListener("click", async () => {
      await archModel(m.id, "align"); document.getElementById(b.dataset.gotoAln)?.scrollIntoView({ behavior: "smooth" }); }));
  };
  body.querySelectorAll(".ir-tree [data-mod]").forEach((b) => b.addEventListener("click", () => show(b.dataset.mod)));
  const start = pick && pick.startsWith("mod:") ? pick.slice(4) : "model.encoder.layers.0.self_attn";
  show(mods.has(start) ? start : "");
}

// ---------------------------------------------------------------- paper blog
const checkBadge = (status) => (status === "numbers_checked"
  ? `<span class="chip s-good"><span class="ic" aria-hidden="true">✓</span>Numbers checked</span>`
  : `<span class="chip s-warning"><span class="ic" aria-hidden="true">!</span>Needs review</span>`);
const authorYear = (p) => `${p.first_author ? `${esc(p.first_author.split(" ").slice(-1)[0])} et al.` : "Unknown authors"}, ${esc((p.published || "").slice(0, 4))}`;

function postCard(p, images, hero = false) {
  return `<a class="post-card${hero ? " hero" : ""}" href="#/blog/${encodeURIComponent(p.id)}">
    <div class="kicker">${esc(p.paper.chapter_hint || "Paper")}</div>
    ${cover(images, p.paper, esc)}
    <h2>${esc(p.headline)}</h2>
    <p class="dek">${esc(p.dek)}</p>
    ${hero ? `<ul class="tldr-mini">${(p.tldr || []).map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
    <div class="post-meta"><span>${authorYear(p.paper)}</span><span>${esc(p.reading_minutes)} min read</span>${checkBadge(p.status)}</div>
  </a>`;
}

async function blogPost(id) {
  const r = await api(`/api/blog/${encodeURIComponent(id)}`);
  const p = r.paper, post = r.post, chk = r.checks, gen = r.generation, n = chk.numbers || {};
  setHead("Paper blog", p.title);
  const abs = safeUrl(p.abs_url);
  const unmatched = Object.keys(n.prose_unmatched || {});
  const sections = [
    ...post.sections.map((s, i) => [`sec-${i}`, s.heading]),
    ...(post.key_numbers.length ? [["sec-numbers", "Key numbers"]] : []),
    ...(post.glossary.length ? [["sec-glossary", "Glossary"]] : []),
    ...(post.limitations.length ? [["sec-limits", "Limitations"]] : []),
    ["sec-who", "Who should read it"],
  ];
  const calls = (gen.calls || []).map((c) => `${esc(c.purpose.split(":")[0])}: ${esc(c.input_tokens)} in / ${esc(c.output_tokens)} out`).join("<br>");
  view.innerHTML = `<div class="article-wrap">
    <article class="article">
      <a class="back" href="#/blog">← All posts</a>
      <div class="kicker">${esc(p.chapter_hint || "Paper")} · ${p.set === "development" ? "Development set" : "External paper"}</div>
      <h1 class="headline">${esc(post.headline)}</h1>
      <p class="dek">${esc(post.dek)}</p>
      <div class="byline"><span>On <em>${esc(p.title)}</em></span><span>${authorYear(p)}</span>
        <span class="mono">arXiv ${esc(p.arxiv_id)}v${esc(p.version)}</span><span>${esc(r.reading_minutes)} min read</span>${checkBadge(chk.status)}</div>
      <div class="notice ai-note">${esc(r.label)}
        ${unmatched.length ? `<br><b>Not found in the paper:</b> ${unmatched.map(esc).join(", ")}` : ""}
        ${(chk.injection_flags || []).length ? `<br><b>Suspicious text in the PDF:</b> ${chk.injection_flags.map(esc).join("; ")}` : ""}</div>
      <section class="tldr"><h2>TL;DR</h2><ul>${post.tldr.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></section>
      ${post.sections.map((s, i) => `<section id="sec-${i}"><h2>${esc(s.heading)}</h2><div class="body">${md(s.body)}</div></section>`).join("")}
      ${post.key_numbers.length ? `<section id="sec-numbers"><h2>Key numbers</h2><div class="stats">${post.key_numbers.map((k) => `
        <div class="stat"><div class="v">${esc(k.value)}</div><div class="w">${esc(k.what)}</div>
        <div class="p"><span class="ic" aria-hidden="true">✓</span> Found on p. ${(k.pages_found || []).map(esc).join(", ")}</div></div>`).join("")}</div></section>` : ""}
      ${post.glossary.length ? `<section id="sec-glossary"><h2>Glossary</h2><dl class="glossary">${post.glossary.map((g) => `<dt>${esc(g.term)}</dt><dd>${esc(g.meaning)}</dd>`).join("")}</dl></section>` : ""}
      ${post.limitations.length ? `<section id="sec-limits"><h2>Limitations</h2><ul class="body">${post.limitations.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></section>` : ""}
      <section id="sec-who"><h2>Who should read the paper</h2><p class="body">${esc(post.who_should_read)}</p></section>
      <footer class="article-foot">
        ${abs ? `<a class="btn primary" href="${esc(abs)}" target="_blank" rel="noopener noreferrer">Read the paper on arXiv ↗</a>` : ""}
        <details class="howmade"><summary>How this post was made</summary>
          <table class="kv"><tbody>
            <tr><th>Model</th><td>${esc(gen.model_version || gen.model)} <span class="muted">(${esc(gen.provider)})</span></td></tr>
            <tr><th>Prompt</th><td>${esc(gen.prompt_version)} <span class="mono muted">${esc((gen.prompt_sha256 || "").slice(0, 12))}</span></td></tr>
            <tr><th>Calls</th><td>${calls}</td></tr>
            <tr><th>Cost estimate</th><td>$${esc(gen.usd_estimate)} <span class="muted">(upper-bound prices; $0 on the free tier)</span></td></tr>
            <tr><th>Number check</th><td>${esc(n.prose_numbers_checked)} numbers in the text, ${esc(unmatched.length)} unmatched;
              ${esc(n.key_numbers_kept)} key numbers kept, ${esc((n.key_numbers_removed || []).length)} removed
              ${(n.key_numbers_removed || []).length ? `<br>${n.key_numbers_removed.map((k) => `${esc(k.value)}: ${esc(k.reason)}`).join("<br>")}` : ""}
              ${(n.repaired_numbers || []).length ? `<br>Removed by repair: ${n.repaired_numbers.map(esc).join(", ")}` : ""}</td></tr>
            <tr><th>Source</th><td>${esc(chk.pages_sent)} of ${esc(p.pages)} PDF pages sent; PDF <span class="mono">${esc(p.pdf_sha256.slice(0, 12))}</span></td></tr>
            <tr><th>Written</th><td>${esc(fmtTime(gen.generated_utc))}</td></tr>
          </tbody></table>
        </details>
      </footer>
    </article>
    <nav class="toc" aria-label="On this page"><div class="toc-h">On this page</div>
      ${sections.map(([sid, h]) => `<a href="#/blog/${encodeURIComponent(id)}" data-scroll="${sid}">${esc(h)}</a>`).join("")}</nav>
  </div>`;
  view.querySelectorAll("[data-scroll]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    document.getElementById(a.dataset.scroll)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }));
  window.scrollTo(0, 0);
  await illustrate({ view, p, api, esc, netronUrl });
}

function tile(label, value, sub) {
  return `<div class="tile"><div class="label">${esc(label)}</div><div class="value">${value}</div><div class="sub">${sub}</div></div>`;
}
function eventList(ev) {
  return `<ul class="list">${ev.map((e) => `<li><div class="what"><b>${esc(e.task_id || e.event_type)}</b> ${e.new_state ? chip(e.new_state) : `<span class="muted">${esc(e.event_type)}</span>`}<div class="why">${esc(e.reason).slice(0, 140)}</div></div><span class="muted" style="font-size:12px;white-space:nowrap">${esc(fmtTime(e.ts_utc))}</span></li>`).join("")}</ul>`;
}
function setHead(title, sub) { $("#page-title").textContent = title; $("#page-sub").textContent = sub; document.title = `${title} · RIS Studio`; }

async function foot() {
  try {
    const o = await api("/api/overview");
    $("#foot").innerHTML = `<div class="row"><span>Profile</span><b>Plan ${esc(o.profile)}</b></div>
      ${o.git ? `<div class="row"><span>${esc(o.git.branch)}</span><span class="mono">${esc(o.git.commit)}${o.git.dirty ? " · modified" : ""}</span></div>` : ""}
      <div class="row"><span>Session</span><span>${o.session ? "active" : "none"}</span></div>`;
  } catch { /* footer is best-effort */ }
}

async function render() {
  clearTimeout(refreshTimer);
  const [, name = "overview", ...rest] = (location.hash || "#/overview").split("/");
  const fn = routes[name] || routes.overview;
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === name));
  closeDrawer();
  view.innerHTML = `<p class="empty">Loading…</p>`;
  try { await fn(rest.join("/") || undefined); } catch (err) { view.innerHTML = `<div class="card"><p class="empty">Could not load this view: ${esc(err.message)}</p></div>`; }
}
window.addEventListener("hashchange", render);
$("#refresh").addEventListener("click", () => { render(); foot(); });
render();
foot();
