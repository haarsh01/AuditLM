"""Approximate Anthropic per-token pricing for judge cost estimates (Phase 2).

Prices are USD per million tokens and are hand-maintained, not fetched from a live pricing API —
they will drift as Anthropic's price list changes. Treat ``TokenUsage.cost_usd`` as a budgeting
estimate, never a billing-accurate figure. An unrecognized model returns ``None`` rather than a
guessed price.
"""

from __future__ import annotations

_PRICE_PER_MILLION_TOKENS_USD: dict[str, tuple[float, float]] = {
    # model name prefix -> (input $/Mtok, output $/Mtok)
    "claude-opus-5": (15.0, 75.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-fable-5": (3.0, 15.0),
    "claude-haiku-4-5": (0.8, 4.0),
}


def estimate_cost_usd(model: str, *, input_tokens: int, output_tokens: int) -> float | None:
    for prefix, (input_price, output_price) in _PRICE_PER_MILLION_TOKENS_USD.items():
        if model.startswith(prefix):
            return (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    return None


__all__ = ["estimate_cost_usd"]
