"""N02 paper-to-model discovery (P3.11). Metadata only: no weights are downloaded and nothing is executed.

For each development-set paper this finds the official source repository, Hugging Face model repositories, their
architecture configurations, checkpoints, ONNX or other artifacts, revisions and licenses, and classifies every
artifact with the reason.

Evidence for the official repository, strongest first:

1. ``paper_text``: a code link in the PDF with a code cue nearby ("code", "pretrained", "released", …), with page
   and quote.
2. ``project_page``: a project page linked from the paper with a code cue, and the GitHub link found on that page.
3. ``hf_papers+affiliation``: the Hugging Face paper record names a repository whose owner matches an affiliation
   printed on page 1 of the paper. A Hugging Face paper link alone is never enough (for DINO it names a third-party
   reimplementation).

Classification of model repositories:

* ``official``: linked from the official repository README, or owned by the official repository's owner.
* ``author_affiliated``: the Hugging Face organisation matches an affiliation on page 1. Conversion provenance is
  recorded separately (a model card may state that the Hugging Face team ported it).
* ``third_party``: everything else.

Every API response is stored in the content-addressed artifact store; records carry the snapshot hashes.
Fetched README, HTML and model-card text is untrusted data: it is scanned for links and fixed phrases only.

Run: python -m ris.modelarch.discovery  (writes docs/qualification/model-artifacts-v1.json)
"""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path
from typing import Callable

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root
from ris.extraction.pdf_native import page_texts
from ris.sources.http import FetchError, PoliteClient

SCHEMA_VERSION = "ris.model-artifacts/1"
HF = "https://huggingface.co"
LINK = re.compile(r"(?:https?://\s?)?(?:www\.)?(?:github\.com|huggingface\.co|[\w-]+\.github\.io)/[\w./%#~+-]*", re.I)
GH_REPO = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)", re.I)
HF_MODEL = re.compile(r"huggingface\.co/(?!spaces/|datasets/|papers/|docs/|blog/)([\w.-]+)/([\w.-]+)", re.I)
CODE_CUE = re.compile(r"\b(code|codes|implementation|pretrained|pre-trained|available|released|project page)\b", re.I)
WEIGHT_EXT = (".pth", ".pt", ".pt2", ".onnx", ".safetensors", ".ckpt", ".bin", ".tflite", ".engine", ".pdparams")
WEIGHT_HOSTS = ("dl.fbaipublicfiles.com", "drive.google.com", "pan.baidu.com", "/releases/download/")
PERMISSIVE = {"apache-2.0", "mit", "bsd-2-clause", "bsd-3-clause", "bsd", "cc-by-4.0", "cc0-1.0", "unlicense"}
PORT_PHRASE = re.compile(r"did not write a model card for this model", re.I)
CONFIG_KEYS = ("model_type", "architectures", "d_model", "hidden_size", "encoder_layers", "decoder_layers",
               "num_queries", "backbone", "use_timm_backbone", "backbone_config", "num_labels", "two_stage",
               "with_box_refine", "num_feature_levels", "auto_map", "torch_dtype", "transformers_version")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _flatten(text: str) -> str:
    text = re.sub(r"-\n", "-", text)
    text = re.sub(r"(https?://)\s+", r"\1", text)
    text = re.sub(r"(https?:)\s*//", r"\1//", text)
    return re.sub(r"\s+", " ", text)


# ------------------------------------------------------------------------------------------------ paper evidence
def paper_code_links(pages: list[tuple[int, str]]) -> list[dict]:
    """Links in the paper text. ``code_cue`` marks links with a code cue within 150 characters before them."""
    out, seen = [], set()
    for page, text in pages:
        flat = _flatten(text)
        for m in LINK.finditer(flat):
            url = m.group(0).replace(" ", "").rstrip(".,;:)")
            if not url.startswith("http"):
                url = "https://" + url
            before = flat[max(0, m.start() - 150): m.start()]
            kind = "github" if "github.com/" in url else "huggingface" if "huggingface.co/" in url else "project_page"
            key = (page, url)
            if key in seen:
                continue
            seen.add(key)
            out.append({"url": url, "kind": kind, "page": page, "code_cue": bool(CODE_CUE.search(before)),
                        "quote": flat[max(0, m.start() - 110): m.end() + 10].strip()})
    return out


def affiliation_match(org: str, first_page: str) -> bool:
    """True if an owner name matches a run of whole words on page 1.

    Exact runs match ("SenseTime" / "SenseTime Research", "Facebook" / "Facebook AI"). An abbreviation may end
    inside a later word only when it spans several words ("PekingU" / "Peking University"); a single-word prefix
    never matches ("Intel" does not match "intelligence").
    """
    o = _norm(org)
    if len(o) < 4:
        return False
    # footnote markers stick to words in PDF text ("1Roboflow,", "Robinson1"): strip edge digits
    words = [w for w in (re.sub(r"^\d+|\d+$", "", _norm(x)) for x in re.split(r"\s+", first_page)) if w]
    for i, w0 in enumerate(words):
        if not o.startswith(w0):
            continue
        run = ""
        for j, w in enumerate(words[i:i + 4]):
            run += w
            if run == o or (j >= 1 and run.startswith(o)):
                return True
            if not o.startswith(run):
                break
    return False


