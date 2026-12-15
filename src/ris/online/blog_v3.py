"""PB02 and PB04: summary levels S1-S3 and Technical Blog V3, from one canonical representation (Plan C base).

Everything is assembled from the representation of one paper revision: no level re-parses the paper. Blocks keep
three kinds of content apart: ``author`` (the paper's own sentences, equations, figures and table values, located),
``ris`` (an explanation written by a provider under Plan A, with the sections it used; absent in Plan C), and
``structure`` (facts RIS computed, such as runtime-verified tensor shapes from an exported graph). A section with no
supporting evidence is kept, marked ``not_applicable`` or ``needs_plan_a``, with the reason: the reader sees what is
missing and why, and nothing is invented to fill it. Every block lists the section ordinals and section hashes it
drew on, so a new revision can regenerate only the blocks whose sources changed (PB11).
"""
from __future__ import annotations

PIPELINE = "ris.online.blog_v3@6"  # @2: Plan A artifacts only when every unit succeeded; content-equal blocks unchanged
# @3: figures of non-redistributable papers shown on this Mac only (local_image); model named with its plan
# @4: code repositories discovered (paper links, Hugging Face Papers, GitHub search), pinned at a commit
# @5: model graphs built from Hugging Face configurations (ris.modelarch.hf_graph) shown in the Netron section
# @6: Netron's drawing of the trained model (weights loaded, then deleted) linked beside the interactive graph
LEVELS = {"s1": "Quick summary", "s2": "Technical summary", "s3": "Research summary"}
NOTICE_C = ("Built by RIS from the paper's own sentences, equations, figures and tables without a language model "
            "(Plan C). Quotations are the authors' claims, located in the paper; they are not independently verified.")
NOTICE_A = ("Author quotations are located in the paper. Text marked 'RIS explanation' was written by {model} "
            "from the listed sections only; its numbers were checked against them, its reasoning was not reviewed.")


def model_label(gen: str | None) -> str | None:
    """Who wrote the explanations, with its plan: 'local:<path>@rev' is the Plan L model on this Mac."""
    if not gen:
        return None
    import re

    if gen.startswith(("local:", "local-llm:")):
        m = re.search(r"models--[^/]+--([^/@]+)", gen)
        return f"the local model {m.group(1) if m else gen.split(':', 1)[1]} (Plan L, run on this Mac)"
    return f"{gen} (Plan A)"


def _plan_tag(gen: str | None, fallback: str) -> str:
    if not gen:
        return fallback
    return f"plan-l ({gen})" if gen.startswith(("local:", "local-llm:")) else f"plan-a ({gen})"


def _q(items: list[dict], n: int) -> list[dict]:
    return [{"text": i["text"], "section": i.get("section"), "locator": i.get("locator"), "status": i["status"]}
            for i in items[:n]]


def _sources(rep: dict, *groups) -> tuple[list[int], list[str]]:
    shas = {s["ord"]: s.get("sha256") for s in rep.get("sections", [])}
    ords = sorted({i["locator"].get("section_ord") for g in groups for i in g
                   if isinstance(i, dict) and (i.get("locator") or {}).get("section_ord") is not None})
    return ords, [shas.get(o) for o in ords]


def _block(n, bid, heading, rep, *, author=(), ris=(), reason=None, status=None, **extra) -> dict:
    author = list(author)
    ords, shas = _sources(rep, author)
    has = bool(author or ris or any(v for k, v in extra.items() if k in ("equations", "figures", "observations",
                                                                         "papers", "links", "facts")))
    return {"n": n, "id": bid, "heading": heading, "status": status or ("available" if has else "not_applicable"),
            "reason": (reason or "Nothing in the paper's text supports this section.")
            if (status and status != "available") or not has else None,
            "author": author, "ris": list(ris), "sources": ords, "source_sha256": shas, **extra}


