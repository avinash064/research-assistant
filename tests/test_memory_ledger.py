import json
import sys
from datetime import UTC, datetime, timedelta

import pytest

from ris.memory.ledger import Ledger, LedgerError
from ris.memory.progress import gate_status, progress
from ris.memory.projections import write_projections
from ris.memory.session import active_session_id, startup, terminate
from ris.memory.states import TaskState, TransitionError
from ris.memory.task_graph_v1 import GRAPH

PY = sys.executable


def mini_graph():
    def t(tid, deps=(), ev=("test",), profiles=("A", "B", "C"), watch=()):
        return {"task_id": tid, "phase_id": tid.split(".")[0], "title": tid, "depends_on": list(deps),
                "required_evidence": list(ev), "profiles": list(profiles), "watch_paths": list(watch), "weight": 1}

    return {"graph_id": "mini", "tasks": [
        t("P0.01", watch=["watched/*"]),
        t("P0.02", deps=["P0.01"], ev=["report"]),
        t("P0.03", deps=["P0.01"], profiles=["A"]),
        t("P0.G", deps=["P0.01", "P0.02"], ev=["qualification"]),
    ]}


@pytest.fixture
def ledger(tmp_path):
    lg = Ledger(tmp_path)
    lg.seed(mini_graph())
    yield lg
    lg.close()


def run_ok(lg, sid, task="P0.01"):
    return lg.record_command(task, "test", [PY, "-c", "print('ok')"], session_id=sid)


def to_validating(lg, sid, task="P0.01"):
    lg.refresh_readiness(session_id=sid)
    lg.claim(task, session_id=sid)
    lg.transition(task, "IMPLEMENTED", session_id=sid, reason="code written")
    lg.transition(task, "VALIDATING", session_id=sid, reason="running tests")


def test_seed_is_idempotent_and_validates(tmp_path):
    lg = Ledger(tmp_path)
    assert len(lg.seed(mini_graph())) == 4
    assert lg.seed(mini_graph()) == []
    with pytest.raises(LedgerError, match="unknown task"):
        lg.seed({"graph_id": "bad", "tasks": [{"task_id": "X.1", "phase_id": "X", "title": "x", "depends_on": ["nope"]}]})
    cyc = {"graph_id": "cyc", "tasks": [
        {"task_id": "C.1", "phase_id": "C", "title": "a", "depends_on": ["C.2"]},
        {"task_id": "C.2", "phase_id": "C", "title": "b", "depends_on": ["C.1"]}]}
    with pytest.raises(LedgerError, match="cycle"):
        lg.seed(cyc)


def test_real_task_graph_seeds(tmp_path):
    lg = Ledger(tmp_path)
    added = lg.seed(GRAPH)
    assert len(added) == len(GRAPH["tasks"]) > 80
    lg.refresh_readiness()
    assert lg.task("P0.01")["state"] == TaskState.READY
    assert lg.task("P8.01")["state"] == TaskState.DEFERRED
    assert "P0.G" in lg.task("P1.G")["depends_on"]
    # Profile-specific tasks are not gate dependencies but are enforced by gate_status under that profile.
    assert "P0.07" not in lg.task("P0.G")["depends_on"]
    assert "P0.07" in gate_status(lg, "P0", "A")["not_passed"]
    assert "P0.07" not in gate_status(lg, "P0", "C")["not_passed"]


def test_illegal_transition_rejected(ledger):
    with pytest.raises(TransitionError, match="illegal transition"):
        ledger.transition("P0.01", "PASSED", session_id="s", reason="skip ahead")
    with pytest.raises(TransitionError, match="reason"):
        ledger.transition("P0.01", "READY", session_id="s", reason="  ")


def test_passed_requires_successful_fresh_evidence(ledger):
    sid = ledger.start_session("t")
    to_validating(ledger, sid)
    with pytest.raises(TransitionError, match="no evidence"):
        ledger.transition("P0.01", "PASSED", session_id=sid, reason="trust me")
    ledger.record_command("P0.01", "test", [PY, "-c", "raise SystemExit(1)"], session_id=sid)
    with pytest.raises(TransitionError, match="exited 1"):
        ledger.transition("P0.01", "PASSED", session_id=sid, reason="tests ran")
    run_ok(ledger, sid)
    t = ledger.transition("P0.01", "PASSED", session_id=sid, reason="tests pass")
    assert t["state"] == TaskState.PASSED and t["lease_owner"] is None
    # Re-opened task: evidence from the previous epoch no longer counts.
    ledger.transition("P0.01", "REVIEW_REQUIRED", session_id=sid, reason="inputs changed")
    ledger.transition("P0.01", "VALIDATING", session_id=sid, reason="re-validate")
    with pytest.raises(TransitionError, match="current epoch"):
        ledger.transition("P0.01", "PASSED", session_id=sid, reason="old evidence")


