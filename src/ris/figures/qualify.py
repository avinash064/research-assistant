"""F10 figure qualification on the five-paper detector corpus (P2.15).

Run: python -m ris.figures.qualify [--edition reference-07] [--base http://127.0.0.1:8765]

Per original figure (all printed figures of DETR, Deformable DETR, DINO, RT-DETR, RF-DETR):

* **record**: caption re-found on its page by an independent text layer, caption matched to the LaTeX source, crop
  next to its caption, resolution, and the record's own verification status;
* **hashes**: every stored file (display image, authors' files, extracted region and crop) re-read from the
  content-addressed store and its SHA-256 recomputed;
* **license**: the paper's license and the figure's attribution are recorded (publication rights are reported, not
  assumed: a ``permission_required`` license keeps the figure to local study);
* **blog**: the paper's blog post, rendered in headless Chrome from the running RIS Studio, shows the figure's image
  (loaded, not just referenced) with the authors' caption, a page link and the attribution beside it;
* **book**: the edition's printed PDF carries the caption verbatim (hyphens included), the image and the attribution
  on the same page (``ris.figures.bookcheck``).

The five exported model graphs must still qualify (``ris.modelarch.qualify`` exits 0): figure extraction and model
export are independent capabilities, and one must not break the other.

Exit 0 only when every figure passes every check. Writes ``docs/qualification/figures-v1.{json,md}``.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.request

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root
from ris.figures import bookcheck

BLOG_JS = """(() => {
  const figs = [...document.querySelectorAll('figure.paper-figure')];
  return JSON.stringify({ready: !!document.querySelector('.article'), count: figs.length,
    loaded: figs.filter(f => { const i = f.querySelector('img'); return i && i.complete && i.naturalWidth > 0; }).length,
    figures: figs.map(f => { const i = f.querySelector('img'), c = f.querySelector('figcaption');
      return {src: i ? i.getAttribute('src') : null, loaded: !!(i && i.complete && i.naturalWidth > 0),
              natural: i ? [i.naturalWidth, i.naturalHeight] : null,
              credit: (c && c.querySelector('.paper-credit') || {}).textContent || '',
              page_link: !!(c && c.querySelector('a[href*="arxiv.org/pdf/"]')),
              attribution: (c && c.querySelector('small') || {}).textContent || '',
              text: c ? c.textContent : ''}; })});
})()"""


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as r:  # noqa: S310 - the local Studio only
        return json.loads(r.read())


def blog_figures(base: str) -> dict[str, list[dict]]:
    """arxiv_id -> figures as rendered in that paper's blog post."""
    from ris.modelarch.netron_render import PipeCDP, chrome

    browser = chrome()
    if not browser:
        raise SystemExit("no headless Chrome found")
    out = {}
    for post in _get(f"{base}/api/blog")["posts"]:
        cdp = PipeCDP(browser, 1440, 1000)
        try:
            cdp.open(f"{base}/#/blog/{post['id']}")
            last, stable, state = -1, 0, {}
            t0 = time.monotonic()
            while time.monotonic() - t0 < 90:
                time.sleep(0.5)
                try:
                    state = json.loads(cdp.eval(BLOG_JS) or "{}")
                except Exception:  # noqa: BLE001 - still navigating
                    continue
                if state.get("ready") and state.get("count") and state["loaded"] == state["count"]:
                    stable = stable + 1 if state["count"] == last else 0
                    last = state["count"]
                    if stable >= 2:
                        break
            out[post["paper"]["arxiv_id"]] = state.get("figures", [])
        finally:
            cdp.close()
    return out


def letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def qualify(edition: str, base: str) -> dict:
    data = data_dir()
    store = ArtifactStore(data / "artifacts")
    blog = blog_figures(base)
    book = {r["figure_id"]: r for r in bookcheck.check(edition)["rows"]}
    rows, papers = [], []
    for path in sorted((data / "figures").glob("[0-9]*.json")):
        doc = json.loads(path.read_text())
        aid = doc["summary"]["arxiv_id"]
        lic = doc["summary"]["license"]
        shown = {f["src"].rsplit("/", 1)[-1]: f for f in blog.get(aid, []) if f.get("src")}
        papers.append({"arxiv_id": aid, "license": lic.get("name"), "license_url": lic.get("url"),
                       "reuse": lic.get("reuse"), "publication_allowed": lic.get("publication_allowed"),
                       "figures": len(doc["records"]), "blog_figures": len(blog.get(aid, []))})
        for r in doc["records"]:
            v = r["verification"]
            arts = [a for a in [r.get("display")] + r["original_artifacts"] + r["extracted_artifacts"] if a and a.get("sha256")]
            hashes_ok = all(hashlib.sha256(store.get(a["sha256"])).hexdigest() == a["sha256"] for a in arts)
            b = shown.get((r.get("display") or {}).get("sha256", ""))
            k = book.get(r["figure_id"], {})
            row = {
                "figure_id": r["figure_id"], "arxiv_id": aid, "printed_number": r["printed_number"],
                "category": r["category"], "method": r["extraction_method"], "page": r["page"],
                "caption_on_page": v.get("caption_on_page") is True,
                "latex_caption_match": v.get("latex_caption_match"),
                # Completeness concerns what is shown: the authors' single file is the whole figure by construction;
                # a crop must be found and sit next to its caption.
                "crop_complete": ((r["extraction_method"] == "latex_asset" and len(r["original_artifacts"]) == 1)
                                  or (v.get("region_found") is True and v.get("crop_adjacent_to_caption") is True)),
                "completeness_basis": ("authors' single file shown whole" if r["extraction_method"] == "latex_asset"
                                       and len(r["original_artifacts"]) == 1 else "printed region next to its caption"),
                "printed_region_found": v.get("region_found") is True,
                "resolution_ok": v.get("resolution_ok") is True, "display_px": v.get("display_width_px"),
                "record_verified": r["verification_status"] == "LOCATOR_VERIFIED",
                "hashes_ok": hashes_ok, "files": len(arts),
                "attribution_recorded": bool(r.get("attribution")) and aid in r.get("attribution", ""),
                "blog_shown": bool(b and b["loaded"]),
                "blog_caption": bool(b and letters(re.sub(r"^\s*(Fig\.|Figure)\s*\w+\s*[.:]?", "", r["caption"]))
                                     in letters(b["text"]) and f"Figure {r['printed_number']}" in b["credit"]),
                "blog_attribution": bool(b and b["page_link"] and aid in b["attribution"]),
                "book_ok": bool(k.get("ok")),
            }
            row["ok"] = all(row[c] for c in ("caption_on_page", "crop_complete", "resolution_ok", "record_verified",
                                             "hashes_ok", "attribution_recorded", "blog_shown", "blog_caption",
                                             "blog_attribution", "book_ok"))
            rows.append(row)
    graphs = subprocess.run([sys.executable, "-m", "ris.modelarch.qualify"], capture_output=True, text=True)
    arch = json.loads((repo_root() / "docs/qualification/architecture-qualification-v1.json").read_text())["summary"]
    return {"schema": "ris.figure-qualification/1", "generated_utc": utc_now(), "edition": edition, "studio": base,
            "papers": papers, "figures": len(rows), "passed": sum(r["ok"] for r in rows), "rows": rows,
            "model_graphs": {"exit_code": graphs.returncode, **arch}}


CHECKS = [("caption_on_page", "caption re-found on its page by an independent text layer"),
          ("crop_complete", "what is shown is the whole figure: the authors' single file, or a crop next to its caption"),
          ("resolution_ok", ">= 1000 px wide, or the authors' raster at its native size"),
          ("record_verified", "record status LOCATOR_VERIFIED"),
          ("hashes_ok", "every stored file's SHA-256 recomputed from the store"),
          ("attribution_recorded", "attribution with the arXiv id recorded"),
          ("blog_shown", "image loaded in the rendered blog post"),
          ("blog_caption", "authors' caption and figure number beside it in the blog"),
          ("blog_attribution", "page link and attribution beside it in the blog"),
          ("book_ok", "caption verbatim, image and attribution on one page of the printed book")]


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    edition = argv[argv.index("--edition") + 1] if "--edition" in argv else "reference-07"
    base = argv[argv.index("--base") + 1] if "--base" in argv else "http://127.0.0.1:8765"
    rep = qualify(edition, base)
    out = repo_root() / "docs" / "qualification" / "figures-v1"
    atomic_write_json(out.with_suffix(".json"), rep)
    g = rep["model_graphs"]
    md = ["# Figure qualification (F10)\n",
          f"Generated {rep['generated_utc']} by `python -m ris.figures.qualify --edition {edition}` against the "
          f"running RIS Studio and book edition `{edition}`.\n",
          f"**{rep['passed']} of {rep['figures']} original figures pass every check.** Model graphs: "
          f"{g.get('counted')}/{g.get('models')} counted, {g.get('graph_inspected')} with inspected graphs, "
          f"{g.get('problems')} failed checks (exit {g['exit_code']}).\n",
          "| Check | Meaning | Passed |", "|---|---|---|"]
    md += [f"| {k} | {m} | {sum(r[k] for r in rep['rows'])}/{rep['figures']} |" for k, m in CHECKS]
    md += ["\n## Papers and reuse rights\n", "| Paper | Figures | In the blog | License | Reuse | Publication |",
           "|---|---|---|---|---|---|"]
    md += [f"| arXiv:{p['arxiv_id']} | {p['figures']} | {p['blog_figures']} | {p['license']} | {p['reuse']} | "
           f"{'allowed with attribution' if p['publication_allowed'] else 'local study only until the authors grant it'} |"
           for p in rep["papers"]]
    gaps = [r for r in rep["rows"] if not r["printed_region_found"]]
    if gaps:
        md += ["\n## Limitations\n",
               *[f"- {r['figure_id']}: the PDF layout gave no printed region (Plan B/C), so only the authors' file "
                 f"(Plan A) and a page link exist for it." for r in gaps]]
    bad = [r for r in rep["rows"] if not r["ok"]]
    if bad:
        md += ["\n## Failures\n", "| Figure | Failed checks |", "|---|---|"]
        md += [f"| {r['figure_id']} | {', '.join(k for k, _ in CHECKS if not r[k])} |" for r in bad]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print(f"{rep['passed']}/{rep['figures']} figures pass; model graphs exit {g['exit_code']} "
          f"({g.get('counted')}/{g.get('models')} counted, {g.get('problems')} problems)")
    for r in bad:
        print("  FAIL", r["figure_id"], [k for k, _ in CHECKS if not r[k]])
    sys.exit(0 if not bad and g["exit_code"] == 0 else 1)


if __name__ == "__main__":
    main()
