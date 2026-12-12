"""Spend guard for hosted model calls (early slice of P5.01 budgets).

Blueprint defaults (reconciliation §3.9): $2/day and $20/month, reserved *before* each call; per paper at most
3 synthesis calls + 1 repair, 60k input / 12k output tokens.

A reservation is a worst-case estimate: counted input tokens plus the full output cap, priced with a deliberately
conservative table. Actual usage reported by the provider is recorded afterwards. The guard refuses a call whose
reservation would cross the daily or monthly cap, counting both settled usage and open reservations.

The usage log holds model names and token counts only, never request text, keys or headers.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ris.common.io import append_line_durable, utc_now

DAILY_USD = 2.0
MONTHLY_USD = 20.0
PER_PAPER_INPUT_TOKENS = 60_000
PER_PAPER_OUTPUT_TOKENS = 12_000
PER_PAPER_CALLS = 4  # 3 synthesis + 1 repair

# USD per million tokens. Conservative upper bounds for flash-class models; override with
# RIS_PRICE_IN_PER_M / RIS_PRICE_OUT_PER_M when the real price list is known. Free-tier keys cost $0.
DEFAULT_PRICE_IN_PER_M = 1.00
DEFAULT_PRICE_OUT_PER_M = 6.00


class BudgetExceeded(RuntimeError):
    pass


def prices() -> tuple[float, float]:
    return (float(os.environ.get("RIS_PRICE_IN_PER_M", DEFAULT_PRICE_IN_PER_M)),
            float(os.environ.get("RIS_PRICE_OUT_PER_M", DEFAULT_PRICE_OUT_PER_M)))


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    pin, pout = prices()
    return input_tokens * pin / 1e6 + output_tokens * pout / 1e6


@dataclass
class Reservation:
    rid: str
    usd: float


class Budget:
    def __init__(self, path: str | Path, *, daily_usd: float = DAILY_USD, monthly_usd: float = MONTHLY_USD):
        self.path = Path(path)
        self.daily_usd = daily_usd
        self.monthly_usd = monthly_usd

    def _rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def spent(self, now: datetime | None = None) -> dict:
        """Committed spend: settled calls at their actual cost, open reservations at their reserved cost."""
        now = now or datetime.now(timezone.utc)
        day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
        open_res: dict[str, dict] = {}
        settled: list[dict] = []
        for r in self._rows():
            if r["kind"] == "reserve":
                open_res[r["rid"]] = r
            elif r["kind"] == "settle":
                open_res.pop(r["rid"], None)
                settled.append(r)
        out = {"day": 0.0, "month": 0.0}
        for r in settled + list(open_res.values()):
            if r["utc"].startswith(month):
                out["month"] += r["usd"]
                if r["utc"].startswith(day):
                    out["day"] += r["usd"]
        return out

    def reserve(self, *, purpose: str, model: str, input_tokens: int, max_output_tokens: int) -> Reservation:
        usd = cost_usd(input_tokens, max_output_tokens)
        s = self.spent()
        if s["day"] + usd > self.daily_usd:
            raise BudgetExceeded(f"daily cap ${self.daily_usd:.2f}: committed ${s['day']:.4f} + reserve ${usd:.4f}")
        if s["month"] + usd > self.monthly_usd:
            raise BudgetExceeded(f"monthly cap ${self.monthly_usd:.2f}: committed ${s['month']:.4f} + reserve ${usd:.4f}")
        rid = f"R-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}"
        self._append({"kind": "reserve", "rid": rid, "utc": utc_now(), "purpose": purpose, "model": model,
                      "input_tokens": input_tokens, "max_output_tokens": max_output_tokens, "usd": round(usd, 6)})
        return Reservation(rid, usd)

    def settle(self, res: Reservation, *, model_version: str | None, input_tokens: int, output_tokens: int) -> float:
        usd = cost_usd(input_tokens, output_tokens)
        self._append({"kind": "settle", "rid": res.rid, "utc": utc_now(), "model_version": model_version,
                      "input_tokens": input_tokens, "output_tokens": output_tokens, "usd": round(usd, 6)})
        return usd

    def release(self, res: Reservation, *, reason: str) -> None:
        """A failed call: keep the reservation as spent (the provider may still bill a partial response)."""
        self._append({"kind": "settle", "rid": res.rid, "utc": utc_now(), "model_version": None,
                      "input_tokens": 0, "output_tokens": 0, "usd": round(res.usd, 6), "failed": reason[:120]})

    def _append(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        append_line_durable(self.path, json.dumps(row, sort_keys=True))
