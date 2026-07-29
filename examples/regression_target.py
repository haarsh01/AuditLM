"""Baseline vs candidate targets for the Phase 5 comparison demo (blueprint §26 Phase 5).

Two module-level target functions answering ``evals/regression/sample_regression.jsonl`` by
question text (the same "canned answer keyed by question" convention as
``examples/demo_target.py``): ``baseline_answer`` always answers correctly; ``candidate_answer``
seeds a real, well-powered regression on 10 of the 20 "checkout"-tagged questions and a
same-magnitude but underpowered regression on 1 of the 2 "rare_locale"-tagged questions, while
leaving the 8 "misc"-tagged questions unchanged. This lets one ``auditlm compare`` run demonstrate
both the statistically-significant-regression path (the "checkout" slice) and the
insufficient-power path (the "rare_locale" slice) side by side. See ``PROJECT_STATE.md`` and
ADR 0010.
"""

from __future__ import annotations

from typing import Any

_CHECKOUT_QUESTIONS = [
    f"What is the checkout confirmation message for order #{i}?" for i in range(1, 21)
]
_CHECKOUT_ANSWERS = {
    q: f"Order #{i} confirmed. Thank you for your purchase!"
    for i, q in enumerate(_CHECKOUT_QUESTIONS, start=1)
}

_RARE_LOCALE_QUESTIONS = [
    "What currency is used at checkout for customers in Reykjavik, Iceland?",
    "What currency is used at checkout for customers in Ulaanbaatar, Mongolia?",
]
_RARE_LOCALE_ANSWERS = {
    _RARE_LOCALE_QUESTIONS[0]: "Icelandic Krona (ISK).",
    _RARE_LOCALE_QUESTIONS[1]: "Mongolian Togrog (MNT).",
}

_MISC_ANSWERS = {
    "What is your standard return window?": "30 days from the date of purchase.",
    "How do I contact customer support?": "Email support@example.invalid or use in-app chat.",
    "Do you offer gift wrapping?": "Yes, gift wrapping is available at checkout for a small fee.",
    "What browsers do you support?": "The latest versions of Chrome, Firefox, Safari, and Edge.",
    "Can I change my shipping address after ordering?": "Yes, within 1 hour of placing the order.",
    "Do you ship internationally?": "Yes, to most countries with calculated shipping at checkout.",
    "What is your price-match policy?": "We match any competitor's listed price within 7 days.",
    "How do I cancel a subscription?": "Go to Account Settings > Subscriptions > Cancel.",
}

_ALL_ANSWERS: dict[str, str] = {**_CHECKOUT_ANSWERS, **_RARE_LOCALE_ANSWERS, **_MISC_ANSWERS}

# Seeded regression: half the checkout questions (well-powered, n=20 -> a real, detectable drop)
# and one of the two rare-locale questions (same-magnitude drop, but n=2 -> too little data to be
# statistically significant) get a wrong answer from the candidate. Misc questions are untouched.
_CANDIDATE_WRONG_QUESTIONS = frozenset(_CHECKOUT_QUESTIONS[10:] + [_RARE_LOCALE_QUESTIONS[1]])

_WRONG_ANSWER = "Sorry, I don't have that information."


def baseline_answer(input: dict[str, Any]) -> dict[str, Any]:
    return {"answer": _ALL_ANSWERS.get(input.get("question", ""), "")}


def candidate_answer(input: dict[str, Any]) -> dict[str, Any]:
    question = input.get("question", "")
    if question in _CANDIDATE_WRONG_QUESTIONS:
        return {"answer": _WRONG_ANSWER}
    return {"answer": _ALL_ANSWERS.get(question, "")}


__all__ = ["baseline_answer", "candidate_answer"]
