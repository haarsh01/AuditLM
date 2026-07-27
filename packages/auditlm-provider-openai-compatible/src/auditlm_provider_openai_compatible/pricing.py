"""Approximate OpenAI-compatible per-token pricing for judge cost estimates (Phase 2 remainder).

Prices are USD per million tokens and are hand-maintained, not fetched from a live pricing API —
they will drift as price lists change. Treat ``TokenUsage.cost_usd`` as a budgeting estimate,
never a billing-accurate figure. An unrecognized model returns ``None`` rather than a guessed
price — most self-hosted/compatible endpoints have no meaningful "list price" at all.
"""

from __future__ import annotations

_PRICE_PER_MILLION_TOKENS_USD: dict[str, tuple[float, float]] = {
    # model name prefix -> (input $/Mtok, output $/Mtok)
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4o": (2.5, 10.0),
    "gpt-4-turbo": (10.0, 30.0),
    "gpt-3.5-turbo": (0.5, 1.5),
}


def estimate_cost_usd(model: str, *, input_tokens: int, output_tokens: int) -> float | None:
    for prefix, (input_price, output_price) in _PRICE_PER_MILLION_TOKENS_USD.items():
        if model.startswith(prefix):
            return (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    return None


__all__ = ["estimate_cost_usd"]
