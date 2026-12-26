"""API-equivalent USD estimates for normalized runner metrics, independent of billing."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

MILLION = 1_000_000


@dataclass(frozen=True)
class Rates:
    """USD per million tokens for a single request, before Fast mode."""

    ordinary: int
    cached: Decimal
    write: int
    output: int
    retention: str


# Append new dated snapshots. The start date is the first day covered by our
# recorded rates, not necessarily the model's launch or a price change.
# https://platform.claude.com/docs/en/about-claude/pricing
# https://developers.openai.com/api/docs/models/gpt-6.3-astra
ASTRA = "gpt-6.3-astra"
CARDS = {
    date(2026, 12, 25): {
        "claude-opus-5-6": Rates(4, Decimal("0.20"), 8, 20, "1 t"),
        "claude-fable-5-2": Rates(8, Decimal("0.20"), 16, 40, "1 t"),
        ASTRA: Rates(8, Decimal("0.40"), 10, 40, "30 min"),
        ASTRA + "/long": Rates(16, Decimal("0.80"), 20, 60, "30 min"),
    }
}


@dataclass(frozen=True)
class Estimate:
    card: date
    tariff: str
    multiplier: int
    ordinary: Decimal
    cached: Decimal
    write: Decimal
    output: Decimal

    @property
    def usd(self):
        return self.ordinary + self.cached + self.write + self.output

    def export(self):
        return {
            "card": self.card.isoformat(),
            "tariff": self.tariff,
            "multiplier": self.multiplier,
            "ordinary_usd": float(self.ordinary),
            "cached_usd": float(self.cached),
            "write_usd": float(self.write),
            "output_usd": float(self.output),
            "total_usd": float(self.usd),
        }


def estimate(metrics, started, fast=False):
    """Price a single run at its UTC date. Unknown usage must not look free."""
    if not isinstance(started, str) or fast not in (0, 1):
        return None
    try:
        day = date.fromisoformat(started[:10])
    except ValueError:
        return None
    card = max((d for d in CARDS if d <= day), default=None)
    version = metrics.get("version")
    if (
        card is None
        or not isinstance(version, str)
        or "/" in version
        or (fast and version != ASTRA)
    ):
        return None
    counts = [metrics.get(k) for k in ("input", "cached", "cache_write", "output")]
    if any(type(n) is not int or not 0 <= n < 10**12 for n in counts):
        return None
    incoming, cached, write, output = counts
    # Input already includes reads and writes. Reasoning is part of output.
    ordinary = incoming - cached - write
    if ordinary < 0:
        return None
    tariff = ASTRA + "/long" if version == ASTRA and incoming > 272_000 else version
    rates = CARDS[card].get(tariff)
    if not rates:
        return None
    multiplier = 2 if fast else 1
    scale = Decimal(multiplier) / MILLION
    return Estimate(
        card,
        tariff,
        multiplier,
        ordinary * rates.ordinary * scale,
        cached * rates.cached * scale,
        write * rates.write * scale,
        output * rates.output * scale,
    )


def for_job(job):
    return estimate(
        job["metrics"], job.get("started") or job.get("created"), job.get("fast", False)
    )


def usd(value):
    return "–" if value is None else f"{value:.5f}".replace(".", ",")


def summarize(items, successes):
    # Use exactly the same matched attempts as the score. The numerator
    # includes unsuccessful answers even when their score is zero.
    estimates = [for_job(r) for r in items]
    values = [q.usd for q in estimates if q is not None]
    complete = bool(values) and len(values) == len(items)
    total = sum(values)
    return {
        "priced": len(values),
        "cost_usd": float(total) if complete else None,
        "per_job_usd": float(total / len(items)) if complete else None,
        "per_success_usd": float(total / successes) if complete and successes else None,
    }
