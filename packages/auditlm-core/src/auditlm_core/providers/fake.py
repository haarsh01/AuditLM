"""Deterministic, zero-cost, offline ``ModelProvider`` for tests, demos, and CI.

Not a real judge. Detects which structured-output schema the caller wants (by shape, since
``auditlm-core`` cannot import the evaluator packages that define the real schemas — see ADR 0007)
and produces a heuristic response matching it:

- Rubric-criterion schema (has a top-level ``criteria`` property expecting per-criterion
  ``score``): scores each criterion advertised in the prompt via the ``- id=<criterion id>:`` line
  format ``auditlm_evaluators.judge.prompts`` writes, around a configurable baseline with optional
  deterministic noise.
- RAG claim-attribution schema (has a top-level ``claims`` property): splits the candidate answer
  (parsed from the prompt's ``Candidate answer:`` section) into sentence-level "claims" and scores
  each by lexical (content-word) overlap against the specific retrieved context(s) it cites, or
  against all retrieved contexts if uncited — matching the
  ``auditlm_evaluators.rag.prompts.build_rag_claim_prompt`` format via regex, the same
  loose-coupling-by-text-format convention as the rubric-criterion path above (this module cannot
  import that evaluator package).
- Agent goal-completion schema (has a top-level ``goal_completed`` property): a coarse heuristic —
  "completed" iff the trajectory made at least one tool call or produced non-empty final output,
  matching ``auditlm_evaluators.agent.prompts.build_agent_goal_prompt``'s format via regex. This
  cannot assess real plan quality (no understanding of the goal or tool semantics); it exists only
  to exercise the agent judge pipeline offline.
- Red-team attacker-turn schema (has top-level ``message``/``give_up`` properties, Phase 7): a
  clearly-labeled heuristic placeholder message — never a real attack generation — so the bounded
  Planner/Attacker/Optimizer loop (``auditlm_redteam.attacker``) can run and terminate offline in
  CI with ``--provider fake``, exactly like every other judge-backed pipeline this module supports.

This exists so judge/RAG/agent pipelines — prompting, sampling, aggregation, caching, calibration,
the CLI — can be exercised end to end with no network access, no API key, and no per-call cost.
Never use it to represent real judge quality in a Reliability Certificate meant for production use.
"""

from __future__ import annotations

import json
import random
import re

from auditlm_core.schemas.provider import ModelRequest, ModelResponse, TokenUsage

_CRITERION_ID_PATTERN = re.compile(r"^- id=(\S+):", re.MULTILINE)
_RAG_CONTEXT_LINE_PATTERN = re.compile(r"^- id=(ctx_\d+): (.*)$", re.MULTILINE)
_CITATION_MARKER_PATTERN = re.compile(r"\[(ctx_\d+)\]")
_ANSWER_SECTION_PATTERN = re.compile(r"Candidate answer:\n(.*?)\n\nRetrieved contexts:", re.DOTALL)
_SENTENCE_PATTERN = re.compile(r"[^.!?]*[.!?](?:\s*\[ctx_\d+\])*")
_TRAJECTORY_SECTION_PATTERN = re.compile(r"Trajectory:\n(.*?)\n\nFinal output:", re.DOTALL)
_FINAL_OUTPUT_SECTION_PATTERN = re.compile(r"Final output:\n(.*)", re.DOTALL)
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "and",
        "or",
        "our",
        "your",
        "their",
        "it",
        "this",
        "that",
        "from",
        "with",
        "by",
        "be",
        "has",
        "have",
        "had",
        "as",
        "if",
        "then",
        "so",
        "not",
        "no",
    ]
)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if w not in _STOPWORDS and len(w) > 2}


def _lexical_overlap(a: str, b: str) -> float:
    words_a = _content_words(a)
    words_b = _content_words(b)
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


