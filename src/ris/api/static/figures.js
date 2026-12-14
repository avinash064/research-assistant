// Only local artifacts are embedded. The paper link opens the cited version on demand.
// The Studio runs at "/" on its own and at "/studio/" inside RIS Online: every URL is built from the page's base.
const BASE = new URL(".", location.href.split("#")[0]).pathname;
const at = (p) => BASE + String(p).replace(/^\//, "");

export async function showFigures({ view, api, esc, arg, analyses = [] }) {
  const { papers, label } = await api("/api/figures");
  const local = new Map(papers.map(p => [p.arxiv_id, p]));
  const additions = [];
  for (const p of analyses) {
    if (!p.arxiv_id) continue;
    const original = local.get(p.arxiv_id);
    if (original) {
      original.title = p.title;
      original.paper_id = p.paper_id;
      if (!original.version || "v" + original.version === p.revision) continue;
    }
    if (p.figures.length) additions.push({...p, shared: true,
      key: original ? p.arxiv_id + p.revision : p.arxiv_id});
  }
  const images = p => p.figures.filter(f => f.display).length;
  const available = [...additions.filter(images), ...papers.filter(p => p.figures.length), ...additions.filter(p => !images(p))];
  const key = p => p.key || p.arxiv_id;
  if (!available.length) {
    view.innerHTML = '<p class="empty">No figures have been extracted yet.</p>';
    return;
  }
  const ids = (arg || "").split("/");
  const selected = ids.map(id => available.find(p => key(p) === id)).filter(Boolean).slice(0, 2);
  if (!selected.length) selected.push(available.find(p => p.shared && p.figures.some(f => f.display && f.category === "architecture")) || available[0]);
  const loaded = await Promise.all(selected.map(async p => {
    const id = p.alignment?.model_id;
    const [doc, graph] = await Promise.all([
      p.shared ? { records: p.figures } : api("/api/figures/" + encodeURIComponent(p.arxiv_id)),
      id ? api("/api/architectures/" + encodeURIComponent(id) + "/summary").catch(() => null) : null,
    ]);
    return { p, doc, graph };
  }));
  if (!location.hash.startsWith("#/figures")) return;
  const options = current => available.map(p =>
    `<option value="${esc(key(p))}" ${current === p ? "selected" : ""}>${esc(p.alignment?.model_id || p.title || p.arxiv_id)} · ${images(p)} images${images(p) < p.figures.length ? " · " + (p.figures.length-images(p)) + " captions only" : ""}</option>`).join("");
  const total = available.reduce((n,p) => n + images(p), 0);
  const captions = available.reduce((n,p) => n + p.figures.length, 0) - total;
  view.innerHTML = `<div class="notice" id="fig-count"><b>${available.length} paper editions</b> · ${total} images · ${captions} additional captions without images</div>
    <div class="fig-tools paper-picker">
    <label>Paper <select id="paper-a">${options(selected[0])}</select></label>
    <label>Compare with <select id="paper-b"><option value="">Single paper</option>${options(selected[1])}</select></label>
    </div><div class="fig-grid"></div><p class="muted">${esc(label)}</p>`;
  const left = view.querySelector("#paper-a"), right = view.querySelector("#paper-b");
  left.onchange = right.onchange = () => {
    location.hash = "#/figures/" + left.value + (right.value && right.value !== left.value ? "/" + right.value : "");
    if (right.value === left.value) right.value = "";
  };
  const grid = view.querySelector(".fig-grid");
  for (const { p, doc, graph } of loaded) {
    const col = document.createElement("section");
    col.className = "card fig-col";
    grid.append(col);
    const mid = encodeURIComponent(graph?.model_id || "");
    col.innerHTML = `<h2>${esc(graph?.label || p.title || p.arxiv_id)}</h2>
      <p class="muted">${esc(p.arxiv_id)}${graph ? ` · ${esc(graph.model_id)} · input ${esc(graph.input_shape?.join(" × ") || "unknown")}` : " · " + esc(p.revision)}
      ${p.paper_id ? ` · <a href="/#/blog/${encodeURIComponent(p.paper_id)}">Read analysis</a>` : ""}</p>
      <div class="fig-tools"><button class="btn" aria-label="Previous figure">←</button>
      <select aria-label="Choose figure">${doc.records.map((r,i) =>
        `<option value="${i}">${r.printed_number ? "Fig. " + esc(r.printed_number) : "Item " + (i+1)} · ${esc((r.category || "figure").replaceAll("_"," "))}${r.display ? "" : " · caption only"}</option>`).join("")}</select>
      <button class="btn" aria-label="Next figure">→</button></div>
      <div class="fig-stage"><div class="fig-window"></div><div class="fig-tools">
      <button class="btn" aria-label="Zoom out">−</button><button class="btn">Fit</button>
      <button class="btn" aria-label="Zoom in">+</button><button class="btn">Fullscreen</button></div></div>
      <div class="fig-detail"></div>`;
    const choose = col.querySelector("select"), stage = col.querySelector(".fig-stage");
    const box = col.querySelector(".fig-window");
    const [prev,next,minus,fit,plus,full] = col.querySelectorAll("button");
    let scale, x, y, drag;
    function transform() {
      if (box.firstElementChild) box.firstElementChild.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
    }
    fit.onclick = () => { scale = 1; x = y = 0; transform(); };
    minus.onclick = () => { scale = Math.max(.5, scale / 1.4); transform(); };
    plus.onclick = () => { scale = Math.min(12, scale * 1.4); transform(); };
    full.onclick = () => document.fullscreenElement ? document.exitFullscreen() : stage.requestFullscreen();
    box.onpointerdown = e => {
      drag = [e.clientX - x, e.clientY - y];
      box.setPointerCapture(e.pointerId);
    };
    box.onpointermove = e => {
      if (!drag) return;
      x = e.clientX - drag[0]; y = e.clientY - drag[1]; transform();
    };
    box.onlostpointercapture = () => { drag = null; };
    function draw() {
      const r = doc.records[choose.selectedIndex];
      box.innerHTML = r.display ? `<img draggable="false" alt="${esc(r.caption || r.printed_number)}" src="${p.shared ? "/fig/" + esc(r.display.sha256) : at("/fig/" + esc(r.display.sha256))}">` : "";
      stage.hidden = !r.display;
      fit.click();
      const refs = r.architecture_ir_refs || [];
      const eqs = (graph?.equations || []).filter(e => r.related_equations?.includes(e.id));
      const version = Number(r.paper_version);
      const src = `https://arxiv.org/pdf/${encodeURIComponent(p.arxiv_id)}${version ? "v"+version : ""}${r.page ? "#page=" + Number(r.page) : ""}`;
      col.querySelector(".fig-detail").innerHTML = `
        <p><a href="${src}" target="_blank" rel="noopener noreferrer">${r.page ? "Source page " + esc(r.page) : "Open source PDF"}</a>
        ${(r.original_artifacts || []).map((a,i) => ` · <a href="${at("/fig/" + esc(a.sha256))}?download=1">Original ${i+1}</a>`).join("")}
        ${graph ? ` · <a href="#/arch/${mid}/ir">Graph IR</a> · <a href="#/arch/${mid}/netron">Netron</a>` : ""}</p>
        ${r.display ? "" : '<p class="notice">Caption only. Open the paper to see the original image.</p>'}
        <p class="fig-caption">${esc(r.caption)}</p><p class="muted">${esc(r.attribution)}</p>
        ${refs.map(a => `<p><b>${esc(a.name)}</b> · ${esc(a.state)}<br>“${esc(a.evidence.caption_phrase)}” → <code>${esc(a.modules[0] || a.operators?.[0])}</code></p>`).join("") || (graph ? '<p class="muted">No graph link supported by this caption.</p>' : "")}
        ${eqs.map(e => `<details><summary>Equation ${esc(e.id)}</summary><code>${esc(e.latex)}</code></details>`).join("")}`;
    }
    const linked = doc.records.findIndex(r => r.category === "architecture" && r.architecture_ir_refs?.length);
    choose.selectedIndex = linked >= 0 ? linked : Math.max(0, doc.records.findIndex(r => r.category === "architecture" && r.display));
    choose.onchange = draw;
    const step = delta => { choose.selectedIndex = (choose.selectedIndex + delta + choose.length) % choose.length; draw(); };
    prev.onclick = () => step(-1);
    next.onclick = () => step(1);
    draw();
    if (graph) {
      const node = path => `<span>${esc(path)}</span>`;
      col.insertAdjacentHTML("beforeend", `<details open><summary>Graph flow · ${graph.stages.length} stages</summary>
        ${graph.flow.map(e => `<div class="fig-edge">${node(e.from)} → ${node(e.to)} <small>${esc(e.shape)}</small></div>`).join("") || "No stage edges recorded"}
        </details>`);
    }
  }
  if (loaded.length === 2 && loaded.every(item => item.graph)) {
    const [a,b] = loaded.map(({graph}) => new Set(graph.stages.map(s => s.class).filter(Boolean)));
    const groups = [["Shared", [...a].filter(c => b.has(c))], ["Added", [...b].filter(c => !a.has(c))],
                    ["Removed", [...a].filter(c => !b.has(c))]];
    grid.insertAdjacentHTML("beforebegin", `<div class="card fig-diff"><strong>Stage classes · left to right</strong>
      <p class="muted">Exact exported class names. Different implementations can serve the same role.</p>
      ${groups.map(([title,items]) => `<details><summary>${title} (${items.length})</summary>${items.map(c => `<div><code>${esc(c)}</code></div>`).join("")}</details>`).join("")}</div>`);
  }
}