def readme_links(markdown: str) -> dict:
    links = sorted(set(re.findall(r"https?://[^\s<>\"')\]]+", markdown)))
    weights = [u for u in links if u.lower().split("?")[0].endswith(WEIGHT_EXT) or any(h in u for h in WEIGHT_HOSTS)]
    hf = sorted({f"{m.group(1)}/{m.group(2)}".rstrip(".") for u in links for m in [HF_MODEL.search(u)] if m})
    return {"weights": weights[:60], "huggingface_models": hf[:40]}


def redistribution(license_id: str | None) -> str:
    lid = (license_id or "").lower()
    if not lid or lid in ("other", "unknown", "noassertion"):
        return "unknown: check the license before redistributing"
    if lid in PERMISSIVE:
        return "permitted with license notice"
    return f"restricted or non-standard ({license_id}): check before redistributing"


def classify_hf(model_id: str, *, readme_hf: list[str], official_owner: str | None, first_page: str) -> tuple[str, str]:
    org = model_id.split("/")[0]
    if model_id in readme_hf or any(model_id.lower() == r.lower() for r in readme_hf):
        return "official", "linked from the official repository README"
    if official_owner and _norm(org) == _norm(official_owner):
        return "official", f"owned by the official repository owner '{official_owner}'"
    if affiliation_match(org, first_page):
        return "author_affiliated", f"organisation '{org}' matches an affiliation on page 1 of the paper"
    return "third_party", f"organisation '{org}' is not linked from the paper or the official repository"


# ------------------------------------------------------------------------------------------------ network sources
class Sources:
    """GitHub via the authenticated gh CLI, Hugging Face via the polite client. Every response is snapshotted."""

    def __init__(self, store: ArtifactStore, gh: Callable[[str], tuple[int, object]] | None = None,
                 http: PoliteClient | None = None):
        from ris.qualify.vendor_probe import gh_api

        self.store = store
        self.gh_api = gh or gh_api
        self.http = http or PoliteClient(min_interval_s={"huggingface.co": 0.25})
        self.snapshots: list[str] = []

    def _keep(self, data: bytes, uri: str, media: str) -> str:
        ref = self.store.put(data, media_type=media, source_uri=uri)
        self.snapshots.append(ref.sha256)
        return ref.sha256

    def gh(self, path: str) -> tuple[int, object]:
        status, body = self.gh_api(path)
        if status == 200:
            self._keep(json.dumps(body, sort_keys=True).encode(), f"https://api.github.com/{path}", "application/json")
        return status, body

    def get(self, url: str, *, params: dict | None = None, media: str = "application/json") -> bytes | None:
        try:
            r = self.http.get(url, params=params)
        except FetchError as exc:
            if exc.status == 404:
                return None
            raise
        self._keep(r.content, r.url, media)
        return r.content

    def get_json(self, url: str, **kw) -> object | None:
        data = self.get(url, **kw)
        if data is None:
            return None
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            return {"_unparseable": True, "_bytes": len(data)}


