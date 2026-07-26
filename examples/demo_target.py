"""Canned support-bot target for the ``auditlm run`` quickstart.

A deterministic Python-callable target (blueprint §12.2, "Python callable") that answers the six
questions in ``evals/golden/sample_qa.jsonl`` verbatim, so the packaged demo suite passes its
``exact_match`` evaluator end to end with no network access or model provider required.
"""

from __future__ import annotations

from typing import Any

_ANSWERS: dict[str, str] = {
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


def answer(input: dict[str, Any]) -> dict[str, Any]:
    question = input.get("question", "")
    return {"answer": _ANSWERS.get(question, "")}


__all__ = ["answer"]
