"""The maturity report's figures are generated from the authoritative records, not typed in."""
from ris.common.paths import repo_root
from ris.memory.ledger import Ledger
from ris.memory.progress import progress
from ris.reports.figures import ledger_figures, render


def test_figures_come_from_the_ledger():
    root = repo_root()
    figs = ledger_figures(root)
    assert figs["progress"] == progress(Ledger.open_readonly(root))      # exactly what ris-mem status reports
    assert figs["tasks"] > 100 and 0 <= figs["passed"] <= figs["tasks"]
    assert all(t.startswith("P") for t, _, _ in figs["v2"])
    md = render(root)
    assert "## Ledger" in md and "| Phase | Passed / tasks |" in md and "V2 tasks:" in md
