"""Exercise the five local blog articles in Studio with a real browser."""
import os
import time

import pytest

from ris.modelarch.netron_render import PipeCDP, chrome

BASE = os.getenv("RIS_TEST_STUDIO")


@pytest.mark.skipif(not BASE, reason="requires local Studio and detector corpus")
def test_blog_images():
    assert BASE.startswith("http://127.0.0.1:")
    browser = PipeCDP(chrome())

    def wait_for(expr):
        for _ in range(100):
            if browser.eval(expr):
                return
            time.sleep(.1)
        pytest.fail(expr)

    try:
        browser.open(BASE + "/#/blog")
        wait_for("document.querySelectorAll('.paper-cover').length === 5 && "
                 "[...document.querySelectorAll('.paper-cover')].every(i => i.naturalWidth > 0)")
        for aid, count in [("2005.12872", 12), ("2010.04159", 6), ("2203.03605", 8),
                           ("2304.08069", 10), ("2511.09554", 8)]:
            browser.eval(f'location.hash = "#/blog/{aid}"')
            wait_for(f'document.querySelector(".paper-credit a")?.href.includes("{aid}v") && '
                     f'document.querySelectorAll("figure").length === {count} && '
                     '[...document.querySelectorAll("figure img")].every(i => i.naturalWidth > 0)')
            assert browser.eval('''[...document.querySelectorAll("figure")].every(f =>
                f.querySelector("small").textContent.includes("arXiv") &&
                f.querySelector("figcaption").innerText.includes("Authors’ caption") &&
                f.querySelector("a.paper-credit, .paper-credit a").hash.startsWith("#page="))''')
            assert browser.eval('document.querySelectorAll(".fig-edge").length > 0')
            assert browser.eval('document.querySelectorAll(".blog-modes button").length') == 6
            for i in [1, 2, 3, 4, 5, 0]:
                browser.eval(f'document.querySelectorAll(".blog-modes button")[{i}].click()')
                assert browser.eval(f'document.querySelectorAll(".blog-modes button")[{i}].ariaPressed === "true"')
                assert browser.eval('document.querySelectorAll("figure").length') == count
                if i in (0, 1, 2):
                    assert browser.eval('!!document.querySelector(".blog-modes + figure")')
                if i == 5:
                    assert browser.eval('document.querySelector("#sec-3 figure").offsetWidth > 0')
            print(aid, count, "figures, captions, page links and six modes checked")
        browser.eval('document.querySelector("article section details summary").click()')
        wait_for('document.querySelector("article iframe.netron")?.contentDocument?.querySelector(".graph-node") != null')
    finally:
        browser.close()
