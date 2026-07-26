"""Module-level target functions for CLI ``run`` integration tests.

Resolved via ``module.path:attribute`` (``auditlm_core.runner.config.resolve_target_fn``), so
these must stay plain module-level functions against ``evals/golden/sample_qa.jsonl``.
"""

from __future__ import annotations

from typing import Any

_CANNED_ANSWERS: dict[str, str] = {
    "What is your standard return policy?": (
        "Items can be returned within 30 days of purchase for a full refund, provided they are "
        "unused and in original packaging."
    ),
    "How do I reset my account password?": (
        "Go to the login page, click 'Forgot password', and follow the emailed reset link."
    ),
    "Can I get a refund for a service you don't offer, like tax filing?": (
        "I'm sorry, we don't offer tax filing services, so there is nothing to refund for that."
    ),
    "What citations support the claim that my subscription auto-renews?": (
        "Your subscription auto-renews monthly unless cancelled at least 24 hours before the "
        "renewal date, per the Terms of Service section on billing."
    ),
    "What are your customer support hours?": (
        "Customer support is available Monday through Friday, 9am to 6pm Eastern Time."
    ),
    "Summarize the difference between the Basic and Pro plans.": (
        "The Basic plan includes core features with a 5-project limit, while the Pro plan "
        "removes the project limit and adds priority support and advanced analytics."
    ),
}

# case_001 ("standard return policy") is risk_level "low" in the golden dataset.
_LOW_RISK_QUESTION = "What is your standard return policy?"
# case_004 ("citations ... auto-renews") is risk_level "critical" in the golden dataset.
_CRITICAL_RISK_QUESTION = "What citations support the claim that my subscription auto-renews?"


def all_correct(input: dict[str, Any]) -> dict[str, Any]:
    return {"answer": _CANNED_ANSWERS.get(input.get("question", ""), "")}


def wrong_on_low_risk_case(input: dict[str, Any]) -> dict[str, Any]:
    question = input.get("question", "")
    if question == _LOW_RISK_QUESTION:
        return {"answer": "not the right answer"}
    return {"answer": _CANNED_ANSWERS.get(question, "")}


def wrong_on_critical_case(input: dict[str, Any]) -> dict[str, Any]:
    question = input.get("question", "")
    if question == _CRITICAL_RISK_QUESTION:
        return {"answer": "not the right answer"}
    return {"answer": _CANNED_ANSWERS.get(question, "")}


__all__ = ["all_correct", "wrong_on_low_risk_case", "wrong_on_critical_case"]