def _hf_graph_links(rep: dict) -> list[dict]:
    from urllib.parse import quote

    g = rep.get("hf_graph")
    if not g:
        return []
    url = quote(f"/studio/models/{g['id']}/{g['name']}", safe="")
    links = [{"label": f"{g['repo']} in Netron (Studio): architecture only, random weights", "url": None,
              "studio_path": f"/studio/netron/index.html?url={url}&identifier={quote(g['name'], safe='')}"}]
    tr = g.get("trained_render") or {}
    if tr.get("status") == "rendered":
        links.append({"label": f"Graph drawn by Netron from the trained model (SVG, {tr['svg']['bytes'] / 1e6:.1f} MB; "
                               "the weights and ONNX were deleted after drawing)", "url": None,
                      "studio_path": f"/studio/models/{tr['svg']['id']}/{tr['svg']['name']}"})
    return links


def _hf_graph_facts(rep: dict) -> dict:
    g = rep.get("hf_graph")
    if not g:
        return {}
    return {"Model repository": f"{g['repo']} at commit {g['revision'][:10]}",
            "Built from": g["label"], "Scope": g["note"],
            "Size": f"{g['nodes']} operators, {g['parameters'] / 1e6:.0f}M parameters (weights shown as shapes only)",
            "Inputs": ", ".join(g["inputs"]),
            **({"Trained model": f"{tr['weights']['file']} (sha256 {tr['weights']['sha256'][:12]}), "
                                f"{tr['weights']['loaded']} of {tr['weights']['model_weights']} weights loaded; "
                                f"exported, drawn by Netron ({tr['netron']['nodes_drawn']} nodes), then deleted"}
               if (tr := g.get("trained_render") or {}).get("status") == "rendered" else {})}


def _repos(rep: dict) -> list[dict]:
    disc = rep.get("repositories")
    if disc:
        return disc.get("repositories", [])
    return [{"url": u["url"], "repository": u["url"].split("github.com/")[-1], "source": "linked_in_paper",
             "status": "official"} for u in rep.get("implementation", [])]


def _repo_links(rep: dict) -> list[dict]:
    from ris.online.repos import LABEL

    out = []
    for r in _repos(rep):
        bits = [r["repository"], LABEL.get(r["source"], r["source"])]
        if r.get("commit"):
            bits.append(f"pinned at commit {r['commit'][:10]}")
        if r.get("license"):
            bits.append(f"license {r['license']}")
        out.append({"label": " · ".join(bits) + " (not cloned or run)", "url": r["url"], "status": r.get("status")})
    return out


def _repo_facts(rep: dict) -> dict:
    disc = rep.get("repositories") or {}
    return {f"Searched ({disc.get('checked_utc', '')[:10]})": "; ".join(f"{k.replace('_', ' ')}: {v}"
                                                                         for k, v in disc.get("searched", {}).items())} \
        if disc.get("searched") else {}


def _no_repo_reason(rep: dict) -> str:
    disc = rep.get("repositories") or {}
    if disc.get("searched"):
        return ("No code repository found. " + "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in
                                                         disc["searched"].items()) + ". Nothing is cloned or run.")
    return "The paper links no code repository; nothing is inspected or run without approval."


def _ris(explanation: dict | None, unit: str, key: str) -> list[dict]:
    """Plan A text for one block, kept only with its sources and number check."""
    if not explanation:
        return []
    u = (explanation.get("units") or {}).get(unit) or {}
    val = u.get("content", {}).get(key)
    if not val:
        return []
    texts = val if isinstance(val, list) else [val]
    out = []
    for t in texts:
        text = t if isinstance(t, str) else (t.get("text") or t.get("explanation") or t.get("direction") or "")
        if text:
            out.append({"text": text, "generator": u.get("generator"), "sources": u.get("sources", []),
                        "numbers_unsupported": u.get("numbers_unsupported", []), "status": "ris_interpretation",
                        **({"rationale": t.get("rationale")} if isinstance(t, dict) and t.get("rationale") else {})})
    return out


def _headline_results(rep: dict, n: int) -> list[dict]:
    """Result sentences that name their setting first; the rest after."""
    from ris.online.audit_blogs import CONDITION

    res = rep.get("results", [])
    return sorted(res, key=lambda r: 0 if CONDITION.search(r["text"]) else 1)[:n]


