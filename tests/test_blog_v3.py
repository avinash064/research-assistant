"""PB02-PB11: summary levels, Blog V3, context selection, tables, maths, Plan A checks, revision history. No network."""
from __future__ import annotations

import io
import tarfile

import pytest

from ris.online import blog_v3, context, plan_a, render, representation, tables
from ris.online import sections as sec

TEX = rb"""\documentclass{article}\begin{document}
\begin{abstract}Adapting large vision transformers is costly. We propose Bypass, a convolutional adapter module.
\end{abstract}
\section{Introduction} However, full fine-tuning is expensive and stores a model per task in every deployment.
In this paper, we propose Bypass, a convolutional bypass module that adapts a frozen transformer backbone.
See Figure~\ref{fig:arch} for the architecture of the proposed bypass module and its placement.
\section{Method} Given an input $\mathbf{X} \in \mathbb{R}^{N \times d}$ we apply two projections.
The weights are $\mathbf{W}_{1} \in \mathbb{R}^{d \times D}$ and $\mathbf{W}_{2} \in \mathbb{R}^{D \times d}$.
\begin{equation}\textit{MLP}(\mathbf{X}) = \textit{GELU}(\mathbf{X}\mathbf{W}_{1})\mathbf{W}_{2}\end{equation}
where $D$ denotes the hidden width of the bypass module and $d$ is the embedding size.
\begin{figure}\includegraphics{arch.png}\caption{Overview of the proposed bypass architecture.}\label{fig:arch}\end{figure}
\section{Experiments} We train with AdamW, a learning rate of 0.001 and a batch size of 64 on 8 GPUs.
Bypass improves accuracy by 2.1 points on VTAB-1K over full fine-tuning in our experiments.
\begin{table}\caption{Results on VTAB-1K (ViT-B/16).}\label{tab:main}
\begin{tabular}{lcc}\toprule Method & \# param (M) & Cifar100 \\ \midrule
Full & 85.8 & 68.9 \\ Bypass & \textbf{0.33} & 72.3 \\ \bottomrule\end{tabular}\end{table}
\section{Conclusion} A limitation is that we do not handle detection backbones yet. We leave dense tasks to future work.
\end{document}"""


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture(scope="module")
def parsed():
    full = sec.from_latex_full(_tar({"main.tex": TEX, "main.bbl": rb"\bibitem{a} A. \bibitem{b} B."}))
    return sec.Parsed("arxiv:2401.00001", "v1", "latex", "c" * 64, True, None, full["sections"], full["equations"],
                      full["figures"], [], full["tables"], full["bibliography"], ["cs.CV"])


@pytest.fixture(scope="module")
def rep(parsed):
    r = representation.build(parsed, title="Bypass")
    r["math_rendered"] = render.prepare_math(r)
    return r


def test_tables_give_author_reported_observations_with_unknowns_kept(parsed):
    assert parsed.bibliography == 2 and len(parsed.tables) == 1
    obs = tables.observations(parsed.tables, paper_id="arxiv:2401.00001", revision="v1")
    by = {(o["model_variant"], o["column"]): o for o in obs}
    assert by[("Bypass", "Cifar100")]["value"] == "72.3" and by[("Full", "# param (M)")]["value"] == "85.8"
    o = by[("Bypass", "Cifar100")]
    assert o["status"] == "author_reported" and o["reproduced"] is False
    assert o["dataset"] == "Cifar100"                       # the column names its own dataset
    assert by[("Full", "# param (M)")]["dataset"] == "VTAB-1K"  # otherwise the caption does
    assert {"training", "hardware", "precision"} <= set(o["missing"]) and o["conditions"].startswith("Results on")


def test_representation_reads_variables_dimensions_figures_and_type(rep):
    eq = rep["math"][0]
    assert {v["symbol"]: v["meaning"] for v in eq["variables"]}["D"].startswith("hidden width")
    assert ("\\mathbf{W}_{1}", "d \\times D") in {(d["symbol"], d["shape"]) for d in eq["dimensions"]}
    fig = rep["figures_v3"][0]
    assert fig["kind"] == "architecture" and fig["mentions"] and "Figure 1" in fig["mentions"][0]
    assert rep["paper_type"] == "ai" and rep["proposes_architecture"] is True
    assert all(s["sha256"] for s in rep["sections"]) and all(c["id"].startswith("claim-") for c in rep["claims"])


