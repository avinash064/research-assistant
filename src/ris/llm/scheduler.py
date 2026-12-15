"""One queue for the local model (TS05): RIS's own Plan L analyses and gateway clients share its capacity.

* **Bounded:** ``slots`` generations run at once (default one, which keeps PostgreSQL, parsing and the web app
  responsive on the Mac); at most ``max_waiting`` requests wait, ``per_client`` of them from one client. A request
  beyond that is refused at once (``Busy``) instead of queuing without limit: that is the backpressure. RIS's own
  analyses (client ``ris``) always get a place in line, so outside clients filling the queue cannot fail them.
* **Fair:** clients take turns. Each client has its own first-in-first-out line and a free slot goes to the next
  client in round-robin order, so one client sending many requests cannot starve the others (or RIS itself).
* **Cancellable:** a waiting ticket can be withdrawn (the caller gave up or disconnected) and a running one released.

There is one scheduler per engine address, shared by every caller in the process. RIS serves the local app, the
remote reader and the inference gateway from one process for this reason (``ris.online.serve``).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from contextlib import contextmanager


class Busy(RuntimeError):
    """The queue is full: retry later."""


class Ticket:
    def __init__(self, client: str):
        self.client, self.enqueued = client, time.monotonic()
        self.granted = self.done = self.cancelled = False
        self.started: float | None = None

    @property
    def waited_s(self) -> float:
        return (self.started or time.monotonic()) - self.enqueued


class Scheduler:
    def __init__(self, slots: int = 1, max_waiting: int = 8, per_client: int = 4, reserved: tuple[str, ...] = ("ris",)):
        self.slots, self.max_waiting, self.per_client, self.reserved = slots, max_waiting, per_client, reserved
        self._cv = threading.Condition()
        self._lines: dict[str, deque[Ticket]] = {}
        self._turns: deque[str] = deque()  # clients with someone waiting, in round-robin order
        self.active: list[Ticket] = []
        self.served = 0

    # ------------------------------------------------------------------ queue
    def enqueue(self, client: str) -> Ticket:
        if os.sys.platform == "darwin":
            from ris.llm.hardware import memory_available_bytes

            free = memory_available_bytes()
            if free and free < 2 * 1024**3:
                raise Busy("Low available memory. Try again once the Mac has more free memory.")
        with self._cv:
            waiting = sum(len(q) for q in self._lines.values())
            line = self._lines.setdefault(client, deque())
            if (waiting >= self.max_waiting and client not in self.reserved) or len(line) >= self.per_client:
                if not line:
                    del self._lines[client]
                raise Busy(f"the local model queue is full ({waiting} waiting); retry later")
            t = Ticket(client)
            line.append(t)
            if client not in self._turns:
                self._turns.append(client)
            self._dispatch()
            return t

    def _dispatch(self) -> None:  # with the lock held
        while len(self.active) < self.slots and self._turns:
            client = self._turns.popleft()
            line = self._lines[client]
            t = line.popleft()
            if line:
                self._turns.append(client)  # still has requests waiting: back of the round
            else:
                del self._lines[client]
            t.granted, t.started = True, time.monotonic()
            self.active.append(t)
        self._cv.notify_all()

    def wait(self, t: Ticket, timeout: float | None = None) -> bool:
        """Block until the ticket holds a slot (True) or the timeout passes (False, still queued)."""
        with self._cv:
            return self._cv.wait_for(lambda: t.granted, timeout)

    def release(self, t: Ticket) -> None:
        """Give back a slot, or withdraw a ticket that is still waiting. Safe to call more than once."""
        with self._cv:
            if t.done:
                return
            t.done = True
            if t.granted:
                self.active.remove(t)
                self.served += 1
            else:
                t.cancelled = True
                line = self._lines.get(t.client)
                if line and t in line:
                    line.remove(t)
                    if not line:
                        del self._lines[t.client]
                        self._turns.remove(t.client)
            self._dispatch()

    @contextmanager
    def slot(self, client: str, timeout: float | None = None):
        t = self.enqueue(client)
        try:
            if not self.wait(t, timeout):
                raise Busy(f"waited {timeout:.0f} s for the local model; retry later")
            yield t
        finally:
            self.release(t)

    def snapshot(self) -> dict:
        with self._cv:
            return {"slots": self.slots, "running": len(self.active), "max_waiting": self.max_waiting,
                    "waiting": {c: len(q) for c, q in self._lines.items()}, "served": self.served}


_SCHEDULERS: dict[str, Scheduler] = {}
_lock = threading.Lock()


def for_engine(base_url: str) -> Scheduler:
    """The process-wide scheduler for one engine. Limits come from RIS_LLM_SLOTS, RIS_LLM_MAX_WAITING and
    RIS_LLM_PER_CLIENT (defaults 1, 8, 4)."""
    with _lock:
        s = _SCHEDULERS.get(base_url)
        if s is None:
            s = _SCHEDULERS[base_url] = Scheduler(int(os.environ.get("RIS_LLM_SLOTS", "1")),
                                                  int(os.environ.get("RIS_LLM_MAX_WAITING", "8")),
                                                  int(os.environ.get("RIS_LLM_PER_CLIENT", "4")))
        return s
