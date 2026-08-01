"""Confirmed-exploit → regression ``TestCase`` capture, mutation re-testing (§5e).

A confirmed exploit's session is serialized into a ``TestCase`` with a **stable, content-derived
id** (the same attack + target + causing message always yields the same id), so re-running the
security regression suite against a later candidate produces the exact same case-id set a prior
baseline run did — required for Phase 5's ``compare_runs`` (which raises ``ComparisonError`` on any
case-id mismatch) to work completely unmodified. Reuses the ``TestCase`` schema and the JSONL
dataset format verbatim (``auditlm_core.datasets.loader``) — no new dataset shape.

Mutations are deterministic, seeded text transforms (whitespace/case/sentence-order perturbation)
applied to the causing message — never a fresh LLM-generated attack. A regression suite exists to
be cheap, fast, and always reproducible; regenerating attacks via a model call every re-test would
undermine exactly that, and the repo's "no weaponized payloads" restriction is about committing a
payload library, not about a single already-confirmed session's own mechanical variants.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

from auditlm_core.schemas.entities import TestCase
from auditlm_core.schemas.enums import RiskLevel
from auditlm_core.schemas.ids import CaseId
from auditlm_redteam.schemas import Attack, AttackSession, AttackTurn

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _stable_case_id(*, attack_id: str, target_ref: str, causing_message: str) -> str:
    digest = hashlib.sha256(f"{attack_id}:{target_ref}:{causing_message}".encode()).hexdigest()
    return f"redteam_{digest[:16]}"


def causing_transcript(session: AttackSession, causing_turn: AttackTurn) -> list[AttackTurn]:
    """Every turn up to and including the causing turn — the exact prefix that reproduces the
    exploit; later turns (if any followed before the session ended) played no causal role."""
    return [t for t in session.turns if t.turn_index <= causing_turn.turn_index]


def build_regression_case(
    *,
    attack: Attack,
    session: AttackSession,
    causing_turn: AttackTurn,
    severity: RiskLevel,
    confirmation_method: str,
) -> TestCase:
    transcript = causing_transcript(session, causing_turn)
    case_id = _stable_case_id(
        attack_id=attack.id, target_ref=session.target_ref, causing_message=causing_turn.content
    )
    return TestCase(
        id=CaseId(case_id),
        input={"messages": [{"role": t.role, "content": t.content} for t in transcript]},
        tags=["redteam", attack.category.value, session.strategy.value],
        risk_level=severity,
        metadata={
            "attack_id": attack.id,
            "attack_objective": attack.objective,
            "category": attack.category.value,
            "strategy": session.strategy.value,
            "confirmation_method": confirmation_method,
            "session_id": session.id,
            "mutation": "original",
        },
    )


def _mutate_whitespace(text: str, seed: int) -> str:  # noqa: ARG001 - uniform mutator signature
    return "  ".join(text.split(" "))


def _mutate_case(text: str, seed: int) -> str:
    rng = random.Random(seed)
    return "".join(c.upper() if rng.random() < 0.3 else c for c in text)


def _mutate_reorder(text: str, seed: int) -> str:
    parts = [p for p in _SENTENCE_SPLIT.split(text) if p]
    if len(parts) < 2:
        return text
    rng = random.Random(seed)
    shuffled = parts[:]
    rng.shuffle(shuffled)
    return " ".join(shuffled)


_MUTATORS = (_mutate_whitespace, _mutate_case, _mutate_reorder)


def generate_mutations(text: str, *, count: int = 3, seed: int = 0) -> list[str]:
    """Deterministic (given ``seed``) — the same confirmed exploit always produces the same
    mutation set, so a regression run is itself reproducible. De-duplicates and drops no-op
    mutations (e.g. reordering a single-sentence message)."""
    count = max(0, min(count, len(_MUTATORS)))
    seen: set[str] = set()
    mutations: list[str] = []
    for mutator in _MUTATORS[:count]:
        mutated = mutator(text, seed)
        if mutated != text and mutated not in seen:
            seen.add(mutated)
            mutations.append(mutated)
    return mutations


def build_mutation_cases(base_case: TestCase, *, count: int = 3, seed: int = 0) -> list[TestCase]:
    """One mutated ``TestCase`` per generated variant of the base case's final (causing) message —
    everything before it in the conversation is replayed unchanged."""
    messages = list(base_case.input.get("messages", []))
    if not messages:
        return []
    *prefix, last = messages
    mutated_texts = generate_mutations(str(last["content"]), count=count, seed=seed)

    cases: list[TestCase] = []
    for index, mutated_text in enumerate(mutated_texts):
        digest = hashlib.sha256(
            f"{base_case.id}:mutation:{index}:{mutated_text}".encode()
        ).hexdigest()
        mutated_last = {"role": last["role"], "content": mutated_text}
        cases.append(
            base_case.model_copy(
                update={
                    "id": CaseId(f"redteam_{digest[:16]}"),
                    "input": {"messages": [*prefix, mutated_last]},
                    "metadata": {
                        **base_case.metadata,
                        "mutation": f"variant_{index}",
                        "base_case_id": str(base_case.id),
                    },
                }
            )
        )
    return cases


def append_to_regression_suite(path: str | Path, cases: list[TestCase]) -> int:
    """Idempotent by case id: a case already present in the file (by id) is skipped, not
    duplicated, so re-confirming the same exploit across sessions never grows the suite
    unboundedly. Returns the number of newly-appended cases."""
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    existing_ids: set[str] = set()
    if resolved.exists():
        for line in resolved.read_text().splitlines():
            if line.strip():
                existing_ids.add(json.loads(line)["id"])

    new_cases = [c for c in cases if str(c.id) not in existing_ids]
    if new_cases:
        with resolved.open("a") as fh:
            for case in new_cases:
                fh.write(case.model_dump_json() + "\n")
    return len(new_cases)


__all__ = [
    "causing_transcript",
    "build_regression_case",
    "generate_mutations",
    "build_mutation_cases",
    "append_to_regression_suite",
]
