// Printed figure numbers grouped by the five sections in each local explainer.
// The first architecture figure also serves as the card preview.
const placements = {
  "2005.12872": [[], ["1"], ["2","10","3","6","8"], ["4","5","7","9","11","12"], []],
  "2010.04159": [[], ["1"], ["2","4","6"], ["3","5"], []],
  "2203.03605": [[], [], ["2","3","5","6"], ["1","4","7","8"], []],
  "2304.08069": [["2"], ["3"], ["4","5","6"], ["1","A","B","C"], ["D"]],
  "2511.09554": [[], ["1"], ["2","3"], ["4","5","6","7","8"], []],
};
const digest = s => /^[a-f0-9]{64}$/.test(s);

// The Studio runs at "/" on its own and at "/studio/" inside RIS Online: every URL is built from the page's base.
const BASE = new URL(".", location.href.split("#")[0]).pathname;
const at = (p) => BASE + String(p).replace(/^\//, "");

export function cover(index, paper, esc) {
  const doc = index?.papers.find(d => d.arxiv_id === paper.arxiv_id);
  const preferred = placements[paper.arxiv_id]?.[2]?.[0];
  const candidates = doc?.figures.filter(r => r.category === "architecture" && digest(r.display)) || [];
  const record = candidates.find(r => r.printed_number === preferred) || candidates[0];
  if (!record) return "";
  return `<img class="paper-cover" src="${at("/fig/" + record.display)}" alt="${esc(paper.title)} · Figure ${esc(record.printed_number)}">`;
}

export async function illustrate({ view, p, api, esc, netronUrl }) {
  const article = view.querySelector(".article");
  const aid = encodeURIComponent(p.arxiv_id);
  const doc = await api("/api/figures/" + aid).catch(() => null);
  const records = doc?.records.filter(r => String(r.paper_version) === String(p.version) && digest(r.display?.sha256));
  if (!records?.length || !article.isConnected) return;

  const mid = doc.alignment?.model_id;
  const model = encodeURIComponent(mid);
  const [graph, registry] = mid ? await Promise.all([
    api("/api/architectures/" + model + "/summary").catch(() => null),
    api("/api/architectures").catch(() => null),
  ]) : [];
  if (!article.isConnected) return;
  const sections = [...article.querySelectorAll("section[id]")];
  const toc = view.querySelector(".toc");
  const layout = placements[p.arxiv_id];
  const figures = document.createElement("section");
  figures.innerHTML = "<h2>Original figures</h2>";
  const byNumber = new Map(records.map(r => [String(r.printed_number), r]));
  const ordered = [...new Set([...(layout || []).flat(), ...byNumber.keys()])];
  let primary;
  for (const number of ordered) {
    const r = byNumber.get(number);
    if (!r) continue;
    const idx = layout?.findIndex(group => group.includes(number));
    const section = article.querySelector("#sec-" + idx) || figures;
    const img = at("/fig/" + r.display.sha256);
    const source = `https://arxiv.org/pdf/${aid}v${Number(p.version)}#page=${Number(r.page) || 1}`;
    const fig = document.createElement("figure");
    fig.className = "paper-figure";
    fig.innerHTML = `<a href="${img}" target="_blank" rel="noopener" title="Open full-size image">
      <img src="${img}" width="${Number(r.display.width_px)}" height="${Number(r.display.height_px)}"
           alt="${esc(r.caption || "Figure " + number)}"></a>
      <figcaption><div class="paper-credit">Authors’ caption · Figure ${esc(number)}
        · <a href="${source}" target="_blank" rel="noopener noreferrer">Page ${esc(r.page)} ↗</a></div>
        ${esc(r.caption)}<small>${esc(r.attribution)}</small></figcaption>`;
    section.append(fig);
    if (r.category === "architecture" && (!primary || number === layout?.[2]?.[0])) primary = fig;
  }
  const footer = article.querySelector("footer");
  if (figures.querySelector("figure")) footer.before(figures);
  primary ||= article.querySelector("figure");
  const marker = document.createElement("button");
  marker.className = "btn";
  marker.textContent = "View architecture figure ↑";
  marker.onclick = () => primary.scrollIntoView({ block: "start", behavior: "smooth" });
  primary.before(marker);
  const intro = article.querySelector(".tldr");
  const extras = document.createElement("section");
  const art = registry?.models.find(m => m.id === mid)?.artifacts?.find(a => a.graph && a.name.endsWith(".onnx"));
  if (graph) {
    extras.innerHTML = `<h2>Exported architecture</h2><p>${esc(graph.label)} · Input ${esc(graph.input_shape?.join(" × "))}</p>
      ${graph.flow.map(e => `<div class="fig-edge"><span>${esc(e.from)}</span> → <span>${esc(e.to)}</span> ${esc(e.shape)}</div>`).join("")}
      <a href="#/arch/${model}/ir">Explore graph</a> · <a href="#/figures/${aid}">All figures</a>
      ${art ? '<details><summary>Inspect in Netron</summary></details>' : ""}`;
    if (art) {
      const details = extras.querySelector("details");
      details.ontoggle = () => {
        if (details.open && !details.querySelector("iframe"))
          details.insertAdjacentHTML("beforeend", `<iframe class="viewer netron" title="Netron" src="${esc(netronUrl(art))}"></iframe>`);
      };
    }
  }
  const maths = document.createElement("section");
  const equations = graph?.equations || [];
  maths.innerHTML = "<h2>Paper equations</h2>" + equations.map(e =>
    `<details><summary>${esc(e.id)}</summary><pre>${esc(e.latex)}</pre></details>`).join("");
  if (!equations.length) maths.innerHTML += "<p>No equations were extracted for this paper.</p>";
  const method = article.querySelector("#sec-2") || intro;
  method.after(extras, maths);
  const modes = document.createElement("div");
  modes.className = "tabs blog-modes";
  modes.setAttribute("aria-label", "Reading mode");
  intro.before(modes);
  const groups = {
    Full: null, Quick: ["sec-numbers","sec-who"], "Visual architecture": ["sec-1","sec-2"],
    Maths: ["sec-2","sec-glossary"], Implementation: ["sec-2","sec-limits"],
    Experiments: ["sec-3","sec-4","sec-numbers","sec-limits"],
  };
  function select(name) {
    const group = groups[name];
    const visual = name === "Visual architecture";
    marker.hidden = name !== "Full";
    if (visual || name === "Quick" || name === "Full") modes.after(primary);
    else marker.after(primary);
    for (const section of sections) section.hidden = !!group && !group.includes(section.id);
    for (const a of toc.querySelectorAll("[data-scroll]")) a.hidden = document.getElementById(a.dataset.scroll).hidden;
    intro.hidden = !["Full","Quick"].includes(name);
    extras.hidden = !graph || !["Full","Visual architecture","Implementation"].includes(name);
    maths.hidden = name !== "Maths" && (name !== "Full" || !equations.length);
    figures.hidden = !!group;
    for (const button of modes.children) {
      button.classList.toggle("active", button.textContent === name);
      button.setAttribute("aria-pressed", String(button.textContent === name));
    }
  }
  for (const name of Object.keys(groups)) {
    const button = document.createElement("button");
    button.textContent = name;
    button.className = "tab";
    button.onclick = () => select(name);
    modes.append(button);
  }
  select("Full");
}