def test_dependencies_must_pass_first(ledger):
    sid = ledger.start_session("t")
    with pytest.raises(TransitionError, match="unmet dependencies"):
        ledger.claim("P0.02", session_id=sid)
    assert ledger.task("P0.02")["state"] == TaskState.PENDING


def test_tampered_evidence_is_detected(ledger):
    sid = ledger.start_session("t")
    to_validating(ledger, sid)
    ev = run_ok(ledger, sid)
    with open(ev["path"], "a") as fh:
        fh.write("forged line\n")
    with pytest.raises(TransitionError, match="modified"):
        ledger.transition("P0.01", "PASSED", session_id=sid, reason="tests pass")
    assert not ledger.verify()["ok"]


def test_file_evidence_rules(ledger, tmp_path):
    sid = ledger.start_session("t")
    report = tmp_path / "docs" / "r.md"
    report.parent.mkdir()
    report.write_text("audit")
    with pytest.raises(LedgerError, match="record_command"):
        ledger.record_file("P0.01", "test", report, session_id=sid, summary="fake test")
    with pytest.raises(LedgerError, match="approver"):
        ledger.record_file("P0.01", "approval", report, session_id=sid, summary="ok")
    outside = tmp_path.parent / "outside.md"
    outside.write_text("x")
    with pytest.raises(LedgerError, match="inside the repository"):
        ledger.record_file("P0.01", "report", outside, session_id=sid, summary="x")


def test_leases_and_uncertain_execution(ledger):
    a = ledger.start_session("agent-a")
    b = ledger.start_session("agent-b")
    ledger.refresh_readiness(session_id=a)
    ledger.claim("P0.01", session_id=a, ttl_s=3600)
    with pytest.raises(TransitionError, match="leased by"):
        ledger.transition("P0.01", "IMPLEMENTED", session_id=b, reason="steal")
    with pytest.raises(TransitionError, match="leased by"):
        ledger.claim("P0.01", session_id=b)
    later = datetime.now(UTC) + timedelta(hours=2)
    assert ledger.reconcile_leases(session_id=b, now=later) == ["P0.01"]
    t = ledger.task("P0.01")
    assert t["state"] == TaskState.REVIEW_REQUIRED and t["execution_uncertain"]
    ledger.claim("P0.01", session_id=b)  # new owner after reconciliation
    assert not ledger.task("P0.01")["execution_uncertain"]


def test_drift_reopens_passed_task(ledger, tmp_path):
    (tmp_path / "watched").mkdir()
    f = tmp_path / "watched" / "mod.py"
    f.write_text("x = 1\n")
    sid = ledger.start_session("t")
    to_validating(ledger, sid)
    run_ok(ledger, sid)
    ledger.transition("P0.01", "PASSED", session_id=sid, reason="ok")
    assert ledger.detect_drift(session_id=sid) == []
    f.write_text("x = 2\n")
    assert ledger.detect_drift(session_id=sid) == ["P0.01"]
    assert ledger.task("P0.01")["state"] == TaskState.REVIEW_REQUIRED


def test_jsonl_mirror_repairs_after_crash(ledger):
    sid = ledger.start_session("t")
    ledger.refresh_readiness(session_id=sid)
    lines = ledger.jsonl_path.read_text().splitlines()
    # Simulate a crash after the SQLite commit but before the mirror append.
    ledger.jsonl_path.write_text("\n".join(lines[:-2]) + "\n")
    with ledger._tx() as c:
        c.execute("UPDATE meta SET value=? WHERE key='jsonl_seq'", (str(json.loads(lines[-3])["seq"]),))
    assert not ledger.verify()["ok"]
    assert ledger.flush_jsonl() == 2
    assert ledger.verify()["ok"]