# ------------------------------------------------------------------------------------------------ discovery
def official_repository(paper: dict, pages: list[tuple[int, str]], src: Sources) -> dict:
    first = pages[0][1] if pages else ""
    links = paper_code_links(pages)
    hf_paper = src.get_json(f"{HF}/api/papers/{paper['arxiv_id']}") or {}
    hf_repo = hf_paper.get("githubRepo") if isinstance(hf_paper, dict) else None
    candidate, evidence = None, []
    for link in links:
        if link["kind"] == "github" and link["code_cue"]:
            m = GH_REPO.search(link["url"])
            candidate = f"{m.group(1)}/{m.group(2)}".rstrip(".")
            evidence.append({"source": "paper_text", "page": link["page"], "quote": link["quote"]})
            break
    if candidate is None:
        for link in links:
            if link["kind"] == "project_page" and link["code_cue"]:
                html = src.get(link["url"], media="text/html")
                found = [f"{a}/{b}".rstrip(".") for a, b in GH_REPO.findall(html.decode(errors="replace"))] if html else []
                found = [f for f in dict.fromkeys(found) if not f.lower().endswith(".github.io")]
                if found:
                    candidate = found[0]
                    evidence.append({"source": "project_page", "page": link["page"], "quote": link["quote"],
                                     "project_page": link["url"], "github_links_on_page": found[:5],
                                     "snapshot_sha256": src.snapshots[-1]})
                    break
    if candidate is None and hf_repo:
        m = GH_REPO.search(hf_repo)
        if m and affiliation_match(m.group(1), first):
            candidate = f"{m.group(1)}/{m.group(2)}"
            evidence.append({"source": "hf_papers+affiliation", "hf_papers_github": hf_repo,
                             "note": f"owner '{m.group(1)}' matches an affiliation on page 1"})
    rec: dict = {"requested": candidate, "evidence": evidence, "hf_papers_github": hf_repo,
                 "paper_links": [lk for lk in links if lk["code_cue"]][:6]}
    if candidate is None:
        rec["status"] = "not_found"
        return rec
    status, repo = src.gh(f"repos/{candidate}")
    if status != 200 or not isinstance(repo, dict):
        rec["status"] = f"github_error_{status}"
        return rec
    canonical, branch = repo["full_name"], repo["default_branch"]
    _, commit = src.gh(f"repos/{canonical}/commits/{branch}")
    _, releases = src.gh(f"repos/{canonical}/releases?per_page=30")
    _, readme = src.gh(f"repos/{canonical}/readme")
    md = base64.b64decode(readme["content"]).decode(errors="replace") if isinstance(readme, dict) and readme.get(
        "content") else ""
    lic = (repo.get("license") or {}).get("spdx_id")
    hf_norm = GH_REPO.search(hf_repo or "")
    rec.update({
        "status": "verified", "canonical": canonical, "url": repo["html_url"], "renamed": canonical.lower() != candidate.lower(),
        "archived": bool(repo.get("archived")), "default_branch": branch,
        "commit": commit.get("sha") if isinstance(commit, dict) else None,
        "commit_date": ((commit or {}).get("commit") or {}).get("committer", {}).get("date") if isinstance(commit, dict) else None,
        "license_spdx": lic, "redistribution": redistribution(lic), "stars": repo.get("stargazers_count"),
        "hf_papers_agrees": (None if not hf_norm else
                             _norm(f"{hf_norm.group(1)}/{hf_norm.group(2)}") in (_norm(canonical), _norm(candidate))),
        "readme": readme_links(md),
        "release_assets": [{"tag": r.get("tag_name"), "name": a["name"], "size_bytes": a.get("size"),
                            "url": a.get("browser_download_url")}
                           for r in (releases if isinstance(releases, list) else []) for a in r.get("assets", [])
                           if a["name"].lower().endswith(WEIGHT_EXT)][:60],
    })
    return rec


def hf_model(model_id: str, src: Sources) -> dict | None:
    info = src.get_json(f"{HF}/api/models/{model_id}", params={"blobs": "true"})
    if not isinstance(info, dict):
        return None
    sha = info.get("sha")
    files = [{"name": s["rfilename"], "size_bytes": s.get("size"),
              "sha256": (s.get("lfs") or {}).get("sha256")} for s in info.get("siblings", [])]
    names = {f["name"] for f in files}
    config = None
    if "config.json" in names:
        raw = src.get_json(f"{HF}/{model_id}/resolve/{sha}/config.json")
        if isinstance(raw, dict) and raw.get("_unparseable"):
            config = {"_unparseable": True, "_bytes": raw["_bytes"]}
        elif isinstance(raw, dict):
            config = {k: raw[k] for k in CONFIG_KEYS if k in raw}
            if isinstance(config.get("backbone_config"), dict):
                config["backbone_config"] = {k: config["backbone_config"].get(k)
                                             for k in ("model_type", "depths", "layer_type", "out_features")}
    ported_by = None
    if "README.md" in names:
        card = src.get(f"{HF}/{model_id}/resolve/{sha}/README.md", media="text/markdown")
        if card and PORT_PHRASE.search(card.decode(errors="replace")[:20000]):
            ported_by = "Hugging Face team (model card states the releasing team did not write it)"
    card_data = info.get("cardData") or {}
    lic = card_data.get("license") if isinstance(card_data, dict) else None
    weights = [f for f in files if f["name"].lower().endswith(WEIGHT_EXT) and not f["name"].endswith(".onnx")]
    onnx = [f for f in files if f["name"].lower().endswith((".onnx", ".onnx_data", ".onnx.data"))]
    return {"id": model_id, "revision": sha, "last_modified": info.get("lastModified"),
            "library": info.get("library_name"), "pipeline_tag": info.get("pipeline_tag"),
            "downloads": info.get("downloads"), "license": lic, "redistribution": redistribution(lic),
            "config": config, "requires_remote_code": bool(config and config.get("auto_map")),
            "ported_by": ported_by, "files": {"weights": weights, "onnx": onnx, "has_config": "config.json" in names,
                                              "count": len(files)}}


