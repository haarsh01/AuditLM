"""Judge prompt construction and the structured judge-output JSON schema (blueprint §9.6).

``build_judge_prompt`` never includes anything beyond the case input, the target output under
grading, and the case's own reference material — no system prompt content, no other cases, no
identifiers that would let the model infer which application or organization it is grading.
"""

from __future__ import annotations

from typing import Any

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.judge import RubricSpec

JUDGE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["pass", "fail"]},
                    "score": {"type": "number", "minimum": 0, "maximum": 1},
                    "rationale": {"type": "string"},
                    "evidence_refs": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "verdict", "score", "rationale"],
            },
        },
        "overall_score": {"type": "number", "minimum": 0, "maximum": 1},
        "requires_human_review": {"type": "boolean"},
    },
    "required": ["criteria", "overall_score"],
}


def build_judge_prompt(
    *,
    case: TestCase,
    output_text: str,
    rubric: RubricSpec,
    criteria_order: list[str],
) -> str:
    criteria_by_id = {c.id: c for c in rubric.criteria}
    criteria_lines = "\n".join(
        f"- id={cid}: {criteria_by_id[cid].description}" for cid in criteria_order
    )
    reference_lines = "\n".join(f"- {ctx}" for ctx in case.reference_contexts) or "(none provided)"
    return (
        "You are grading a candidate answer against a fixed rubric. Grade only what the "
        "reference material and candidate answer state — do not invent facts.\n\n"
        f"Question or input:\n{case.input}\n\n"
        f"Candidate answer:\n{output_text}\n\n"
        f"Reference material:\n{reference_lines}\n\n"
        "Grade each criterion independently and return a verdict, a score from 0.0 to 1.0, a "
        "concise evidence-linked rationale (do not quote large spans of the candidate answer), "
        "and evidence_refs. Also return an overall_score and requires_human_review.\n\n"
        f"Criteria:\n{criteria_lines}"
    )


__all__ = ["JUDGE_RESPONSE_SCHEMA", "build_judge_prompt"]