def _main_observations(rep: dict, n: int, *, ablation: bool = False) -> list[dict]:
    obs = [o for o in rep.get("observations", []) if bool(o.get("ablation")) == ablation]
    first_table = min((o["table"] for o in obs), default=None)
    return [o for o in obs if o["table"] == first_table][:n] if not ablation else obs[:n]


def summaries(rep: dict, paper: dict, *, explanation: dict | None = None) -> dict[str, dict]:
    link = f"https://arxiv.org/abs/{rep['paper_id'].split(':', 1)[1]}" if rep["paper_id"].startswith("arxiv:") else None
    gen = (explanation or {}).get("generator")
    base = {"schema": "ris.paper-summary/2", "title": rep["title"], "paper_id": rep["paper_id"],
            "revision": rep["revision"], "link": link, "generator": _plan_tag(gen, "plan-c-extractive"),
            "notice": NOTICE_A.format(model=model_label(gen)) if gen else NOTICE_C, "paper_type": rep.get("paper_type"),
            "authors": paper.get("authors", [])[:8], "published": str(paper.get("published") or "")}
    s1 = [_block(1, "problem", "Research problem", rep, author=_q(rep["problem"], 1),
                 ris=_ris(explanation, "overview", "one_sentence")),
          _block(2, "key_idea", "Key idea", rep, author=_q(rep["contributions"], 1)),
          _block(3, "result", "Headline result", rep, author=_q(_headline_results(rep, 1), 1))]
    s2 = [_block(1, "motivation", "Research motivation", rep, author=_q(rep["problem"], 2),
                 ris=_ris(explanation, "overview", "motivation")),
          _block(2, "formulation", "Problem formulation", rep, author=_q(rep.get("formulation", []), 2),
                 ris=_ris(explanation, "overview", "problem_formulation")),
          _block(3, "contributions", "Contributions", rep, author=_q(rep["contributions"], 4)),
          _block(4, "method", "Methodology", rep, author=_q(rep["methods"], 4),
                 ris=_ris(explanation, "method", "steps")[:3]),
          _block(5, "equations", "Key equations", rep, equations=rep.get("math_rendered", [])[:2]),
          _block(6, "results", "Main results", rep, author=_q(_headline_results(rep, 3), 3),
                 observations=_main_observations(rep, 8)),
          _block(7, "limitations", "Limitations", rep, author=_q(rep["limitations"], 2))]
    s3 = s2[:4] + [
        _block(5, "equations", "Mathematical formulation", rep, equations=rep.get("math_rendered", [])[:6],
               ris=_ris(explanation, "math", "walkthrough")[:4]),
        _block(6, "training", "Training and evaluation setup", rep, author=_q(rep.get("training", []), 4)),
        _block(7, "results", "Experimental results", rep, author=_q(_headline_results(rep, 6), 6),
               observations=_main_observations(rep, 20), ris=_ris(explanation, "results", "results")),
        _block(8, "ablations", "Ablations", rep, author=_q(rep.get("ablations", []), 4),
               observations=_main_observations(rep, 12, ablation=True)),
        _block(9, "related", "Positioning in related work", rep, author=_q(rep.get("related_work", []), 3)),
        _block(10, "limitations", "Limitations and open questions", rep,
               author=_q(rep["limitations"] + rep.get("future_work", []), 6),
               ris=_ris(explanation, "directions", "limitations")),
        _block(11, "evidence", "Evidence base", rep, facts={
            "Sections parsed": len(rep.get("sections", [])), "Equations": len(rep.get("math", [])),
            "Figures": len(rep.get("figures_v3", [])), "Result tables": len(rep.get("tables", [])),
            "Author-reported observations": len(rep.get("observations", [])),
            "Bibliography entries": rep.get("bibliography") or "not included in the source"})]
    out = {}
    for level, blocks in (("s1", s1), ("s2", s2), ("s3", s3)):
        out[level] = {**base, "level": level, "label": LEVELS[level], "blocks": blocks}
    return out


