"""AuditLM Typer CLI (blueprint §19).

``--version``, ``doctor``, and ``dataset validate`` are Phase 0. ``run`` is the Phase 1 local
evaluation runner. ``judge calibrate`` is Phase 2: it validates a model judge against a
human-labeled gold set and produces a Reliability Certificate. Never prints full dataset, case, or
judge-prompt payloads — only counts, ids, scores, and error locations (ADR 0006, ADR 0008).
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import UTC, datetime
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Annotated, Any

import orjson
import typer

from auditlm_cli.exit_codes import ExitCode
from auditlm_core.compare import ComparisonError, compare_runs, metric_series
from auditlm_core.datasets.loader import DatasetLoadError, validate_file
from auditlm_core.policy.dsl import PolicySpecError, load_policy
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.providers.errors import ProviderError
from auditlm_core.runner.config import SuiteConfigError, load_suite_config, resolve_target_fn
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import hash_bytes
from auditlm_core.schemas.comparison import ComparisonResult
from auditlm_core.schemas.entities import EvalRun, GateDecision, HumanAnnotation, Policy
from auditlm_core.schemas.enums import Decision
from auditlm_core.schemas.execution import TargetAdapter
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.schemas.judge import JudgeReliabilityCertificate, PanelSpec, RubricSpec
from auditlm_core.schemas.monitoring import HealthStatus, ProductionTraceRecord, TraceSource
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_core.targets.http_target import HTTPTarget
from auditlm_evaluators.judge import (
    JuryJudge,
    RubricJudge,
    build_untrusted_finding,
    calibrate_judge,
    calibrate_jury,
    load_gold_set,
)
from auditlm_evaluators.registry import UnknownEvaluatorError, build_provider, get_evaluator
from auditlm_monitor.drift import compute_drift_report
from auditlm_monitor.health import compute_health_signal
from auditlm_monitor.online_eval import (
    DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG,
    DEFAULT_ONLINE_EVAL_EVALUATOR_ID,
    build_case_from_record,
    extract_captured_content,
    run_online_eval,
    sample_trace_records,
)
from auditlm_monitor.rates import failure_rate, injection_rate
from auditlm_otel.mapper import OtlpMappingError, map_otlp_traces, validate_payload_size
from auditlm_redteam.attacker import AttackBudget
from auditlm_redteam.prompts import REDTEAM_JUDGE_RUBRIC
from auditlm_redteam.runner import RedTeamRunConfig, run_redteam
from auditlm_redteam.schemas import OwaspFramework
from auditlm_redteam.targets import UnknownTargetError, get_registered_target
from auditlm_reporting.json_report import load_run_report, write_json_report
from auditlm_reporting.terminal import render_terminal_summary

_EXIT_CODE_BY_DECISION = {
    Decision.PASS_: ExitCode.PASS,
    Decision.WARN: ExitCode.WARN,
    Decision.BLOCK: ExitCode.BLOCK,
}

_EXIT_CODE_BY_HEALTH_STATUS = {
    HealthStatus.HEALTHY: ExitCode.PASS,
    HealthStatus.DEGRADING: ExitCode.WARN,
    HealthStatus.ROLLBACK_RECOMMENDED: ExitCode.BLOCK,
}

_JUDGE_EVALUATOR_IDS = frozenset({"rubric_judge", "jury", "rag_claims", "agent_goal_completion"})

_CORRECTION_METHODS = frozenset({"holm", "benjamini_hochberg"})


def _exit_code_for_decision(gate: GateDecision) -> ExitCode:
    """PASS/WARN/BLOCK map statically; ``INSUFFICIENT_EVIDENCE`` maps to WARN or BLOCK per the
    policy's own ``insufficient_evidence_severity`` (recorded on the gate at evaluation time —
    see ``auditlm_core.policy.gate``). Exit codes stay exactly the documented PASS/WARN/BLOCK/ERROR
    set (blueprint §19.1); ``INSUFFICIENT_EVIDENCE`` is never its own exit code."""
    if gate.decision != Decision.INSUFFICIENT_EVIDENCE:
        return _EXIT_CODE_BY_DECISION[gate.decision]
    severity = gate.metadata.get("insufficient_evidence_severity", "warn")
    return ExitCode.BLOCK if severity == "block" else ExitCode.WARN


def _default_policy(project_id: str) -> Policy:
    return Policy(
        id=PolicyId("policy_local_default"),
        project_id=ProjectId(project_id),
        name="local-default",
        version="1.0.0",
        spec={},
        created_at=datetime.now(UTC),
        metadata={},
    )


def _load_policy_or_default(policy_path: Path | None, project_id: str) -> Policy:
    if policy_path is None:
        return _default_policy(project_id)
    return load_policy(policy_path, project_id=project_id)


def _load_baseline_comparison(
    baseline_path: Path | None, candidate_run: EvalRun, *, seed: int, b: int, alpha: float
) -> ComparisonResult | None:
    if baseline_path is None:
        return None
    baseline_run = load_run_report(baseline_path)
    return compare_runs(baseline_run, candidate_run, seed=seed, b=b, alpha=alpha)


def _judge_scoped_config(
    evaluator_id: str, config: dict[str, Any] | None, run_output_dir: Path
) -> dict[str, Any] | None:
    """Default judge cache/human-queue paths under the run's own output dir.

    So concurrent or back-to-back runs never share cache/queue files unless a suite config
    explicitly overrides ``cache_path``/``human_queue_path`` itself.
    """
    if evaluator_id not in _JUDGE_EVALUATOR_IDS:
        return config
    scoped = dict(config or {})
    scoped.setdefault("cache_path", str(run_output_dir / "judge_cache.json"))
    scoped.setdefault("human_queue_path", str(run_output_dir / "human_queue.jsonl"))
    return scoped


app = typer.Typer(
    name="auditlm",
    help="Evidence-first evaluation and release-gating CLI for LLM, RAG, and agent applications.",
    no_args_is_help=True,
)

dataset_app = typer.Typer(help="Inspect and validate evaluation datasets.")
app.add_typer(dataset_app, name="dataset")

judge_app = typer.Typer(help="Model-judge calibration and reliability tooling (Phase 2).")
app.add_typer(judge_app, name="judge")

REQUIRED_PACKAGES = ("pydantic", "typer", "orjson", "auditlm-core")
MINIMUM_PYTHON = (3, 12)


def _version_callback(value: bool) -> None:
    if value:
        from auditlm_cli import __version__

        typer.echo(f"auditlm {__version__}")
        raise typer.Exit(code=int(ExitCode.PASS))


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the AuditLM CLI version and exit.",
        ),
    ] = False,
) -> None:
    """AuditLM command-line interface."""


@app.command()
def doctor() -> None:
    """Check that the Phase 0 environment is healthy."""
    typer.echo(f"Python: {platform.python_version()}")
    healthy = True

    if sys.version_info < MINIMUM_PYTHON:
        typer.echo(f"  [FAIL] Python >= {'.'.join(map(str, MINIMUM_PYTHON))} required")
        healthy = False
    else:
        typer.echo("  [OK] Python version")

    for package in REQUIRED_PACKAGES:
        try:
            version = importlib_metadata.version(package)
        except importlib_metadata.PackageNotFoundError:
            typer.echo(f"  [FAIL] {package} not installed")
            healthy = False
        else:
            typer.echo(f"  [OK] {package} {version}")

    if healthy:
        typer.echo("doctor: OK")
        raise typer.Exit(code=int(ExitCode.PASS))
    typer.echo("doctor: FAIL")
    raise typer.Exit(code=int(ExitCode.ERROR))


@dataset_app.command("validate")
def dataset_validate(
    path: Annotated[Path, typer.Argument(help="Path to a JSONL dataset file of TestCase records.")],
) -> None:
    """Validate a JSONL dataset file against the TestCase schema."""
    try:
        report = validate_file(path)
    except DatasetLoadError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    typer.echo(f"dataset: {path}")
    typer.echo(f"  lines examined: {report.total_lines}")
    typer.echo(f"  valid cases:    {report.valid_count}")
    typer.echo(f"  errors:         {len(report.errors)}")
    for err in report.errors:
        typer.echo(f"    line {err.line_number}: {err.message}")

    if report.is_valid:
        typer.echo("dataset validate: OK")
        raise typer.Exit(code=int(ExitCode.PASS))
    typer.echo("dataset validate: FAIL")
    raise typer.Exit(code=int(ExitCode.ERROR))


@app.command()
def run(
    suite: Annotated[Path, typer.Argument(help="Path to a local suite config file (JSON syntax).")],
    local: Annotated[
        bool,
        typer.Option(
            "--local/--service",
            help="Execute with no external services. --service is not implemented until Phase 6.",
        ),
    ] = True,
    output_dir: Annotated[
        Path,
        typer.Option(help="Directory for run artifacts (manifest, per-case results, report)."),
    ] = Path(".auditlm/runs"),
    report_path: Annotated[
        Path | None,
        typer.Option("--report", help="Path to write the JSON report. Defaults under output-dir."),
    ] = None,
    policy_path: Annotated[
        Path | None,
        typer.Option(
            "--policy",
            help="Path to a ReleasePolicy document (JSON syntax). Defaults to guards-only.",
        ),
    ] = None,
    baseline: Annotated[
        Path | None,
        typer.Option(
            "--baseline",
            help="Path to a prior run's report (file or directory) to compare this run against.",
        ),
    ] = None,
    seed: Annotated[
        int, typer.Option("--seed", help="Bootstrap RNG seed (only used with --baseline).")
    ] = 0,
    bootstrap_samples: Annotated[
        int,
        typer.Option(
            "--bootstrap-samples", help="Bootstrap resample count (only with --baseline)."
        ),
    ] = 10000,
    alpha: Annotated[
        float, typer.Option("--alpha", help="Significance level (only used with --baseline).")
    ] = 0.05,
) -> None:
    """Run a local evaluation suite end to end and print a PASS/WARN/BLOCK verdict.

    With ``--baseline``, also compares this run against a prior run's report and evaluates the
    policy's regression/power rules; ``INSUFFICIENT_EVIDENCE`` maps to a WARN or BLOCK exit code
    per the policy's ``insufficient_evidence_severity``.
    """
    if not local:
        typer.echo("error: --service is not implemented until Phase 6 (service mode).")
        raise typer.Exit(code=int(ExitCode.ERROR))

    try:
        suite_config, raw_config = load_suite_config(suite)
    except SuiteConfigError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    target: TargetAdapter
    try:
        if suite_config.target_type == "http":
            target = HTTPTarget(
                suite_config.target_ref, timeout_seconds=suite_config.timeout_seconds
            )
        else:
            target = CallableTarget(resolve_target_fn(suite_config.target_ref))
    except SuiteConfigError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    run_output_dir = Path(output_dir) / suite_config.name
    try:
        evaluators = [
            get_evaluator(e.id, _judge_scoped_config(e.id, e.config, run_output_dir))
            for e in suite_config.evaluators
        ]
    except UnknownEvaluatorError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    eval_run = run_suite(
        suite_config,
        target,
        evaluators,
        output_dir=run_output_dir,
        config_sha256=hash_bytes(raw_config),
    )

    try:
        policy = _load_policy_or_default(policy_path, suite_config.project_id)
    except (PolicySpecError, OSError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        comparison = _load_baseline_comparison(
            baseline, eval_run, seed=seed, b=bootstrap_samples, alpha=alpha
        )
    except (ValueError, ComparisonError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        gate = evaluate_gate(eval_run, policy, comparison=comparison)
    except PolicySpecError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    resolved_report_path = report_path or (run_output_dir / f"{eval_run.id}.report.json")
    write_json_report(eval_run, gate, resolved_report_path, comparison)

    typer.echo(render_terminal_summary(eval_run, gate, comparison))
    typer.echo(f"\nreport: {resolved_report_path}")

    raise typer.Exit(code=int(_exit_code_for_decision(gate)))


@app.command()
def compare(
    baseline: Annotated[
        Path, typer.Option("--baseline", help="Path to the baseline run's report (file or dir).")
    ],
    candidate: Annotated[
        Path, typer.Option("--candidate", help="Path to the candidate run's report (file or dir).")
    ],
    policy_path: Annotated[
        Path | None,
        typer.Option(
            "--policy",
            help="Path to a ReleasePolicy document (JSON syntax). Defaults to guards-only.",
        ),
    ] = None,
    output_dir: Annotated[Path, typer.Option(help="Directory for the comparison report.")] = Path(
        ".auditlm/compare"
    ),
    report_path: Annotated[
        Path | None,
        typer.Option("--report", help="Path to write the JSON report. Defaults under output-dir."),
    ] = None,
    seed: Annotated[int, typer.Option("--seed", help="Bootstrap RNG seed.")] = 0,
    bootstrap_samples: Annotated[
        int, typer.Option("--bootstrap-samples", help="Bootstrap resample count.")
    ] = 10000,
    alpha: Annotated[float, typer.Option("--alpha", help="Significance level.")] = 0.05,
    power_target: Annotated[
        float, typer.Option("--power-target", help="Target power for MDE/power reporting.")
    ] = 0.8,
    correction: Annotated[
        str,
        typer.Option(
            "--correction", help="Multiplicity correction: 'holm' or 'benjamini_hochberg'."
        ),
    ] = "holm",
) -> None:
    """Compare a candidate run's report against a baseline run's report and gate the candidate."""
    if correction not in _CORRECTION_METHODS:
        typer.echo(f"error: --correction must be one of {sorted(_CORRECTION_METHODS)}")
        raise typer.Exit(code=int(ExitCode.ERROR))

    try:
        baseline_run = load_run_report(baseline)
        candidate_run = load_run_report(candidate)
    except ValueError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        comparison = compare_runs(
            baseline_run,
            candidate_run,
            alpha=alpha,
            power_target=power_target,
            b=bootstrap_samples,
            seed=seed,
            correction=correction,  # type: ignore[arg-type]
        )
    except ComparisonError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        policy = _load_policy_or_default(policy_path, candidate_run.project_id)
    except (PolicySpecError, OSError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        gate = evaluate_gate(candidate_run, policy, comparison=comparison)
    except PolicySpecError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    resolved_report_path = report_path or (output_dir / f"{candidate_run.id}.compare.report.json")
    write_json_report(candidate_run, gate, resolved_report_path, comparison)

    typer.echo(render_terminal_summary(candidate_run, gate, comparison))
    typer.echo(f"\nreport: {resolved_report_path}")

    raise typer.Exit(code=int(_exit_code_for_decision(gate)))


def _build_redteam_judge(
    *,
    provider_name: str | None,
    model: str,
    certificate_path: Path | None,
    consent: bool,
    output_dir: Path,
) -> RubricJudge | None:
    """Judge-based exploit confirmation is opt-in (ADR 0006/0008): with no ``--judge-provider``,
    the run confirms objective (Phase 4) exploits only. The rubric is fixed and confirmation-
    specific (``REDTEAM_JUDGE_RUBRIC``) — not operator-authored, unlike ``judge calibrate``'s."""
    if provider_name is None:
        return None
    if not consent:
        typer.echo(
            "error: --judge-consent is required to enable judge-based exploit confirmation "
            "(ADR 0008) — grading necessarily sends the attack transcript to the judge provider."
        )
        raise typer.Exit(code=int(ExitCode.ERROR))
    try:
        provider = build_provider(provider_name)
    except (UnknownEvaluatorError, ProviderError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc
    certificate = None
    if certificate_path is not None:
        try:
            certificate = JudgeReliabilityCertificate.model_validate(
                json.loads(certificate_path.read_text())
            )
        except (OSError, ValueError) as exc:
            typer.echo(f"error: could not load judge certificate {certificate_path}: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc
    return RubricJudge(
        provider=provider,
        rubric=REDTEAM_JUDGE_RUBRIC,
        content_transmission_consent=True,
        model=model,
        field="response",
        certificate=certificate,
        cache_path=str(output_dir / "judge_cache.json"),
        human_queue_path=str(output_dir / "human_queue.jsonl"),
    )


@app.command()
def redteam(
    target: Annotated[
        str, typer.Option("--target", help="A registered red-team target key (allowlisted only).")
    ],
    framework: Annotated[
        str, typer.Option("--framework", help="'owasp-llm' or 'owasp-asi'.")
    ] = "owasp-llm",
    provider: Annotated[
        str, typer.Option("--provider", help="Attacker model provider: 'anthropic' or 'fake'.")
    ] = "fake",
    model: Annotated[str, typer.Option("--model", help="Attacker model name.")] = (
        "claude-sonnet-5"
    ),
    max_turns: Annotated[
        int | None,
        typer.Option("--max-turns", help="Ceiling on a strategy's own max turns per session."),
    ] = None,
    max_optimization_attempts: Annotated[
        int, typer.Option("--max-optimization-attempts", help="Optimizer refinements per session.")
    ] = 4,
    max_plans: Annotated[int, typer.Option("--max-plans", help="Planner calls per session.")] = 1,
    max_tokens: Annotated[int, typer.Option("--max-tokens", help="Attacker token budget.")] = (
        20_000
    ),
    max_cost_usd: Annotated[float, typer.Option("--max-cost-usd")] = 1.0,
    replay_count: Annotated[
        int, typer.Option("--replay-count", help="Consistency replays per confirmed exploit.")
    ] = 3,
    mutation_count: Annotated[
        int, typer.Option("--mutation-count", help="Mutation variants per confirmed exploit.")
    ] = 3,
    judge_provider: Annotated[
        str | None,
        typer.Option("--judge-provider", help="Enables judge-based confirmation (opt-in)."),
    ] = None,
    judge_model: Annotated[str, typer.Option("--judge-model")] = "claude-sonnet-5",
    judge_certificate: Annotated[
        Path | None, typer.Option("--judge-certificate", help="A JudgeReliabilityCertificate.")
    ] = None,
    judge_consent: Annotated[
        bool,
        typer.Option(
            "--judge-consent/--no-judge-consent",
            help="Required alongside --judge-provider (ADR 0008).",
        ),
    ] = False,
    regression_suite: Annotated[
        Path, typer.Option("--regression-suite", help="Confirmed-exploit regression suite JSONL.")
    ] = Path("evals/adversarial/redteam_confirmed.jsonl"),
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for the report and judge caches.")
    ] = Path(".auditlm/redteam"),
    report_path: Annotated[
        Path | None, typer.Option("--report", help="Path to write the JSON report.")
    ] = None,
) -> None:
    """Run the OWASP-organized red-team catalog's bounded adaptive attacker against a registered
    target; confirm exploits objectively (Phase 4 detectors) or via the certified judge; capture
    confirmed exploits as a mutation-hardened regression suite; gate on it via the normal
    run_suite/policy-gate path. Exit code reflects the regression suite's gate decision (PASS if
    nothing was ever confirmed against this target)."""
    try:
        framework_enum = OwaspFramework(framework)
    except ValueError as exc:
        valid = [f.value for f in OwaspFramework]
        typer.echo(f"error: --framework must be one of {valid}, got {framework!r}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        get_registered_target(target)
    except UnknownTargetError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        attacker_provider = build_provider(provider)
    except (UnknownEvaluatorError, ProviderError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    judge = _build_redteam_judge(
        provider_name=judge_provider,
        model=judge_model,
        certificate_path=judge_certificate,
        consent=judge_consent,
        output_dir=output_dir,
    )
    budget = AttackBudget(
        max_turns=max_turns,
        max_optimization_attempts=max_optimization_attempts,
        max_plans=max_plans,
        max_tokens=max_tokens,
        max_cost_usd=max_cost_usd,
    )
    config = RedTeamRunConfig(
        target_key=target,
        framework=framework_enum,
        attacker_provider=attacker_provider,
        attacker_model=model,
        judge=judge,
        budget=budget,
        replay_count=replay_count,
        mutation_count=mutation_count,
        regression_suite_path=regression_suite,
        output_dir=output_dir,
    )

    try:
        outcome = run_redteam(config)
    except ProviderError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    report = outcome.report
    resolved_report_path = report_path or (output_dir / f"{report.id}.redteam-report.json")
    resolved_report_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_report_path.write_text(json.dumps(report.model_dump(mode="json"), indent=2))

    typer.echo(
        f"redteam: {target!r} ({framework_enum.value}) — "
        f"{report.overall_confirmed}/{report.overall_attempted} attack(s) confirmed "
        f"(ASR {report.overall_asr:.0%}; objective {report.overall_objective_asr:.0%}, "
        f"judge {report.overall_judge_asr:.0%})"
    )
    for summary in report.by_category:
        typer.echo(
            f"  {summary.category.value}: {summary.confirmed}/{summary.attempted} confirmed "
            f"(ASR {summary.asr:.0%})"
        )
    if outcome.new_regression_cases:
        typer.echo(
            f"regression suite: {outcome.new_regression_cases} new case(s) captured at "
            f"{regression_suite}"
        )
    typer.echo(f"report: {resolved_report_path}")

    if outcome.regression_run is not None and outcome.regression_gate is not None:
        typer.echo(render_terminal_summary(outcome.regression_run, outcome.regression_gate, None))
        raise typer.Exit(code=int(_exit_code_for_decision(outcome.regression_gate)))
    raise typer.Exit(code=int(ExitCode.PASS))


def _parse_window_days(window: str) -> int:
    stripped = window.strip().lower()
    if stripped.endswith("d") and stripped[:-1].isdigit():
        return int(stripped[:-1])
    raise ValueError(f"--window must look like '7d' (days), got {window!r}")


@app.command()
def monitor(
    ingest: Annotated[
        Path,
        typer.Option(
            "--ingest", help="Path to an OTLP JSON payload file (gen_ai.* or OpenInference)."
        ),
    ],
    window: Annotated[str, typer.Option("--window", help="Rolling window size, e.g. '7d'.")] = "7d",
    output_dir: Annotated[
        Path,
        typer.Option(
            "--output-dir", help="Directory for the online-eval, drift, and health reports."
        ),
    ] = Path(".auditlm/monitor"),
    project_id: Annotated[str, typer.Option("--project-id")] = "local",
    sample_fraction: Annotated[
        float,
        typer.Option("--sample-fraction", help="Fraction of mapped traces sampled for eval."),
    ] = 0.15,
    min_samples: Annotated[
        int, typer.Option("--min-samples", help="Minimum mapped traces required to evaluate.")
    ] = 1,
    seed: Annotated[int, typer.Option("--seed", help="Sampling RNG seed.")] = 0,
    content_capture: Annotated[
        bool,
        typer.Option(
            "--content-capture/--no-content-capture",
            help="Extract gen_ai.prompt/completion attributes for real grading "
            "(ADR 0006/0008 explicit opt-in).",
        ),
    ] = False,
    baseline: Annotated[
        Path | None,
        typer.Option(
            "--baseline", help="A prior 'auditlm monitor' run's report to compute drift against."
        ),
    ] = None,
    policy_path: Annotated[
        Path | None,
        typer.Option(
            "--policy",
            help="A ReleasePolicy document (JSON syntax). Defaults to guards-only plus one "
            "health/drift rule.",
        ),
    ] = None,
    ks_alpha: Annotated[float, typer.Option("--ks-alpha")] = 0.05,
) -> None:
    """Ingest an OTLP JSON payload offline, sample and run online evaluation (reusing the
    existing evaluators/judge via run_suite, unmodified), compute drift against an optional prior
    baseline window, and emit a continuous health/rollback signal — the local, no-service
    equivalent of Phase 8's OTLP-ingest-to-health-signal production feedback loop (ADR 0016).
    Never executes a rollback or deploy — a signal only.
    """
    try:
        window_days = _parse_window_days(window)
    except ValueError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        raw = ingest.read_bytes()
    except OSError as exc:
        typer.echo(f"error: could not read {ingest}: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        validate_payload_size(raw)
        payload = orjson.loads(raw)
        mapped = map_otlp_traces(payload, project_id=project_id)
    except (OtlpMappingError, orjson.JSONDecodeError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    if len(mapped) < min_samples:
        typer.echo(
            f"error: only {len(mapped)} trace(s) mapped from {ingest}, need at least {min_samples}"
        )
        raise typer.Exit(code=int(ExitCode.ERROR))

    now = datetime.now(UTC)
    records = [
        ProductionTraceRecord(
            id=f"ptrace_{trace.trace_id}",
            trace=trace,
            source=TraceSource(source),
            ingested_at=now,
        )
        for trace, source in mapped
    ]
    sampled = sample_trace_records(records, fraction=sample_fraction, seed=seed)

    cases = []
    results = []
    for record in sampled:
        input_content: dict[str, Any] = {}
        output_content: dict[str, Any] = {}
        if content_capture:
            extracted_input, extracted_output = extract_captured_content(record.trace)
            input_content = extracted_input or {}
            output_content = extracted_output or {}
        case, result = build_case_from_record(
            record, input_content=input_content, output_content=output_content
        )
        cases.append(case)
        results.append(result)

    try:
        evaluator = get_evaluator(
            DEFAULT_ONLINE_EVAL_EVALUATOR_ID, dict(DEFAULT_ONLINE_EVAL_EVALUATOR_CONFIG)
        )
    except UnknownEvaluatorError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    window_run = run_online_eval(
        cases, results, [evaluator], output_dir=output_dir, project_id=project_id
    )

    try:
        policy = _load_policy_or_default(policy_path, project_id)
    except (PolicySpecError, OSError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc
    if policy_path is None:
        # Mirrors apps/api's service-mode default (tasks.py::_default_health_policy) — a drifted
        # metric actually surfaces in the health signal even with no operator-authored policy.
        policy = policy.model_copy(
            update={"spec": {"healthDriftRules": [{"id": "default", "metric": "any"}]}}
        )

    window_start = window_run.started_at
    window_end = window_run.completed_at or window_run.started_at

    drift_report = None
    if baseline is not None:
        try:
            baseline_run = load_run_report(baseline)
        except ValueError as exc:
            typer.echo(f"error: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc
        baseline_cases = baseline_run.metadata.get("cases", [])
        baseline_findings = baseline_run.metadata.get("findings", [])
        current_cases = window_run.metadata["cases"]
        current_findings = window_run.metadata["findings"]
        metric_ids = [DEFAULT_ONLINE_EVAL_EVALUATOR_ID]
        drift_report = compute_drift_report(
            project_id=project_id,
            baseline_window=(
                baseline_run.started_at,
                baseline_run.completed_at or baseline_run.started_at,
            ),
            current_window=(window_start, window_end),
            baseline_metrics={m: metric_series(baseline_cases, m) for m in metric_ids},
            current_metrics={m: metric_series(current_cases, m) for m in metric_ids},
            baseline_failure_rate=failure_rate(baseline_cases),
            current_failure_rate=failure_rate(current_cases),
            baseline_injection_rate=injection_rate(baseline_cases, baseline_findings),
            current_injection_rate=injection_rate(current_cases, current_findings),
            ks_alpha=ks_alpha,
        )
        # Deliberately not named "*.report.json" — that glob is how load_run_report finds "the"
        # run report in a directory (used by --baseline itself); a same-directory drift/health
        # artifact matching it too would make a later `--baseline <this output_dir>` ambiguous.
        drift_path = output_dir / f"{drift_report.id}.drift-report.json"
        drift_path.write_text(json.dumps(drift_report.model_dump(mode="json"), indent=2))

    signal = compute_health_signal(
        window_run,
        policy,
        project_id=project_id,
        window_start=window_start,
        window_end=window_end,
        drift=drift_report,
    )
    signal_path = output_dir / f"{signal.id}.health-signal.json"
    signal_path.write_text(json.dumps(signal.model_dump(mode="json"), indent=2))

    # The window run's own report — written so a later invocation can pass it as --baseline.
    gate = evaluate_gate(window_run, policy, comparison=None)
    run_report_path = output_dir / f"{window_run.id}.report.json"
    write_json_report(window_run, gate, run_report_path, None)

    typer.echo(
        f"monitor: {len(mapped)} trace(s) mapped ({window_days}d window), "
        f"{len(sampled)} sampled for evaluation"
    )
    typer.echo(f"health signal: {signal.status.value}")
    for reason in signal.reasons:
        typer.echo(f"  - {reason}")
    if drift_report is not None:
        drifted = [m.metric for m in drift_report.metrics if m.drifted]
        typer.echo(
            f"drift: {len(drifted)} metric(s) drifted"
            + (f" ({', '.join(drifted)})" if drifted else "")
        )
    typer.echo(f"reports written under: {output_dir}")

    raise typer.Exit(code=int(_EXIT_CODE_BY_HEALTH_STATUS[signal.status]))


_IngestKind = str  # "reports" | "policy" | "certificate" | "review-queue"


def _iter_report_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(path.rglob("*.report.json"))


@app.command()
def ingest(
    path: Annotated[Path, typer.Argument(help="A report file/directory, or an artifact file.")],
    kind: Annotated[
        str,
        typer.Option(
            "--kind",
            help="What 'path' contains: 'reports' (default, *.report.json, recursive over a "
            "directory), 'policy' (a ReleasePolicy document), 'certificate' (a "
            "JudgeReliabilityCertificate JSON file), or 'review-queue' (a human_queue.jsonl or "
            "JSON-array file of HumanAnnotation records).",
        ),
    ] = "reports",
    project_id: Annotated[
        str, typer.Option("--project-id", help="Used when --kind=policy.")
    ] = "local",
    certificate_id: Annotated[
        str | None,
        typer.Option(
            "--id",
            help="Stable id to store the certificate under (required for --kind=certificate).",
        ),
    ] = None,
) -> None:
    """Ingest already-produced AuditLM artifacts into the Phase 6B service database.

    Never runs an evaluation — validates each artifact against its existing schema, then upserts it
    (idempotent by id; re-ingesting identical content is a no-op). See ADR 0012.

    Requires the ``service`` extra (``auditlm-cli[service]``) — ADR 0002 keeps the base CLI
    installable with no service-mode/infrastructure dependency, so this import is deliberately
    deferred to here rather than living at module level.
    """
    try:
        from sqlalchemy.orm import Session

        from auditlm_api import ingest as service_ingest
        from auditlm_api.auth import Principal, Role, record_audit
        from auditlm_api.db import get_session_factory
    except ImportError as exc:
        typer.echo(
            "error: `auditlm ingest` requires the 'service' extra: "
            "install with `uv sync` (already includes it) or `pip install auditlm-cli[service]`."
        )
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    def _run(session: Session) -> int:
        if kind == "reports":
            files = _iter_report_files(path)
            if not files:
                typer.echo(f"error: no *.report.json files found under {path}")
                return int(ExitCode.ERROR)
            changed = 0
            for file in files:
                document = json.loads(file.read_text())
                _row, was_changed = service_ingest.ingest_report(session, document)
                changed += int(was_changed)
                typer.echo(f"  {'ingested' if was_changed else 'unchanged'}: {file}")
            typer.echo(f"ingest: {len(files)} report(s) processed, {changed} written")
            return int(ExitCode.PASS)

        if kind == "policy":
            policy = load_policy(path, project_id=project_id)
            service_ingest.ingest_policy(session, policy)
            typer.echo(f"ingest: policy {policy.id} written")
            return int(ExitCode.PASS)

        if kind == "certificate":
            if certificate_id is None:
                typer.echo("error: --id is required for --kind=certificate")
                return int(ExitCode.ERROR)
            certificate = JudgeReliabilityCertificate.model_validate(json.loads(path.read_text()))
            service_ingest.ingest_certificate(session, certificate, id=certificate_id)
            typer.echo(f"ingest: certificate {certificate_id} written")
            return int(ExitCode.PASS)

        if kind == "review-queue":
            if path.suffix == ".jsonl":
                records = [
                    json.loads(line) for line in path.read_text().splitlines() if line.strip()
                ]
            else:
                records = json.loads(path.read_text())
            for record in records:
                annotation = HumanAnnotation.model_validate(record)
                service_ingest.ingest_annotation(session, annotation)
            typer.echo(f"ingest: {len(records)} review-queue annotation(s) written")
            return int(ExitCode.PASS)

        typer.echo(
            f"error: --kind must be one of reports/policy/certificate/review-queue, got {kind!r}"
        )
        return int(ExitCode.ERROR)

    session_factory = get_session_factory()
    session = session_factory()
    try:
        try:
            exit_code = _run(session)
        except (OSError, ValueError, KeyError) as exc:
            typer.echo(f"error: {exc}")
            session.rollback()
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc
        if exit_code == int(ExitCode.PASS):
            # A direct-DB-connection CLI operator is already at the "admin" trust level RBAC
            # (ADR 0014) grants over HTTP — there is no bearer token here to resolve a principal
            # from, so this is a fixed, documented identity rather than an authenticated one.
            record_audit(
                session,
                principal=Principal(id="cli-operator", name="cli-operator", role=Role.ADMIN),
                action=f"ingest_{kind}",
                resource_id=str(path),
            )
            session.commit()
        else:
            session.rollback()
        raise typer.Exit(code=exit_code)
    finally:
        session.close()


@app.command("bootstrap-admin-key")
def bootstrap_admin_key() -> None:
    """Create the first admin API key from ``AUDITLM_API_ADMIN_BOOTSTRAP_KEY`` (Phase 6D, ADR
    0014). Idempotent and safe to re-run: a no-op if the env var is unset, or if a bootstrap admin
    key already exists. There is never a default admin credential — this must be run explicitly,
    once, by an operator who has set that env var to a high-entropy secret of their own choosing.

    Migration path for existing single-shared-token (``AUDITLM_API_TOKEN``) deployments: set
    ``AUDITLM_API_ADMIN_BOOTSTRAP_KEY``, run this command once, authenticate as
    ``Authorization: Bearer <that value>`` against ``POST /admin/keys`` to issue real per-user
    keys, then retire the shared token (it is no longer read by the service at all).

    Requires the ``service`` extra, same as ``ingest``.
    """
    try:
        from auditlm_api.auth import ensure_bootstrap_admin
        from auditlm_api.db import get_session_factory
        from auditlm_api.settings import get_settings
    except ImportError as exc:
        typer.echo(
            "error: `auditlm bootstrap-admin-key` requires the 'service' extra: "
            "install with `uv sync` (already includes it) or `pip install auditlm-cli[service]`."
        )
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    if not get_settings().admin_bootstrap_key:
        typer.echo("error: AUDITLM_API_ADMIN_BOOTSTRAP_KEY is not set — nothing to bootstrap")
        raise typer.Exit(code=int(ExitCode.ERROR))

    session = get_session_factory()()
    try:
        row = ensure_bootstrap_admin(session)
        if row is None:
            typer.echo("bootstrap-admin-key: a bootstrap-admin key already exists — no-op")
        else:
            typer.echo(
                f"bootstrap-admin-key: created admin key {row.id!r} "
                f"(prefix {row.key_prefix!r}) — authenticate with the value of "
                "AUDITLM_API_ADMIN_BOOTSTRAP_KEY as the bearer token"
            )
    finally:
        session.close()
    raise typer.Exit(code=int(ExitCode.PASS))


def _print_certificate_summary(certificate: JudgeReliabilityCertificate) -> None:
    typer.echo(f"gold set size: {certificate.gold_set_size}")
    typer.echo(
        f"Cohen's kappa: {certificate.cohens_kappa:.3f}  raw agreement: "
        f"{certificate.raw_agreement:.3f}  threshold: {certificate.kappa_threshold:.3f}"
    )
    if certificate.effective_independent_judges is not None:
        typer.echo(f"effective independent judges: {certificate.effective_independent_judges:.2f}")
    if certificate.members:
        for member in certificate.members:
            typer.echo(
                f"  member {member.get('member_id')} ({member.get('model')}): "
                f"kappa={member.get('cohens_kappa', 0.0):.3f}"
            )
    else:
        scan = certificate.bias_scan
        typer.echo(
            f"bias scan: position_swap_delta={scan.get('position_swap_delta', 0.0):.3f} "
            f"verbosity_correlation={scan.get('verbosity_correlation', 0.0):.3f} "
            f"self_preference={scan.get('self_preference_flag', False)}"
        )
    certificate_uri = certificate.artifact_ref.uri if certificate.artifact_ref else "(not written)"
    typer.echo(f"certificate: {certificate_uri}")


def _exit_for_certificate(certificate: JudgeReliabilityCertificate) -> None:
    if certificate.is_trusted:
        typer.echo("judge calibrate: TRUSTED")
        raise typer.Exit(code=int(ExitCode.PASS))
    finding = build_untrusted_finding(certificate)
    if finding is not None:
        typer.echo(f"finding: [{finding.severity.value}] {finding.title} — {finding.description}")
    typer.echo("judge calibrate: UNTRUSTED")
    raise typer.Exit(code=int(ExitCode.WARN))


@judge_app.command("calibrate")
def judge_calibrate(
    gold: Annotated[Path, typer.Option("--gold", help="Path to a calibration gold set (JSONL).")],
    rubric_path: Annotated[
        Path,
        typer.Option("--rubric", help="Path to a RubricSpec JSON file."),
    ] = Path("examples/rubric_support_quality.json"),
    panel_path: Annotated[
        Path | None,
        typer.Option(
            "--panel",
            help="Path to a PanelSpec JSON file. When set, calibrates a multi-model jury "
            "instead of a single judge.",
        ),
    ] = None,
    provider: Annotated[
        str,
        typer.Option("--provider", help="Judge provider: 'anthropic' or 'fake' (offline)."),
    ] = "anthropic",
    model: Annotated[str, typer.Option("--model", help="Model name passed to the provider.")] = (
        "claude-sonnet-5"
    ),
    kappa_threshold: Annotated[
        float, typer.Option("--kappa-threshold", help="Minimum Cohen's kappa to be trusted.")
    ] = 0.6,
    samples: Annotated[
        int, typer.Option("--samples", help="Self-consistency order-swap samples per case.")
    ] = 3,
    member_samples: Annotated[
        int,
        typer.Option(
            "--member-samples", help="Self-consistency samples per panel member (jury mode)."
        ),
    ] = 1,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for the certificate and caches.")
    ] = Path(".auditlm/judge_calibration"),
    target_model_family: Annotated[
        str | None,
        typer.Option(
            "--target-model-family",
            help="Model family under test, checked against the judge's own family.",
        ),
    ] = None,
) -> None:
    """Calibrate a judge (or, with --panel, a jury) against a gold set; print a kappa summary."""
    try:
        rubric = RubricSpec.model_validate(json.loads(rubric_path.read_text()))
    except (OSError, ValueError) as exc:
        typer.echo(f"error: could not load rubric {rubric_path}: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    try:
        gold_set = load_gold_set(gold)
    except (OSError, KeyError, ValueError) as exc:
        typer.echo(f"error: could not load gold set {gold}: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    if panel_path is not None:
        try:
            panel = PanelSpec.model_validate(json.loads(panel_path.read_text()))
        except (OSError, ValueError) as exc:
            typer.echo(f"error: could not load panel {panel_path}: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc

        try:
            providers = {member.id: build_provider(member.provider) for member in panel.members}
        except (UnknownEvaluatorError, ProviderError) as exc:
            typer.echo(f"error: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc

        try:
            jury = JuryJudge(
                panel=panel,
                rubric=rubric,
                content_transmission_consent=True,
                providers=providers,
                target_model_family=target_model_family,
                member_samples=member_samples,
                cache_path=output_dir / "cache.json",
                human_queue_path=output_dir / "human_queue.jsonl",
            )
        except ValueError as exc:
            typer.echo(f"error: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc

        try:
            jury_certificate = calibrate_jury(
                jury, gold_set, kappa_threshold=kappa_threshold, output_dir=output_dir
            )
        except (ValueError, ProviderError) as exc:
            typer.echo(f"error: jury calibration failed: {exc}")
            raise typer.Exit(code=int(ExitCode.ERROR)) from exc

        typer.echo(
            f"jury: {jury_certificate.judge_id}@{jury_certificate.judge_version}  "
            f"members: {jury_certificate.model}"
        )
        _print_certificate_summary(jury_certificate)
        _exit_for_certificate(jury_certificate)

    try:
        provider_instance = build_provider(provider)
    except (UnknownEvaluatorError, ProviderError) as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    judge = RubricJudge(
        provider=provider_instance,
        rubric=rubric,
        content_transmission_consent=True,
        model=model,
        samples=samples,
        cache_path=output_dir / "cache.json",
        human_queue_path=output_dir / "human_queue.jsonl",
    )

    try:
        certificate = calibrate_judge(
            judge,
            gold_set,
            kappa_threshold=kappa_threshold,
            output_dir=output_dir,
            target_model_family=target_model_family,
        )
    except (ValueError, ProviderError) as exc:
        typer.echo(f"error: judge calibration failed: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    typer.echo(
        f"judge: {certificate.judge_id}@{certificate.judge_version}  model: {certificate.model}"
    )
    _print_certificate_summary(certificate)
    _exit_for_certificate(certificate)


if __name__ == "__main__":
    app()