def test_dimension_check_and_mathml(rep):
    e = rep["math_rendered"][0]
    assert e["rendered"] and e["mathml"].startswith("<math")
    assert e["dimension_check"]["status"] == "consistent" and e["dimension_check"]["products_checked"] == 2
    bad = render.check_dimensions({"latex": r"Y = \mathbf{A}\mathbf{B}",
                                   "dimensions": [{"symbol": r"\mathbf{A}", "shape": r"n \times k"},
                                                  {"symbol": r"\mathbf{B}", "shape": r"m \times n"}]})
    assert bad["status"] == "inconsistent"
    assert render.check_dimensions({"latex": "y = f(x)"})["status"] == "not_checkable"


def test_context_takes_whole_sections_or_says_why_and_keeps_table_conditions(parsed, rep):
    cx = context.select(parsed, "explain", rep=rep)
    assert [i["kind"] for i in cx.included] == ["abstract", "introduction", "method"] and cx.counter == "estimated"
    tight = context.select(parsed, "explain", rep=rep, budget=60)
    assert tight.omitted and all(o["reason"] == "budget" for o in tight.omitted)   # omitted, never cut
    res = context.select(parsed, "results", rep=rep)
    assert "[table 1] Results on VTAB-1K" in res.text and "Bypass | Cifar100 = 72.3" in res.text


def test_summary_levels_differ_in_depth_and_blog_sections_are_conditional(rep):
    levels = blog_v3.summaries(rep, {})
    assert [len(levels[k]["blocks"]) for k in ("s1", "s2", "s3")] == [3, 7, 11]
    blog = blog_v3.blog(rep, {}, figures=[], related=[], license_info={"name": "CC0", "publication_allowed": True})
    assert len(blog["blocks"]) == 19 and blog["generator"] == "plan-c-structured"
    by = {b["id"]: b for b in blog["blocks"]}
    assert by["math_steps"]["status"] == "needs_plan_a"           # Plan C never pretends to explain
    assert by["netron"]["status"] == "not_applicable" and "never draws a graph" in by["netron"]["reason"]
    assert all(b["reason"] for b in blog["blocks"] if b["status"] != "available")
    assert by["results"]["observations"] and by["method"]["sources"] and by["method"]["source_sha256"][0]
    physics = {**rep, "paper_type": "other_science", "proposes_architecture": False}
    pb = {b["id"]: b for b in blog_v3.blog(physics, {}, figures=[], related=[], license_info={})["blocks"]}
    assert "does not propose a neural architecture" in pb["reconstructed"]["reason"]
    assert pb["arch_figures"]["heading"] == "Original methodology figures"


def test_plan_a_keeps_only_numbers_found_in_its_input():
    content, removed = plan_a.check({"results": "Accuracy rose to 72.3 on VTAB-1K. It reached 99.9 elsewhere.",
                                     "steps": ["Uses 0.33M parameters.", "Costs 12.5 GFLOPs."]},
                                    "Bypass | Cifar100 = 72.3 with 0.33 M parameters")
    assert content["results"] == "Accuracy rose to 72.3 on VTAB-1K." and "99.9" in removed
    assert content["steps"] == ["Uses 0.33M parameters."] and "12.5" in removed
    explanation = {"generator": "gemini:test", "units": {"method": {"generator": "gemini:test", "sources": [2],
                                                                    "content": {"steps": ["Step one."]}}}}
    assert blog_v3._ris(explanation, "method", "steps")[0]["status"] == "ris_interpretation"


def test_terminal_failure_does_not_block_a_paper(tmp_path, monkeypatch):
    from ris.online import jobs as J
    from ris.workflow.jobs import Controller

    svc = J.AnalysisService(data=tmp_path)
    ctl = Controller(tmp_path / "jobs.sqlite")
    ctl.register(J.JOB_KIND, lambda ctx: (_ for _ in ()).throw(ValueError("boom")))
    first = ctl.submit(J.JOB_KIND, {"x": 1}, idempotency_key="k", max_attempts=1)
    ctl.run_once([J.JOB_KIND])
    assert ctl.job(first)["state"] == "FAILED"
    assert ctl.submit(J.JOB_KIND, {"x": 1}, idempotency_key="k") == first          # the old behaviour: same failure
    retry = ctl.submit(J.JOB_KIND, {"x": 1}, idempotency_key="k#attempt2")
    assert retry != first and ctl.job(retry)["state"] == "PENDING"
    assert "#attempt" in open(J.__file__).read()                                    # request() uses numbered keys