def test_secrets_are_redacted(ledger, monkeypatch):
    monkeypatch.setenv("FAKE_SERVICE_API_KEY", "supersecretvalue123")
    sid = ledger.start_session("t")
    ev = ledger.record_command(
        "P0.01", "test",
        [PY, "-c", "import os; print(os.environ['FAKE_SERVICE_API_KEY']); print('token=abcdef123456')"],
        session_id=sid, summary="leak check AIza" + "A" * 35,
    )
    text = open(ev["path"]).read()
    assert "supersecretvalue123" not in text and "abcdef123456" not in text
    assert "AIza" + "A" * 35 not in ledger.jsonl_path.read_text()


def test_progress_is_weighted_and_profile_aware(ledger):
    sid = ledger.start_session("t")
    to_validating(ledger, sid)
    run_ok(ledger, sid)
    ledger.transition("P0.01", "PASSED", session_id=sid, reason="ok")
    pc = progress(ledger, "C")
    pa = progress(ledger, "A")
    assert pc["verification_completion_pct"] == pytest.approx(100 / 3, abs=0.1)  # P0.01 of {01, 02, G}
    assert pa["verification_completion_pct"] == pytest.approx(25.0)               # P0.03 applies to A
    assert pc["production_ready"] is False


def test_session_protocol_writes_resumable_state(ledger):
    report = startup(ledger, agent="tester", plan="do P0.01")
    sid = report["session_id"]
    assert active_session_id(ledger) == sid
    assert report["integrity"]["ok"]
    out = terminate(ledger, sid, summary="did things", next_action="P0.02 audit")
    assert out["integrity"]["ok"]
    handoff = (ledger.agent_dir / "HANDOFF.md").read_text()
    assert "P0.02 audit" in handoff
    state = json.loads((ledger.agent_dir / "CURRENT_STATE.json").read_text())
    assert state["last_session"]["session_id"] == sid
    assert active_session_id(ledger) is None
    # A session that never terminates is marked abandoned at the next startup.
    s2 = startup(ledger, agent="crashy", plan="x")["session_id"]
    s3 = startup(ledger, agent="next", plan="y")
    assert s2 in s3["abandoned_sessions"]


def test_projections_are_generated(ledger):
    paths = write_projections(ledger)
    names = {p.name for p in paths}
    assert {"CURRENT_STATE.json", "TASK_GRAPH.json", "PROGRESS.md", "BLOCKERS.md", "KNOWN_ISSUES.md",
            "FAILED_APPROACHES.md", "MEMORY.md", "HANDOFF.md"} <= names
    graph = json.loads((ledger.agent_dir / "TASK_GRAPH.json").read_text())
    assert {"from": "P0.01", "to": "P0.02"} in graph["edges"]


def test_superseded_file_evidence_may_change_but_decisive_evidence_may_not(ledger, tmp_path):
    sid = ledger.start_session("t")
    to_validating(ledger, sid)
    run_ok(ledger, sid)
    ledger.transition("P0.01", "PASSED", session_id=sid, reason="tests pass")
    report = tmp_path / "docs" / "index.md"
    report.parent.mkdir()
    report.write_text("v1")
    to_validating(ledger, sid, task="P0.02")
    old = ledger.record_file("P0.02", "report", report, session_id=sid, summary="index v1")
    ledger.transition("P0.02", "PASSED", session_id=sid, reason="report recorded")
    report.write_text("v2")  # the decisive report changed under a PASSED task: strict failure
    assert not ledger.verify()["ok"]
    ledger.transition("P0.02", "REVIEW_REQUIRED", session_id=sid, reason="index changed")
    v = ledger.verify()  # v1 record is now superseded: reported, not an integrity failure
    assert v["ok"] and any(old in s for s in v["superseded_file_evidence_changed"])
    ledger.transition("P0.02", "VALIDATING", session_id=sid, reason="re-record")
    ledger.record_file("P0.02", "report", report, session_id=sid, summary="index v2")
    ledger.transition("P0.02", "PASSED", session_id=sid, reason="re-recorded")
    assert ledger.verify()["ok"]
    log = ledger.evidence("P0.01")[0]  # command logs stay strictly immutable, superseded or not
    with open(tmp_path / log["path"], "a") as fh:
        fh.write("forged\n")
    assert not ledger.verify()["ok"]
