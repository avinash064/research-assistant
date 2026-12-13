"""Local corpus checks. Set RIS_TEST_STUDIO to the running loopback Studio URL."""
import hashlib
import os
import time

import pytest

from ris.contracts.models import FigureRecord
from ris.modelarch.netron_render import PipeCDP, chrome

BASE = os.getenv("RIS_TEST_STUDIO")
pytestmark = pytest.mark.skipif(not BASE, reason="requires local detector corpus and Studio")


def test_local_figures():
    import httpx

    assert BASE.startswith("http://127.0.0.1:")
    with httpx.Client(base_url=BASE, trust_env=False) as c:
        papers = c.get("/api/figures").raise_for_status().json()["papers"]
        assert len(papers) == 5
        total = 0
        for paper in papers:
            doc = c.get("/api/figures/" + paper["arxiv_id"]).raise_for_status().json()
            mid = doc["alignment"]["model_id"]
            graph = c.get(f"/api/architectures/{mid}/summary").raise_for_status().json()
            assert graph["stages"] and graph["input_shape"] and graph["flow"]
            for r in doc["records"]:
                FigureRecord.model_validate(r)
                for ref in r["architecture_ir_refs"] or []:
                    assert ref["ir_id"] == graph["ir_id"]
                    assert ref["evidence"]["caption_phrase"] in r["caption"]
                    assert ref["modules"] or ref["operators"]
                for art in [r["display"], *r["original_artifacts"]]:
                    sha = art["sha256"]
                    content = c.get("/fig/" + sha).raise_for_status().content
                    assert hashlib.sha256(content).hexdigest() == sha
                total += 1
        assert total == 44


def test_comparison_browser():
    assert BASE.startswith("http://127.0.0.1:")
    browser = PipeCDP(chrome())
    try:
        browser.open(BASE + "/#/figures/2005.12872/2010.04159")
        for _ in range(100):
            if browser.eval("document.querySelectorAll('.fig-window img').length === 2 && "
                            "[...document.querySelectorAll('.fig-window img')].every(i => i.naturalWidth > 0)"):
                break
            time.sleep(.1)
        else:
            pytest.fail("comparison did not load both figures")
        assert browser.eval("document.querySelectorAll('.fig-diff details').length") == 3
        assert browser.eval("document.querySelectorAll('.fig-edge').length") > 0
        assert browser.eval("document.querySelectorAll('.fig-detail details').length") > 0
        image = "document.querySelector('.fig-window img')"
        before = browser.eval(image + ".src")
        browser.eval("""document.querySelector('[aria-label="Zoom in"]').click()""")
        assert "scale(1.4)" in browser.eval(image + ".style.transform")
        browser.eval("""document.querySelector('[aria-label="Next figure"]').click()""")
        assert browser.eval(image + ".src") != before
        browser.eval("""document.querySelector('[aria-label="Previous figure"]').click()""")
        assert browser.eval(image + ".src") == before
    finally:
        browser.close()