def test_revision_rule_keeps_identical_source_less_blocks():
    import json as _j

    from ris.online.jobs import AnalysisService

    class Conn:
        def __init__(self, prev):
            self.prev = prev

        def execute(self, *_a):
            return self

        def fetchone(self):
            return self.prev

    old = {"revision": "v1", "blocks": [
        {"id": "netron", "status": "not_applicable", "reason": "r", "source_sha256": []},
        {"id": "method", "author": [{"text": "a"}], "source_sha256": ["h1"]},
        {"id": "results", "author": [{"text": "b"}], "source_sha256": ["h2"]}]}
    new = {"blocks": [_j.loads(_j.dumps(b)) for b in old["blocks"]]}
    new["blocks"][2]["source_sha256"] = ["h3"]
    h = AnalysisService._history(Conn({"artifact_id": "A-1", "content": old}), "arxiv:1", "v2", new, "c")
    assert h["unchanged_blocks"] == ["netron", "method"] and h["regenerated_blocks"] == ["results"]
    assert h["review_required"] is True and h["previous_revision"] == "v1"


def test_readable_keeps_symbols_and_reference_numbers():
    from ris.online.sections import _numbers, readable

    doc = (r"\begin{figure}\caption{A}\label{fig:a}\end{figure}\begin{figure}\caption{B}\label{fig:b}"
           r"\label{tab:inside}\end{figure}\begin{table}\caption{T}\label{tab:t}\end{table}")
    nums = _numbers(doc, [["fig:a"], ["fig:b", "tab:inside"]])
    assert nums == {"fig:a": "1", "fig:b": "2", "tab:inside": "2", "tab:t": "1"}
    t = readable(r"bounds $\alpha$ and $\beta$ in Table~\ref{tab:t}, Figure~\ref{fig:b} and Fig.~\ref{nope}; "
                 r"prototypes $\tau_n$, loss $L_{align\_image}$ at 5\%", nums)
    assert "bounds α and β in Table 1, Figure 2" in t and "Fig." in t
    assert "τ_n" in t and "L_align_image" in t and "5%" in t and "\\" not in t


def test_model_label_names_the_plan():
    from ris.online.blog_v3 import model_label

    local = "local:/Users/x/.cache/huggingface/hub/models--mlx-community--Qwen3.5-4B-4bit/snapshots/0e7f@0e7f"
    assert model_label(local) == "the local model Qwen3.5-4B-4bit (Plan L, run on this Mac)"
    assert model_label("gemini:gemini-3.8-flash") == "gemini:gemini-3.8-flash (Plan A)"
    assert model_label(None) is None