def _arch_model(rep: dict) -> dict | None:
    """The RIS model registry entry exported for this paper, if any (the five detectors today)."""
    import json

    from ris.common.paths import data_dir

    reg = data_dir() / "models" / "registry.json"
    if not reg.is_file() or not rep["paper_id"].startswith("arxiv:"):
        return None
    aid = rep["paper_id"].split(":", 1)[1]
    for mid, m in json.loads(reg.read_text())["models"].items():
        if m.get("arxiv_id") == aid:
            return {"model_id": mid, **{k: m.get(k) for k in ("label", "status", "plan", "ir")},
                    "artifacts": [{k: a.get(k) for k in ("id", "name", "graph")} for a in m.get("artifacts", [])]}
    return None


def blog(rep: dict, paper: dict, *, figures: list[dict], related: list[dict], license_info: dict,
         explanation: dict | None = None) -> dict:
    link = f"https://arxiv.org/abs/{rep['paper_id'].split(':', 1)[1]}" if rep["paper_id"].startswith("arxiv:") else None
    gen = (explanation or {}).get("generator")
    arch = rep.get("proposes_architecture")
    model = _arch_model(rep)
    figs = {str(f.get("number")): f for f in figures if f.get("number")}
    by_caption = {(f.get("caption") or "")[:40]: f for f in figures}
    fig_records = []
    for f in rep.get("figures_v3", []):
        img = figs.get(str(f["order"])) or by_caption.get((f["caption"] or "")[:40]) or {}
        fig_records.append({"order": f["order"], "kind": f["kind"], "caption": f["caption"],
                            "mentions": f["mentions"][:2], "image": img.get("image"),
                            "local_image": img.get("local_image"), "page_url": img.get("page_url"),
                            "attribution": img.get("attribution"), "status": "author_reported"})
    arch_figs = [f for f in fig_records if f["kind"] == "architecture"]
    no_arch = ("The paper does not propose a neural architecture (" + (rep.get("paper_type") or "unknown").replace("_", " ")
               + " paper); RIS does not invent one.")
    code = [r for r in _repos(rep) if r.get("status") in ("official", "listed")]
    no_graph = (("Code was found (" + ", ".join(r["repository"] for r in code) + "), but no model graph has been "
                 "exported from it: exporting runs that code, which needs approval to run it in the sandbox. ")
                if code else "No exported model graph exists for this paper, and no official code was found. ") + \
        "RIS never draws a graph it has not executed."
    lic_note = ("Original figures shown under the paper's license (" + (license_info.get("name") or "") + ")."
                if license_info.get("publication_allowed") else
                "The paper's license (" + (license_info.get("name") or "unknown") + ") does not allow RIS to "
                "redistribute its figures, so they are shown for reading on this Mac only and are never published "
                "or sent to other computers, which see captions, the sentences citing them and page links.")
    complexity_q = _q(rep.get("complexity", []), 4)
    dims = [{"symbol": d["symbol"], "shape": d["shape"], "equation": e["id"]} for e in rep.get("math", [])
            for d in e.get("dimensions", [])]
    blocks = [
        _block(1, "motivation", "Research motivation", rep, author=_q(rep["problem"], 3),
               ris=_ris(explanation, "overview", "motivation")),
        _block(2, "formulation", "Problem formulation", rep, author=_q(rep.get("formulation", []), 4),
               ris=_ris(explanation, "overview", "problem_formulation")),
        _block(3, "contributions", "Key contributions", rep, author=_q(rep["contributions"], 5)),
        _block(4, "method", "Proposed methodology", rep, author=_q(rep["methods"], 6),
               ris=_ris(explanation, "method", "steps")),
        _block(5, "math", "Mathematical foundations", rep, equations=rep.get("math_rendered", []),
               reason="No equations could be read: the source is a PDF or the paper has none in its text."),
        _block(6, "math_steps", "Step-by-step mathematical explanation", rep,
               ris=_ris(explanation, "math", "walkthrough"),
               status=None if _ris(explanation, "math", "walkthrough") else
               ("needs_plan_a" if rep.get("math") else "not_applicable"),
               reason="An explanation of each step needs Plan A (a model writing from the equations and their "
                      "sections). Plan C shows the equations, the authors' variable definitions and stated shapes."
               if rep.get("math") else "The paper has no equations RIS could read."),
        _block(7, "arch_figures", "Original published architecture figures" if arch else
               "Original methodology figures", rep, figures=arch_figs, note=lic_note,
               reason="No figure captioned as an overview, architecture, framework or pipeline was found."),
        _block(8, "figure_reading", "Component-by-component figure interpretation", rep,
               figures=[f for f in fig_records if f["mentions"]][:8], ris=_ris(explanation, "figures", "figures"),
               reason="No figure is cited in the text in a way RIS can follow."),
        _block(9, "reconstructed", "Reconstructed architecture", rep,
               facts={"Model": model["label"], "Status": model["status"], "Graph": "Architecture IR"} if model else {},
               status="available" if model else "not_applicable",
               reason=None if model else (no_graph if arch else no_arch)),
        _block(10, "dimensions", "Tensor dimensions and computational complexity", rep, author=complexity_q,
               facts={f"{d['symbol']} ({d['equation']})": d["shape"] for d in dims},
               reason="The paper states no tensor shapes or complexity RIS could read."),
        _block(11, "netron", "Netron computational graph", rep,
               links=([{"label": f"{a['name']} in Netron (Studio)", "url": None, "studio_path":
                        f"/studio/#/arch/{model['model_id']}"} for a in model["artifacts"] if a.get("graph")] if model
                      else _hf_graph_links(rep)),
               facts={} if model else _hf_graph_facts(rep),
               status="available" if model or rep.get("hf_graph") else "not_applicable",
               reason=None if model or rep.get("hf_graph") else (no_graph if arch else no_arch)),
        _block(12, "code", "Source-code walkthrough", rep, links=_repo_links(rep), facts=_repo_facts(rep),
               status="available" if _repo_links(rep) else "not_applicable", reason=_no_repo_reason(rep)),
        _block(13, "training", "Training and inference methodology", rep,
               author=_q(rep.get("training", []) + rep.get("inference", []), 6),
               reason="No training or inference details found (expected for papers that train no model)."),
        _block(14, "results", "Experimental results", rep, author=_q(_headline_results(rep, 6), 6),
               observations=_main_observations(rep, 24), ris=_ris(explanation, "results", "results"),
               note="Values as printed in the authors' tables, with the table caption as the stated conditions. "
                    "Fields the table does not name are left unstated."),
        _block(15, "ablations", "Ablation analysis", rep, author=_q(rep.get("ablations", []), 5),
               observations=_main_observations(rep, 16, ablation=True), ris=_ris(explanation, "results", "ablations"),
               reason="No ablation section or ablation table was found."),
        _block(16, "limitations", "Limitations", rep, author=_q(rep["limitations"], 4),
               ris=_ris(explanation, "directions", "limitations"),
               reason="The paper states no limitations RIS could find."),
        _block(17, "related", "Related research", rep, author=_q(rep.get("related_work", []), 4), papers=related[:6]),
        _block(18, "directions", "Candidate research directions", rep, author=_q(rep.get("future_work", []), 4),
               ris=_ris(explanation, "directions", "directions"),
               note="Author-stated future work is quoted. Directions marked 'RIS explanation' are proposals by a "
                    "model, not checked for novelty against the literature."),
        _block(19, "references", "Scientific references", rep,
               links=[{"label": "Paper", "url": link}] + [{"label": "Code (linked in the paper)", "url": u["url"]}
                                                          for u in rep.get("implementation", [])[:3]],
               facts={"Bibliography entries in the source": rep.get("bibliography") or "not included"}),
    ]
    return {"schema": "ris.technical-blog/3", "title": rep["title"], "paper_id": rep["paper_id"],
            "revision": rep["revision"], "generator": _plan_tag(gen, "plan-c-structured"),
            "notice": NOTICE_A.format(model=model_label(gen)) if gen else NOTICE_C, "paper_type": rep.get("paper_type"),
            "proposes_architecture": arch, "license": license_info.get("name"), "blocks": blocks,
            "authors": paper.get("authors", [])[:8], "published": str(paper.get("published") or ""),
            "coverage": {"available": sum(b["status"] == "available" for b in blocks),
                         "needs_plan_a": sum(b["status"] == "needs_plan_a" for b in blocks),
                         "not_applicable": sum(b["status"] == "not_applicable" for b in blocks)}}
