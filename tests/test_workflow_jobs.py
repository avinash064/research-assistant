from datetime import UTC, datetime, timedelta

import pytest

from ris.sources.http import FetchError
from ris.workflow.jobs import Controller, JobState, RetryableError


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 13, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    ctl = Controller(tmp_path / "wf.sqlite", clock=clock, backoff_base_s=10, lease_s=60,
                     breaker_threshold=2, breaker_cooldown_s=300)
    return ctl, clock, tmp_path


def test_idempotent_submission(env):
    ctl, _, _ = env
    a = ctl.submit("fetch", {"id": "2005.12872"})
    b = ctl.submit("fetch", {"id": "2005.12872"})
    c = ctl.submit("fetch", {"id": "2010.04159"})
    assert a == b != c
    assert ctl.counts() == {"PENDING": 2}


def test_success_records_result_and_events(env):
    ctl, _, _ = env
    ctl.register("echo", lambda ctx: {"got": ctx.payload["x"]})
    jid = ctl.submit("echo", {"x": 1})
    assert ctl.run_until_idle() == 1
    job = ctl.job(jid)
    assert job["state"] == JobState.SUCCEEDED and job["result"] == {"got": 1} and job["attempts"] == 1
    assert [e["to_state"] for e in ctl.events(jid)] == ["PENDING", "RUNNING", "SUCCEEDED"]


def test_retry_with_backoff_then_success(env):
    ctl, clock, _ = env
    calls = []

    def flaky(ctx):
        calls.append(ctx.attempt)
        if ctx.attempt < 3:
            raise FetchError("HTTP 503", status=503, retryable=True)
        return "ok"

    ctl.register("flaky", flaky)
    jid = ctl.submit("flaky", {})
    ctl.run_once()
    assert ctl.job(jid)["state"] == JobState.PENDING
    assert ctl.run_once() is None          # backing off (10 s)
    clock.advance(10)
    ctl.run_once()
    assert ctl.run_once() is None          # second backoff doubles (20 s)
    clock.advance(20)
    ctl.run_once()
    assert ctl.job(jid)["state"] == JobState.SUCCEEDED and calls == [1, 2, 3]


def test_bounded_retries_and_non_retryable(env):
    ctl, clock, _ = env

    def always_transient(ctx):
        raise RetryableError("timeout")

    def broken(ctx):
        raise ValueError("schema violation")

    ctl.register("transient", always_transient)
    ctl.register("broken", broken)
    t = ctl.submit("transient", {}, max_attempts=3)
    b = ctl.submit("broken", {})
    for _ in range(10):
        ctl.run_once()
        clock.advance(3600)
    assert ctl.job(t)["state"] == JobState.FAILED and ctl.job(t)["attempts"] == 3
    assert ctl.job(b)["state"] == JobState.FAILED and ctl.job(b)["attempts"] == 1
    assert "schema violation" in ctl.job(b)["error"]


def test_deadline_exceeded_is_terminal(env):
    ctl, clock, _ = env
    ctl.register("slow", lambda ctx: "never")
    jid = ctl.submit("slow", {}, deadline_s=5)
    clock.advance(6)
    assert ctl.run_once() is None
    assert ctl.job(jid)["state"] == JobState.DEADLINE_EXCEEDED


def test_crash_recovery_resumes_from_checkpoint(env):
    ctl, clock, tmp = env
    processed = []

    def batch(ctx):
        start = (ctx.checkpoint or {}).get("next", 0)
        for i in range(start, 5):
            processed.append(i)
            ctx.save_checkpoint({"next": i + 1})
            if i == 2 and ctx.attempt == 1:
                raise SystemExit("simulated crash")  # BaseException: escapes like a killed process
        return {"done": 5}

    ctl.register("batch", batch)
    jid = ctl.submit("batch", {})
    with pytest.raises(SystemExit):
        ctl.run_once()
    assert ctl.job(jid)["state"] == JobState.RUNNING   # crashed while holding the lease
    # A new worker process starts later: the expired lease is recovered and the job resumes from its checkpoint.
    clock.advance(61)
    ctl2 = Controller(tmp / "wf.sqlite", clock=clock, lease_s=60)
    ctl2.register("batch", batch)
    assert ctl2.recover() == [jid]
    ctl2.run_once()
    assert ctl2.job(jid)["state"] == JobState.SUCCEEDED
    assert processed == [0, 1, 2, 3, 4]                 # item 2 committed its checkpoint before the crash


def test_lease_excludes_second_worker(env):
    ctl, clock, tmp = env
    ctl.submit("x", {})
    row = ctl._lease_next(None)
    other = Controller(tmp / "wf.sqlite", clock=clock)
    assert row is not None and other._lease_next(None) is None
    with pytest.raises(RuntimeError, match="lost lease"):
        other._save_checkpoint(row["job_id"], {"evil": True})


def test_circuit_breaker_defers_jobs_on_open_key(env):
    ctl, clock, _ = env

    def down(ctx):
        raise RetryableError("host down")

    ctl.register("get", down)
    ids = [ctl.submit("get", {"n": i}, breaker_key="arxiv.org", max_attempts=10) for i in range(3)]
    ctl.run_once()
    ctl.run_once()                      # two consecutive failures -> breaker opens for 300 s
    clock.advance(10)
    assert ctl.run_once() is None       # third job deferred by the open breaker, not executed
    assert ctl.job(ids[2])["attempts"] == 0
    clock.advance(300)
    assert ctl.run_once() is not None   # cooldown over: traffic resumes


def test_cancel_and_missing_handler(env):
    ctl, _, _ = env
    a = ctl.submit("nohandler", {})
    b = ctl.submit("whatever", {"k": 1})
    ctl.cancel(b, "operator request")
    ctl.run_until_idle()
    assert ctl.job(a)["state"] == JobState.FAILED and "no handler" in ctl.job(a)["error"]
    assert ctl.job(b)["state"] == JobState.CANCELLED