def test_repository_discovery_labels_sources_and_skips_reading_lists(tmp_path, monkeypatch):
    import httpx

    from ris.online import repos

    monkeypatch.setattr(repos, "data_dir", lambda: tmp_path)

    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "huggingface.co" in u:
            return httpx.Response(404, json={})
        if "/search/repositories" in u:
            return httpx.Response(200, json={"total_count": 3, "items": [
                {"full_name": "someone/awesome-detection", "description": "Awesome list"},
                {"full_name": "fan/model-pytorch", "description": "PyTorch reimplementation"},
                {"full_name": "x/paper-weekly", "description": ""}]})
        if "/commits/" in u:
            return httpx.Response(200, json={"sha": "c" * 40, "commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}})
        name = u.split("/repos/")[1]
        return httpx.Response(200, json={"full_name": name, "html_url": f"https://github.com/{name}", "default_branch":
                                         "main", "license": {"spdx_id": "MIT"}, "stargazers_count": 5, "archived": False})
    http = httpx.Client(transport=httpx.MockTransport(handler))
    linked = repos.discover("2401.00001", ["https://github.com/authors/official-code.git"], http=http)
    assert [(r["repository"], r["status"]) for r in linked["repositories"]] == [("authors/official-code", "official")]
    assert linked["searched"]["github_search"].startswith("not needed") and linked["repositories"][0]["commit"] == "c" * 40
    found = repos.discover("2401.00002", [], http=http)
    assert [(r["repository"], r["status"]) for r in found["repositories"]] == [("fan/model-pytorch", "candidate")]

    from ris.online.blog_v3 import _no_repo_reason, _repo_links
    rep = {"repositories": found}
    assert "not confirmed as the authors' code" in _repo_links(rep)[0]["label"]
    empty = {"repositories": {"repositories": [], "searched": {"paper": "0 link(s)", "github_search": "0 README(s) cite arXiv:x"}}}
    assert _no_repo_reason(empty).startswith("No code repository found.")


def test_code_links_tell_the_papers_own_code_from_tools_it_cites():
    from ris.online.sections import code_links

    tex = (r"Our code is available on \href{https://github.com/lab/our-model}{GitHub}. "
           r"We time NMS with TensorRT\footnote{\url{https://github.com/NVIDIA/TensorRT/tree/main/plugin}}. "
           "% Code at https://github.com/lab/hidden-old-link\n"
           r"Weights from \url{https://github.com/other/weights.git}.")
    got = {d["url"].split("github.com/")[1]: d["role"] for d in code_links(tex)}
    assert got == {"lab/our-model": "official", "NVIDIA/TensorRT": "cited", "other/weights": "cited"}


def test_code_labels_before_a_link_mark_the_authors_code():
    from ris.online.sections import code_links

    tex = (r"\metadata[Demo]{\url{https://demo.example}} \metadata[Code]{\url{https://github.com/lab/model2}} "
           r"Repository & \url{https://github.com/lab/model2} \\ We compare with \url{https://github.com/x/baseline}.")
    got = {d["url"].split("github.com/")[1]: d["role"] for d in code_links(tex)}
    assert got == {"lab/model2": "official", "x/baseline": "cited"}


def test_withdrawal_notice_falls_back_to_the_last_version_with_files():
    from types import SimpleNamespace

    from ris.sources.http import FetchError

    blob = _tar({"main.tex": TEX})

    class Client:
        fetched = []

        def metadata(self, ids, snapshot=False):
            return [SimpleNamespace(latest_version=2, arxiv=SimpleNamespace(base="2606.00001"), primary_category="cs.CL",
                                    categories=[], comment="There's a minor error in Eq. (4)")], None

        def fetch(self, url, media):
            self.fetched.append(url)
            if url.endswith("v2"):
                raise FetchError(f"HTTP 404 for {url}", status=404)
            return blob, "application/x-eprint"

    parsed, _ = sec.parse_arxiv("2606.00001", client=Client(), revision="v2")
    assert parsed.revision == "v1" and Client.fetched[-1].endswith("v1")
    assert "withdrawn" in parsed.flags and any(f.startswith("analysed v1: v2 has no files") for f in parsed.flags)
    assert parsed.sections


def test_a_withdrawn_paper_resolves_to_the_version_before_the_notice(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from ris.online import jobs

    import httpx

    entry = SimpleNamespace(latest_version=3, comment="There's a minor error in Eq. (4)")   # no word "withdrawn"
    monkeypatch.setattr("ris.sources.arxiv.ArxivClient.metadata", lambda self, ids, snapshot=False: ([entry], None))
    no_files = {"v3"}
    monkeypatch.setattr(httpx, "head", lambda url, **k: SimpleNamespace(status_code=404 if url[-2:] in no_files else 200))
    svc = jobs.AnalysisService(data=tmp_path)
    assert svc._fetch_revision("arxiv:2606.00001") == "v2"          # v3 is the withdrawal notice
    no_files.clear()
    assert svc._fetch_revision("arxiv:2606.00001") == "v3"


def test_analysing_the_version_before_a_withdrawal_still_says_withdrawn(monkeypatch):
    from types import SimpleNamespace

    import httpx

    blob = _tar({"main.tex": TEX})

    class Client:
        def metadata(self, ids, snapshot=False):
            return [SimpleNamespace(latest_version=2, arxiv=SimpleNamespace(base="2606.00001"), primary_category="cs.CL",
                                    categories=[], comment="minor error")], None

        def fetch(self, url, media):
            return blob, "application/x-eprint"

    monkeypatch.setattr(httpx, "head", lambda url, **k: SimpleNamespace(status_code=404 if url.endswith("v2") else 200))
    parsed, _ = sec.parse_arxiv("2606.00001", client=Client(), revision="v1")
    assert parsed.revision == "v1" and "withdrawn" in parsed.flags


def test_line_break_spacing_is_not_display_math():
    from ris.modelarch.align import equations

    tex = ("\\author{\\textbf{A. One} \\\\[1.5mm] \\textbf{B. Two}}\n\\begin{document}\n\\maketitle\n"
           "\\section{Method}\nThe loss is\n\\[ L = \\sum_i \\ell_i \\]\nand a row break \\\\[2pt] in text.\n"
           "\\begin{align} a &= b \\\\[3pt] c &= d \\end{align}\n\\end{document}\n")
    eqs = equations({"main.tex": tex}, "x")
    assert sorted(e["latex"] for e in eqs) == sorted(["a &= b \\\\[3pt] c &= d", "L = \\sum_i \\ell_i"])
    assert not any("author" in e["latex"] or "One" in e["latex"] for e in eqs)