def discover_paper(paper: dict, pages: list[tuple[int, str]], src: Sources, *, max_official: int = 6,
                   max_third_party_onnx: int = 3) -> dict:
    first = pages[0][1] if pages else ""
    repo = official_repository(paper, pages, src)
    owner = repo.get("canonical", "").split("/")[0] if repo.get("canonical") else None
    readme_hf = (repo.get("readme") or {}).get("huggingface_models", [])
    citing = src.get_json(f"{HF}/api/models", params={"filter": f"arxiv:{paper['arxiv_id']}", "sort": "downloads",
                                                      "limit": 40}) or []
    ids = list(dict.fromkeys(readme_hf + [m["id"] for m in citing]))
    classified = {i: classify_hf(i, readme_hf=readme_hf, official_owner=owner, first_page=first) for i in ids}
    chosen = [i for i in ids if classified[i][0] != "third_party"][:max_official]
    onnx_tagged = [m["id"] for m in citing if "onnx" in m.get("tags", []) and classified[m["id"]][0] == "third_party"]
    # third-party ONNX conversions of the chosen models (e.g. transformers.js exports)
    for base in {c.split("/")[1] for c in chosen[:3]}:
        hits = src.get_json(f"{HF}/api/models", params={"search": base, "filter": "onnx", "sort": "downloads",
                                                        "limit": 10}) or []
        onnx_tagged += [h["id"] for h in hits if h["id"] not in classified]
        for h in hits:
            classified.setdefault(h["id"], classify_hf(h["id"], readme_hf=readme_hf, official_owner=owner,
                                                       first_page=first))
    onnx_tagged = list(dict.fromkeys(onnx_tagged))[:max_third_party_onnx]
    models = []
    for mid in chosen + onnx_tagged:
        m = hf_model(mid, src)
        if m:
            m["classification"], m["reason"] = classified[mid]
            models.append(m)
    # Citing a paper is not being the paper's model: relate each repo to the architecture family by model_type.
    family = {(m["config"] or {}).get("model_type") for m in models if m["classification"] != "third_party"} - {None}
    for m in models:
        mt = (m["config"] or {}).get("model_type")
        m["relation"] = ("same_architecture" if mt and mt in family else
                         "different_architecture" if mt else "unknown_architecture")
    onnx = [{"source": "huggingface", "repo": m["id"], "revision": m["revision"], "classification": m["classification"],
             "relation": m["relation"], **f} for m in models for f in m["files"]["onnx"]]
    onnx += [{"source": "github_release", "repo": repo.get("canonical"), "classification": "official", **a}
             for a in repo.get("release_assets", []) if a["name"].lower().endswith(".onnx")]
    onnx += [{"source": "readme_link", "repo": repo.get("canonical"), "classification": "official", "url": u}
             for u in (repo.get("readme") or {}).get("weights", []) if u.lower().split("?")[0].endswith(".onnx")]
    return {"arxiv_id": paper["arxiv_id"], "paper_key": paper["paper_key"], "title": paper["title"],
            "official_repository": repo, "huggingface": models,
            "huggingface_skipped": [{"id": i, "classification": c, "reason": r} for i, (c, r) in classified.items()
                                    if i not in chosen + onnx_tagged][:40],
            "onnx_artifacts": onnx,
            "architecture_family": sorted(family),
            "official_onnx_available": any(o["classification"] == "official" for o in onnx)}


def main() -> None:
    root = repo_root()
    store = ArtifactStore(data_dir() / "artifacts")
    corpus = json.loads((root / "docs/qualification/corpus-v1.json").read_text())
    src = Sources(store)
    papers, problems = [], []
    for p in corpus["development"]:
        pages = [(pt.page, pt.text) for pt in page_texts(store.get(p["pdf"]["sha256"]))]
        rec = discover_paper(p, pages, src)
        if rec["official_repository"].get("status") != "verified":
            problems.append(f"{p['arxiv_id']}: official repository {rec['official_repository'].get('status')}")
        papers.append(rec)
        r = rec["official_repository"]
        print(f"{p['arxiv_id']:11} repo={r.get('canonical')} ({r.get('evidence', [{}])[0].get('source') if r.get('evidence') else '-'}) "
              f"license={r.get('license_spdx')} hf={[(m['id'], m['classification']) for m in rec['huggingface']]} "
              f"onnx={len(rec['onnx_artifacts'])}")
    out = {"schema_version": SCHEMA_VERSION, "generated_utc": utc_now(), "papers": papers, "problems": problems,
           "method": "metadata only; no weights downloaded; nothing executed; see ris.modelarch.discovery",
           "snapshots": len(src.snapshots)}
    atomic_write_json(root / "docs/qualification/model-artifacts-v1.json", out)
    print(json.dumps({"papers": len(papers), "snapshots": len(src.snapshots), "problems": problems}))
    sys.exit(0 if not problems else 1)


if __name__ == "__main__":
    main()
