"""Judge calibration: Cohen's kappa, bias scan, and the Reliability Certificate (blueprint §9.5).

A judge is an instrument and must itself be evaluated against a human-labeled gold set before it
is trusted to gate a release. ``calibrate_judge`` is the entry point; ``bias_scan`` and
``cohens_kappa`` are exposed separately because the CLI and tests exercise them directly.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import orjson

from auditlm_core.schemas.artifact import ArtifactRef
from auditlm_core.schemas.entities import Finding, TestCase
from auditlm_core.schemas.enums import EvaluationStatus, RiskLevel
from auditlm_core.schemas.execution import TargetResult
from auditlm_core.schemas.ids import FindingId, RunId
from auditlm_core.schemas.judge import JudgeReliabilityCertificate, PanelMember
from auditlm_evaluators.judge.aggregation import CorrelationAwareAggregator, correlation_effective_n
from auditlm_evaluators.judge.rubric_judge import RubricJudge

if TYPE_CHECKING:
    # Deferred to break the calibration <-> jury_judge import cycle (jury_judge imports
    # check_self_preference from this module) — annotations are lazy strings (see
    # ``from __future__ import annotations`` above), so this import never runs at import time.
    from auditlm_evaluators.judge.jury_judge import JuryJudge

_POSITION_SWAP_FLAG_THRESHOLD = 0.15
_VERBOSITY_FLAG_THRESHOLD = 0.5


@dataclass
class GoldCase:
    case: TestCase
    target_result: TargetResult
    human_label: str


def load_gold_set(path: str | Path) -> list[GoldCase]:
    """Load a calibration gold set: one JSON object per line with ``case``, ``target_output``,
    and ``human_label`` keys.

    Deliberately separate from ``auditlm_core.datasets.loader`` — that loader validates plain
    ``TestCase`` records; a gold-set line carries two extra fields a dataset line does not
    (the target output being graded and the human label), so reusing it directly would not fit.
    """
    gold_cases: list[GoldCase] = []
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        case = TestCase.model_validate(payload["case"])
        target_result = TargetResult(
            case_id=case.id, status=EvaluationStatus.SUCCESS, output=payload["target_output"]
        )
        gold_cases.append(
            GoldCase(case=case, target_result=target_result, human_label=payload["human_label"])
        )
    return gold_cases


def cohens_kappa(rater_a: Sequence[str], rater_b: Sequence[str]) -> float:
    """Standard two-rater Cohen's kappa over categorical labels (blueprint §9.5).

    Never use exact-match agreement in its place — it overstates judge quality (blueprint §2 /
    2026 research: 33-41 points) and hides chance agreement on an imbalanced label distribution.
    """
    if len(rater_a) != len(rater_b):
        raise ValueError("raters must label the same number of items")
    n = len(rater_a)
    if n == 0:
        return 0.0
    categories = sorted(set(rater_a) | set(rater_b))
    po = sum(1 for a, b in zip(rater_a, rater_b, strict=True) if a == b) / n
    pe = 0.0
    for category in categories:
        pa = sum(1 for a in rater_a if a == category) / n
        pb = sum(1 for b in rater_b if b == category) / n
        pe += pa * pb
    if pe >= 1.0:
        return 1.0 if po >= 1.0 else 0.0
    return (po - pe) / (1 - pe)


def _model_family(model: str) -> str:
    return model.split("-")[0].lower()


def check_self_preference(judge_model: str, target_model_family: str | None) -> bool:
    """Hard, checked self-preference constraint (blueprint §9.5 item 8) — not just a guideline.

    Family-level, not exact-model: any two Claude models (for example) share a family, which is
    the point — the concern is the judge and the thing it grades sharing a lineage, not literally
    the same model string.
    """
    if target_model_family is None:
        return False
    return _model_family(judge_model) == _model_family(target_model_family)


def _pearson(xs: list[float], ys: list[float]) -> float:
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(ys)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    denom = (var_x * var_y) ** 0.5
    return cov / denom if denom > 0 else 0.0


def bias_scan(
    judge: RubricJudge,
    gold_set: Sequence[GoldCase],
    *,
    target_model_family: str | None = None,
) -> dict[str, Any]:
    """Position-swap delta, verbosity correlation, and the self-preference constraint.

    Runs *in addition to* whatever self-consistency confidence the judge already reports per
    case — consistency alone does not rule out a judge that is stable but position-biased
    (blueprint §2: "consistency is not correctness").
    """
    criterion_ids = [c.id for c in judge.rubric.criteria]
    reversed_ids = list(reversed(criterion_ids))

    swap_deltas: list[float] = []
    lengths: list[float] = []
    scores: list[float] = []
    for gold_case in gold_set:
        natural = judge.evaluate_with_order(gold_case.case, gold_case.target_result, criterion_ids)
        swapped = judge.evaluate_with_order(gold_case.case, gold_case.target_result, reversed_ids)
        if natural.normalized_score is not None and swapped.normalized_score is not None:
            swap_deltas.append(abs(natural.normalized_score - swapped.normalized_score))
        output_text = str(gold_case.target_result.output.get(judge.field, ""))
        lengths.append(float(len(output_text)))
        scores.append(natural.normalized_score or 0.0)

    position_swap_delta = statistics.fmean(swap_deltas) if swap_deltas else 0.0
    verbosity_correlation = _pearson(lengths, scores) if len(lengths) >= 2 else 0.0
    self_preference_flag = check_self_preference(judge.model, target_model_family)

    return {
        "position_swap_delta": round(position_swap_delta, 4),
        "position_swap_flagged": position_swap_delta > _POSITION_SWAP_FLAG_THRESHOLD,
        "verbosity_correlation": round(verbosity_correlation, 4),
        "verbosity_flagged": abs(verbosity_correlation) > _VERBOSITY_FLAG_THRESHOLD,
        "self_preference_flag": self_preference_flag,
        "judge_model_family": _model_family(judge.model),
        "target_model_family": target_model_family,
        "n_gold_cases": len(gold_set),
    }


def _write_certificate(
    certificate: JudgeReliabilityCertificate, output_dir: str | Path
) -> ArtifactRef:
    resolved_dir = Path(output_dir)
    resolved_dir.mkdir(parents=True, exist_ok=True)
    path = resolved_dir / "certificate.json"
    payload = orjson.dumps(certificate.model_dump(mode="json"), option=orjson.OPT_INDENT_2)
    path.write_bytes(payload)
    return ArtifactRef(
        uri=f"file://{path.resolve()}",
        content_type="application/json",
        sha256=hashlib.sha256(payload).hexdigest(),
        size=len(payload),
        encrypted=False,
        redacted=False,
        retention_class="standard-90d",
        access_classification="internal",
    )


def calibrate_judge(
    judge: RubricJudge,
    gold_set: Sequence[GoldCase],
    *,
    kappa_threshold: float = 0.6,
    output_dir: str | Path,
    target_model_family: str | None = None,
) -> JudgeReliabilityCertificate:
    if not gold_set:
        raise ValueError("gold_set must be non-empty")

    paired: list[tuple[str, str | None]] = []
    for gold_case in gold_set:
        result = judge.evaluate(gold_case.case, gold_case.target_result)
        paired.append((gold_case.human_label, result.label if result.status == "success" else None))

    scored_pairs = [(human, verdict) for human, verdict in paired if verdict is not None]
    if scored_pairs:
        kappa = cohens_kappa(
            [human for human, _ in scored_pairs], [verdict for _, verdict in scored_pairs]
        )
        raw_agreement = sum(1 for human, verdict in scored_pairs if human == verdict) / len(
            scored_pairs
        )
    else:
        kappa = 0.0
        raw_agreement = 0.0
    abstention_rate = 1.0 - (len(scored_pairs) / len(gold_set))

    scan = bias_scan(judge, gold_set, target_model_family=target_model_family)
    is_trusted = (
        bool(scored_pairs) and kappa >= kappa_threshold and not scan["self_preference_flag"]
    )

    certificate = JudgeReliabilityCertificate(
        judge_id=judge.metadata.id,
        judge_version=judge.metadata.version,
        rubric_id=judge.rubric.id,
        rubric_version=judge.rubric.version,
        provider=judge.provider.name,
        model=judge.model,
        gold_set_size=len(gold_set),
        cohens_kappa=round(kappa, 4),
        raw_agreement=round(raw_agreement, 4),
        kappa_threshold=kappa_threshold,
        is_trusted=is_trusted,
        bias_scan=scan,
        generated_at=datetime.now(UTC),
        metadata={"abstention_rate": round(abstention_rate, 4), "scored_pairs": len(scored_pairs)},
    )
    artifact_ref = _write_certificate(certificate, output_dir)
    return certificate.model_copy(update={"artifact_ref": artifact_ref})


def fit_panel_weights(
    members: Sequence[PanelMember],
    member_scores: dict[str, list[float]],
    human_labels: Sequence[str],
    pass_threshold: float,
) -> tuple[dict[str, float], dict[tuple[str, str], float]]:
    """One-shot gold-accuracy weighting + pairwise score correlation (Phase 2 remainder §5c).

    Not a full iterative Dawid-Skene EM — a documented, defensible simplification: each member's
    weight is its own Cohen's kappa vs the gold labels (rescaled from kappa's [-1, 1] range into
    [0.05, 1.0] so no member's vote is ever fully zeroed), and each pairwise correlation is the
    Pearson correlation of the two members' per-gold-case scores — a real, computable statistic
    given every member graded the same gold set.
    """
    weights: dict[str, float] = {}
    for member in members:
        scores = member_scores.get(member.id, [])
        labels = ["pass" if s >= pass_threshold else "fail" for s in scores]
        kappa = cohens_kappa(list(human_labels), labels) if scores else 0.0
        weights[member.id] = max(0.05, (kappa + 1.0) / 2.0)

    correlations: dict[tuple[str, str], float] = {}
    for i, member_a in enumerate(members):
        for member_b in members[i + 1 :]:
            scores_a = member_scores.get(member_a.id, [])
            scores_b = member_scores.get(member_b.id, [])
            if len(scores_a) >= 2 and len(scores_a) == len(scores_b):
                correlations[(member_a.id, member_b.id)] = _pearson(scores_a, scores_b)
            else:
                correlations[(member_a.id, member_b.id)] = 0.0
    return weights, correlations


def calibrate_jury(
    jury: JuryJudge,
    gold_set: Sequence[GoldCase],
    *,
    kappa_threshold: float = 0.6,
    output_dir: str | Path,
) -> JudgeReliabilityCertificate:
    """Certify a jury: per-member kappa/bias, panel weight/correlation fitting, and the jury's
    own aggregate kappa — refitting ``jury.aggregator`` with the learned weights/correlations
    before computing the jury-level kappa, so the certificate reflects what the jury will
    actually do once calibrated. Family-excluded members never entered ``jury.active_members``,
    so they cannot pollute ``is_trusted`` — no separate self-preference check is needed here.
    """
    if not gold_set:
        raise ValueError("gold_set must be non-empty")

    member_scores: dict[str, list[float]] = {member.id: [] for member in jury.active_members}
    member_summaries: list[dict[str, Any]] = []
    for member in jury.active_members:
        member_judge = jury.member_judges[member.id]
        paired: list[tuple[str, str | None]] = []
        for gold_case in gold_set:
            result = member_judge.evaluate(gold_case.case, gold_case.target_result)
            score = result.normalized_score if result.status == "success" else None
            member_scores[member.id].append(score if score is not None else 0.0)
            paired.append(
                (gold_case.human_label, result.label if result.status == "success" else None)
            )
        scored_pairs = [(human, verdict) for human, verdict in paired if verdict is not None]
        member_kappa = (
            cohens_kappa([human for human, _ in scored_pairs], [v for _, v in scored_pairs])
            if scored_pairs
            else 0.0
        )
        member_scan = bias_scan(
            member_judge, gold_set, target_model_family=jury.target_model_family
        )
        member_summaries.append(
            {
                "member_id": member.id,
                "provider": member.provider,
                "model": member.model,
                "cohens_kappa": round(member_kappa, 4),
                "bias_scan": member_scan,
            }
        )

    human_labels = [gold_case.human_label for gold_case in gold_set]
    weights, correlations = fit_panel_weights(
        jury.active_members, member_scores, human_labels, jury.rubric.pass_threshold
    )
    jury.aggregator = CorrelationAwareAggregator(
        jury.active_members, weights=weights, correlations=correlations
    )

    jury_paired: list[tuple[str, str | None]] = []
    for gold_case in gold_set:
        jury_result = jury.evaluate(gold_case.case, gold_case.target_result)
        jury_paired.append(
            (
                gold_case.human_label,
                jury_result.label if jury_result.status == "success" else None,
            )
        )
    jury_scored = [(human, verdict) for human, verdict in jury_paired if verdict is not None]
    if jury_scored:
        jury_kappa = cohens_kappa(
            [human for human, _ in jury_scored], [verdict for _, verdict in jury_scored]
        )
        jury_raw_agreement = sum(1 for human, verdict in jury_scored if human == verdict) / len(
            jury_scored
        )
    else:
        jury_kappa = 0.0
        jury_raw_agreement = 0.0
    jury_abstention_rate = 1.0 - (len(jury_scored) / len(gold_set))

    pair_correlations = list(correlations.values())
    mean_correlation = statistics.fmean(pair_correlations) if pair_correlations else 0.0
    effective_n = correlation_effective_n(len(jury.active_members), mean_correlation)

    is_trusted = bool(jury_scored) and jury_kappa >= kappa_threshold

    certificate = JudgeReliabilityCertificate(
        judge_id=jury.metadata.id,
        judge_version=jury.metadata.version,
        rubric_id=jury.rubric.id,
        rubric_version=jury.rubric.version,
        provider="jury",
        model=",".join(member.model for member in jury.active_members),
        gold_set_size=len(gold_set),
        cohens_kappa=round(jury_kappa, 4),
        raw_agreement=round(jury_raw_agreement, 4),
        kappa_threshold=kappa_threshold,
        is_trusted=is_trusted,
        bias_scan={
            "excluded_member_count": len(jury.excluded_members),
            "excluded_member_ids": [member.id for member in jury.excluded_members],
        },
        members=member_summaries,
        correlation_summary={
            "pairs": [
                {"a": a, "b": b, "correlation": round(correlation, 4)}
                for (a, b), correlation in correlations.items()
            ],
            "mean_pairwise_correlation": round(mean_correlation, 4),
        },
        effective_independent_judges=round(effective_n, 4),
        generated_at=datetime.now(UTC),
        metadata={
            "abstention_rate": round(jury_abstention_rate, 4),
            "scored_pairs": len(jury_scored),
        },
    )
    artifact_ref = _write_certificate(certificate, output_dir)
    return certificate.model_copy(update={"artifact_ref": artifact_ref})


def build_untrusted_finding(
    certificate: JudgeReliabilityCertificate, *, run_id: RunId | None = None
) -> Finding | None:
    """A ``Finding`` surfacing why a certificate is untrusted, or ``None`` if it is trusted."""
    if certificate.is_trusted:
        return None
    reasons = []
    if certificate.cohens_kappa < certificate.kappa_threshold:
        reasons.append(
            f"Cohen's kappa {certificate.cohens_kappa:.2f} below threshold "
            f"{certificate.kappa_threshold:.2f}"
        )
    if certificate.bias_scan.get("self_preference_flag"):
        reasons.append("judge and target share a model family (self-preference constraint)")
    if not reasons:
        reasons.append("judge reliability certificate did not pass calibration")
    return Finding(
        id=FindingId(f"finding_{uuid4().hex[:12]}"),
        run_id=run_id or RunId("calibration"),
        evaluator_id=certificate.judge_id,
        severity=RiskLevel.HIGH,
        title="Judge reliability certificate is untrusted",
        description="; ".join(reasons),
        evidence_refs=[certificate.artifact_ref.uri] if certificate.artifact_ref else [],
        tags=["judge_calibration", "untrusted_judge"],
        created_at=datetime.now(UTC),
        metadata={"rubric_id": certificate.rubric_id, "rubric_version": certificate.rubric_version},
    )


__all__ = [
    "GoldCase",
    "load_gold_set",
    "cohens_kappa",
    "check_self_preference",
    "bias_scan",
    "calibrate_judge",
    "fit_panel_weights",
    "calibrate_jury",
    "build_untrusted_finding",
]
