"""``ris-mem``: command-line interface of the Memory and Task Progress Agent."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ris.common.paths import repo_root
from ris.memory.ledger import Ledger, LedgerError
from ris.memory.progress import gate_status, next_ready, progress
from ris.memory.projections import write_projections
from ris.memory.session import active_session_id, startup, terminate
from ris.memory.states import TransitionError


def _ledger() -> Ledger:
    return Ledger(repo_root())


def _session(ledger: Ledger, explicit: str | None) -> str:
    sid = explicit or active_session_id(ledger)
    if not sid:
        raise SystemExit("no active session: run `ris-mem session start --agent <name> --plan <text>` first")
    return sid


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def cmd_init(args) -> None:
    ledger = _ledger()
    if args.graph:
        graph = json.loads(Path(args.graph).read_text())
    else:
        from ris.memory.task_graph_v1 import GRAPH as graph
    added = ledger.seed(graph)
    ledger.refresh_readiness()
    write_projections(ledger)
    _print({"added": added, "total_tasks": len(ledger.tasks())})


def cmd_session(args) -> None:
    ledger = _ledger()
    if args.action == "start":
        _print(startup(ledger, agent=args.agent, plan=args.plan or ""))
    else:
        sid = _session(ledger, args.session)
        _print(terminate(ledger, sid, summary=args.summary, next_action=args.next))


def cmd_status(args) -> None:
    ledger = _ledger()
    _print({"progress": progress(ledger, args.profile), "active_session": active_session_id(ledger)})


def cmd_ready(args) -> None:
    ledger = _ledger()
    for t in next_ready(ledger, args.profile):
        print(f"{t['task_id']:8} w={t['weight']:<4g} {t['title']}  [evidence: {', '.join(t['required_evidence'])}]")


def cmd_show(args) -> None:
    ledger = _ledger()
    task = ledger.task(args.task)
    task["evidence_gate"] = [vars(c) for c in ledger.evidence_status(args.task)]
    task["evidence"] = ledger.evidence(args.task)
    _print(task)


def cmd_claim(args) -> None:
    ledger = _ledger()
    _print(ledger.claim(args.task, session_id=_session(ledger, args.session), ttl_s=args.ttl, reason=args.reason or ""))
    write_projections(ledger)


def cmd_transition(args) -> None:
    ledger = _ledger()
    t = ledger.transition(args.task, args.state, session_id=_session(ledger, args.session), reason=args.reason,
                          blocked_reason=args.blocked_reason)
    ledger.refresh_readiness(session_id=_session(ledger, args.session))
    write_projections(ledger)
    _print({"task_id": t["task_id"], "state": t["state"]})


def cmd_evidence(args) -> None:
    ledger = _ledger()
    sid = _session(ledger, args.session)
    if args.mode == "run":
        argv = args.argv
        if not argv:
            raise SystemExit("usage: ris-mem evidence run TASK --kind KIND -- <command ...>")
        result = ledger.record_command(args.task, args.kind, argv, session_id=sid, summary=args.summary or "",
                                       timeout_s=args.timeout)
        print(result["stdout_tail"][-2000:])
        if result["stderr_tail"].strip():
            print(result["stderr_tail"][-1000:], file=sys.stderr)
        _print({k: result[k] for k in ("evidence_id", "path", "exit_code", "duration_s")})
    else:
        eid = ledger.record_file(args.task, args.kind, args.path, session_id=sid, summary=args.summary,
                                 approver=args.approver)
        _print({"evidence_id": eid})
    write_projections(ledger)


def cmd_gate(args) -> None:
    """Evaluate a phase gate and record the result as qualification evidence on the gate task."""
    ledger = _ledger()
    sid = _session(ledger, args.session)
    status = gate_status(ledger, args.phase)
    print(json.dumps(status, indent=2))
    argv = [sys.executable, "-m", "ris.memory.cli", "gate-check", args.phase]
    result = ledger.record_command(f"{args.phase}.G", "qualification", argv, session_id=sid,
                                   summary=f"phase gate {args.phase}: qualifies={status['qualifies']}")
    _print({k: result[k] for k in ("evidence_id", "exit_code")})
    write_projections(ledger)


def cmd_gate_check(args) -> None:
    status = gate_status(_ledger(), args.phase)
    print(json.dumps(status, indent=2))
    raise SystemExit(0 if status["qualifies"] else 1)


def cmd_failure(args) -> None:
    ledger = _ledger()
    sid = _session(ledger, args.session)
    if args.action == "add":
        fid = ledger.record_failure(
            session_id=sid, title=args.title, categories=args.category, task_id=args.task,
            repro_command=args.repro or "", expected=args.expected or "", actual=args.actual or "",
            error_excerpt=Path(args.error_file).read_text()[-4000:] if args.error_file else (args.error or ""),
            root_cause_hypothesis=args.hypothesis or "", attempted=args.attempted or [],
            fallback=args.fallback or "", regression_test=args.regression or "", status=args.status,
        )
        _print({"failure_id": fid})
    else:
        fields = {k: v for k, v in {"status": args.status, "root_cause_hypothesis": args.hypothesis,
                                    "fallback": args.fallback, "regression_test": args.regression}.items() if v}
        if args.attempted:
            fields["attempted"] = args.attempted
        ledger.update_failure(args.failure_id, session_id=sid, **fields)
        _print({"updated": args.failure_id})
    write_projections(ledger)


def cmd_issue(args) -> None:
    ledger = _ledger()
    sid = _session(ledger, args.session)
    if args.action == "add":
        _print({"issue_id": ledger.add_issue(session_id=sid, kind=args.kind, title=args.title,
                                             detail=args.detail or "", task_id=args.task)})
    else:
        ledger.resolve_issue(args.issue_id, session_id=sid, resolution=args.resolution)
        _print({"resolved": args.issue_id})
    write_projections(ledger)


def cmd_decision(args) -> None:
    ledger = _ledger()
    ledger.record_decision(session_id=_session(ledger, args.session), adr_id=args.adr_id, title=args.title,
                           status=args.status, path=args.path, summary=args.summary or "")
    write_projections(ledger)
    _print({"recorded": args.adr_id})


def cmd_fact(args) -> None:
    ledger = _ledger()
    value = json.loads(args.value) if args.json else args.value
    ledger.set_fact(args.key, value, session_id=_session(ledger, args.session), source=args.source or "")
    write_projections(ledger)
    _print({"set": args.key})


def cmd_project(args) -> None:
    ledger = _ledger()
    _print([str(p.relative_to(ledger.root)) for p in write_projections(ledger)])


def cmd_verify(args) -> None:
    report = _ledger().verify()
    _print(report)
    raise SystemExit(0 if report["ok"] else 1)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ris-mem", description="RIS Memory and Task Progress Agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="create the ledger and seed the task graph (idempotent)")
    s.add_argument("--graph", help="task graph JSON (default: bundled task_graph_v1.json)")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("session", help="session startup / termination protocol")
    s.add_argument("action", choices=["start", "end"])
    s.add_argument("--agent", default="coding-agent")
    s.add_argument("--plan")
    s.add_argument("--session")
    s.add_argument("--summary", default="")
    s.add_argument("--next", default="")
    s.set_defaults(fn=cmd_session)

    s = sub.add_parser("status")
    s.add_argument("--profile")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("ready")
    s.add_argument("--profile")
    s.set_defaults(fn=cmd_ready)

    s = sub.add_parser("show")
    s.add_argument("task")
    s.set_defaults(fn=cmd_show)

    s = sub.add_parser("claim")
    s.add_argument("task")
    s.add_argument("--ttl", type=int, default=4 * 3600)
    s.add_argument("--reason")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_claim)

    s = sub.add_parser("transition")
    s.add_argument("task")
    s.add_argument("state")
    s.add_argument("--reason", required=True)
    s.add_argument("--blocked-reason")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_transition)

    s = sub.add_parser("evidence")
    s.add_argument("mode", choices=["run", "file"])
    s.add_argument("task")
    s.add_argument("--kind", required=True)
    s.add_argument("--summary")
    s.add_argument("--path")
    s.add_argument("--approver")
    s.add_argument("--timeout", type=int, default=3600)
    s.add_argument("--session")
    s.set_defaults(fn=cmd_evidence)  # the command to run follows a literal `--`

    s = sub.add_parser("gate")
    s.add_argument("phase")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_gate)

    s = sub.add_parser("gate-check")
    s.add_argument("phase")
    s.set_defaults(fn=cmd_gate_check)

    s = sub.add_parser("failure")
    s.add_argument("action", choices=["add", "update"])
    s.add_argument("failure_id", nargs="?")
    s.add_argument("--title")
    s.add_argument("--category", action="append")
    s.add_argument("--task")
    s.add_argument("--repro")
    s.add_argument("--expected")
    s.add_argument("--actual")
    s.add_argument("--error")
    s.add_argument("--error-file")
    s.add_argument("--hypothesis")
    s.add_argument("--attempted", action="append")
    s.add_argument("--fallback")
    s.add_argument("--regression")
    s.add_argument("--status", default=None)
    s.add_argument("--session")
    s.set_defaults(fn=cmd_failure)

    s = sub.add_parser("issue")
    s.add_argument("action", choices=["add", "resolve"])
    s.add_argument("issue_id", nargs="?")
    s.add_argument("--kind")
    s.add_argument("--title")
    s.add_argument("--detail")
    s.add_argument("--task")
    s.add_argument("--resolution")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_issue)

    s = sub.add_parser("decision")
    s.add_argument("adr_id")
    s.add_argument("--title", required=True)
    s.add_argument("--status", required=True)
    s.add_argument("--path", required=True)
    s.add_argument("--summary")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_decision)

    s = sub.add_parser("fact")
    s.add_argument("key")
    s.add_argument("value")
    s.add_argument("--json", action="store_true")
    s.add_argument("--source")
    s.add_argument("--session")
    s.set_defaults(fn=cmd_fact)

    sub.add_parser("project").set_defaults(fn=cmd_project)
    sub.add_parser("verify").set_defaults(fn=cmd_verify)
    return p


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    args = build_parser().parse_args(argv)
    args.argv = command
    if args.cmd == "failure" and args.action == "add":
        if not args.title or not args.category:
            raise SystemExit("failure add requires --title and at least one --category")
        args.status = args.status or "open"
    try:
        args.fn(args)
    except (LedgerError, TransitionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