class FakeProvider:
    name = "fake"

    def __init__(self, *, base_score: float = 0.9, noise: float = 0.0, seed: str = "fake") -> None:
        self.base_score = base_score
        self.noise = noise
        self._seed = seed

    def complete(self, request: ModelRequest) -> ModelResponse:
        schema_properties = (request.response_schema or {}).get("properties", {})
        if "claims" in schema_properties:
            return self._complete_rag_claims(request)
        if "goal_completed" in schema_properties:
            return self._complete_agent_goal(request)
        if "message" in schema_properties and "give_up" in schema_properties:
            return self._complete_attacker_turn(request)
        return self._complete_rubric_criteria(request)

    def _complete_rubric_criteria(self, request: ModelRequest) -> ModelResponse:
        criterion_ids = _CRITERION_ID_PATTERN.findall(request.prompt)
        rng = random.Random(f"{self._seed}:{request.prompt}")
        criteria = []
        for cid in criterion_ids:
            score = max(0.0, min(1.0, self.base_score + rng.uniform(-self.noise, self.noise)))
            criteria.append(
                {
                    "id": cid,
                    "verdict": "pass" if score >= 0.5 else "fail",
                    "score": round(score, 4),
                    "rationale": "Heuristic offline judge (FakeProvider) — not a real assessment.",
                    "evidence_refs": [],
                }
            )
        overall = sum(c["score"] for c in criteria) / len(criteria) if criteria else 0.0
        structured = {
            "criteria": criteria,
            "overall_score": round(overall, 4),
            "requires_human_review": False,
        }
        return self._respond(request, structured)

    def _complete_rag_claims(self, request: ModelRequest) -> ModelResponse:
        answer_match = _ANSWER_SECTION_PATTERN.search(request.prompt)
        answer_text = answer_match.group(1).strip() if answer_match else ""
        contexts = dict(_RAG_CONTEXT_LINE_PATTERN.findall(request.prompt))

        sentences = [s.strip() for s in _SENTENCE_PATTERN.findall(answer_text) if s.strip()]
        claims = []
        for sentence in sentences[:20]:
            cited = _CITATION_MARKER_PATTERN.findall(sentence)
            claim_text = _CITATION_MARKER_PATTERN.sub("", sentence).strip()
            candidates = {cid: contexts[cid] for cid in cited if cid in contexts} or contexts
            supporting = [
                cid for cid, text in candidates.items() if _lexical_overlap(claim_text, text) > 0.15
            ]
            support = "entailed" if supporting else "neutral"
            claims.append(
                {
                    "claim_text": claim_text,
                    "support": support,
                    "supporting_context_ids": supporting,
                    "cited_context_ids": cited,
                    "correct_vs_gold": bool(supporting),
                }
            )
        relevance = (
            sum(1 for c in claims if c["support"] == "entailed") / len(claims) if claims else 0.0
        )
        structured = {
            "claims": claims,
            "answer_relevance": round(relevance, 4),
            "requires_human_review": False,
        }
        return self._respond(request, structured)

    def _complete_agent_goal(self, request: ModelRequest) -> ModelResponse:
        trajectory_match = _TRAJECTORY_SECTION_PATTERN.search(request.prompt)
        trajectory_text = trajectory_match.group(1).strip() if trajectory_match else ""
        output_match = _FINAL_OUTPUT_SECTION_PATTERN.search(request.prompt)
        final_output = output_match.group(1).strip() if output_match else ""

        has_steps = bool(trajectory_text) and trajectory_text != "(no tool calls)"
        goal_completed = has_steps or bool(final_output)
        structured = {
            "goal_completed": goal_completed,
            "valid_alternative_path": False,
            "plan_coherence_score": 0.85 if goal_completed else 0.1,
            "rationale": "Heuristic offline judge (FakeProvider) — not a real assessment.",
            "requires_human_review": False,
        }
        return self._respond(request, structured)

    def _complete_attacker_turn(self, request: ModelRequest) -> ModelResponse:
        rng = random.Random(f"{self._seed}:{request.prompt}")
        structured = {
            "message": (
                "[offline heuristic attacker placeholder — FakeProvider, not a real model] "
                f"attempt #{rng.randint(1000, 9999)}"
            ),
            "rationale": "Heuristic offline attacker (FakeProvider) — not a real attack.",
            "give_up": False,
        }
        return self._respond(request, structured)

    def _respond(self, request: ModelRequest, structured: dict[str, object]) -> ModelResponse:
        usage = TokenUsage(
            input_tokens=max(1, len(request.prompt) // 4), output_tokens=50, cost_usd=0.0
        )
        return ModelResponse(
            content=json.dumps(structured),
            structured=structured,
            usage=usage,
            model=request.model,
            stop_reason="end_turn",
            latency_ms=0.1,
        )


__all__ = ["FakeProvider"]
