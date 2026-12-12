import json
import sys

import pytest

from ris.memory import cli
from ris.memory.ledger import Ledger


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("RIS_REPO_ROOT", str(tmp_path))
    graph = {"graph_id": "cli", "tasks": [
        {"task_id": "P0.01", "phase_id": "P0", "title": "t", "required_evidence": ["test"]}]}
    (tmp_path / "graph.json").write_text(json.dumps(graph))
    cli.main(["init", "--graph", str(tmp_path / "graph.json")])
    cli.main(["session", "start", "--agent", "pytest", "--plan", "cli test"])
    return tmp_path


def test_evidence_run_splits_command_after_double_dash(repo, capsys):
    cli.main(["claim", "P0.01"])
    cli.main(["transition", "P0.01", "IMPLEMENTED", "--reason", "done"])
    cli.main(["transition", "P0.01", "VALIDATING", "--reason", "check"])
    cli.main(["evidence", "run", "P0.01", "--kind", "test", "--summary", "s", "--",
              sys.executable, "-c", "print('--kind not swallowed')"])
    cli.main(["transition", "P0.01", "PASSED", "--reason", "evidence ok"])
    lg = Ledger(repo)
    ev = lg.evidence("P0.01")
    assert len(ev) == 1 and ev[0]["exit_code"] == 0 and "--kind not swallowed" in ev[0]["command"]
    assert lg.task("P0.01")["state"] == "PASSED"


def test_gate_refusal_is_a_clean_error(repo, capsys):
    cli.main(["claim", "P0.01"])
    cli.main(["transition", "P0.01", "IMPLEMENTED", "--reason", "done"])
    cli.main(["transition", "P0.01", "VALIDATING", "--reason", "check"])
    with pytest.raises(SystemExit) as exc:
        cli.main(["transition", "P0.01", "PASSED", "--reason", "no evidence"])
    assert exc.value.code == 2
    assert "evidence gate not satisfied" in capsys.readouterr().err


def test_session_end_writes_handoff(repo):
    cli.main(["session", "end", "--summary", "cli session", "--next", "run P0.02"])
    assert "run P0.02" in (repo / ".agent" / "HANDOFF.md").read_text()
