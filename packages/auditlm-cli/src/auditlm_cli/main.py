"""AuditLM Typer CLI (blueprint §19).

``--version``, ``doctor``, and ``dataset validate`` are Phase 0. ``run`` is the Phase 1 local
evaluation runner — it executes a suite end to end and exits with the gate's PASS/WARN/BLOCK exit
code. Never prints full dataset or case payloads — only counts, ids, and error locations
(ADR 0006).
"""

from __future__ import annotations

import platform
import sys
from datetime import UTC, datetime
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Annotated

import typer

from auditlm_cli.exit_codes import ExitCode
from auditlm_core.datasets.loader import DatasetLoadError, validate_file
from auditlm_core.policy.gate import evaluate_gate
from auditlm_core.runner.config import SuiteConfigError, load_suite_config, resolve_target_fn
from auditlm_core.runner.local import run_suite
from auditlm_core.runner.manifest import hash_bytes
from auditlm_core.schemas.entities import Policy
from auditlm_core.schemas.enums import Decision
from auditlm_core.schemas.execution import TargetAdapter
from auditlm_core.schemas.ids import PolicyId, ProjectId
from auditlm_core.targets.callable_target import CallableTarget
from auditlm_core.targets.http_target import HTTPTarget
from auditlm_evaluators.registry import UnknownEvaluatorError, get_evaluator
from auditlm_reporting.json_report import write_json_report
from auditlm_reporting.terminal import render_terminal_summary

_EXIT_CODE_BY_DECISION = {
    Decision.PASS_: ExitCode.PASS,
    Decision.WARN: ExitCode.WARN,
    Decision.BLOCK: ExitCode.BLOCK,
}

app = typer.Typer(
    name="auditlm",
    help="Evidence-first evaluation and release-gating CLI for LLM, RAG, and agent applications.",
    no_args_is_help=True,
)

dataset_app = typer.Typer(help="Inspect and validate evaluation datasets.")
app.add_typer(dataset_app, name="dataset")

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
) -> None:
    """Run a local evaluation suite end to end and print a PASS/WARN/BLOCK verdict."""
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

    try:
        evaluators = [get_evaluator(e.id, e.config) for e in suite_config.evaluators]
    except UnknownEvaluatorError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(code=int(ExitCode.ERROR)) from exc

    run_output_dir = Path(output_dir) / suite_config.name
    eval_run = run_suite(
        suite_config,
        target,
        evaluators,
        output_dir=run_output_dir,
        config_sha256=hash_bytes(raw_config),
    )

    policy = Policy(
        id=PolicyId("policy_local_default"),
        project_id=ProjectId(suite_config.project_id),
        name="local-default",
        version="1.0.0",
        spec={},
        created_at=datetime.now(UTC),
        metadata={},
    )
    gate = evaluate_gate(eval_run, policy)

    resolved_report_path = report_path or (run_output_dir / f"{eval_run.id}.report.json")
    write_json_report(eval_run, gate, resolved_report_path)

    typer.echo(render_terminal_summary(eval_run, gate))
    typer.echo(f"\nreport: {resolved_report_path}")

    raise typer.Exit(code=int(_EXIT_CODE_BY_DECISION[gate.decision]))


if __name__ == "__main__":
    app()
