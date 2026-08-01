"""End-to-end CLI test for `auditlm monitor` (Phase 8 §9/§10): the literal task acceptance
command — ingest a sample OTLP payload, run online eval, produce a drift + health report,
offline/mocked, no network, no service required.
"""

from __future__ import annotations

import json
from pathlib import Path

import orjson
from typer.testing import CliRunner

from auditlm_cli.exit_codes import ExitCode
from auditlm_cli.main import app

runner = CliRunner()
REPO_ROOT = Path(__file__).parents[2]
SAMPLE_TRACES_PATH = REPO_ROOT / "examples" / "otlp" / "sample_traces.json"


class TestMonitorCommand:
    def test_ingests_and_produces_a_health_signal(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            ["monitor", "--ingest", str(SAMPLE_TRACES_PATH), "--output-dir", str(tmp_path)],
        )
        # Exit code WARN: the default rubric_judge has no configured Reliability Certificate, so
        # the pre-existing untrusted-judge guard caps the decision — expected, not a defect (see
        # apps/api/tests/test_monitor_cycle_task.py's identical note).
        assert result.exit_code == int(ExitCode.WARN)
        assert "health signal: degrading" in result.stdout

        health_files = list(tmp_path.glob("*.health-signal.json"))
        assert len(health_files) == 1
        signal = json.loads(health_files[0].read_text())
        assert signal["status"] == "degrading"
        assert signal["drift_report_id"] is None  # no --baseline supplied

        run_files = list(tmp_path.glob("*.report.json"))
        assert len(run_files) == 1  # exactly one — no naming collision with the health/drift files

    def test_missing_ingest_file_is_a_clean_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(tmp_path / "does-not-exist.json"),
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "error:" in result.stdout

    def test_invalid_window_is_a_clean_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(SAMPLE_TRACES_PATH),
                "--window",
                "not-a-window",
                "--output-dir",
                str(tmp_path),
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "--window" in result.stdout

    def test_invalid_otlp_payload_is_a_clean_error(self, tmp_path: Path) -> None:
        bad_payload = tmp_path / "bad.json"
        bad_payload.write_text(json.dumps({"not_resource_spans": []}))
        result = runner.invoke(
            app,
            ["monitor", "--ingest", str(bad_payload), "--output-dir", str(tmp_path)],
        )
        assert result.exit_code == int(ExitCode.ERROR)

    def test_min_samples_not_met_is_a_clean_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(SAMPLE_TRACES_PATH),
                "--output-dir",
                str(tmp_path),
                "--min-samples",
                "100",
            ],
        )
        assert result.exit_code == int(ExitCode.ERROR)
        assert "need at least 100" in result.stdout

    def test_baseline_computes_drift_offline(self, tmp_path: Path) -> None:
        baseline_dir = tmp_path / "baseline"
        current_dir = tmp_path / "current"
        first = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(SAMPLE_TRACES_PATH),
                "--output-dir",
                str(baseline_dir),
                "--seed",
                "0",
            ],
        )
        assert first.exit_code == int(ExitCode.WARN)

        second = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(SAMPLE_TRACES_PATH),
                "--output-dir",
                str(current_dir),
                "--seed",
                "1",
                "--baseline",
                str(baseline_dir),
            ],
        )
        assert second.exit_code == int(ExitCode.WARN)
        assert "drift:" in second.stdout

        drift_files = list(current_dir.glob("*.drift-report.json"))
        assert len(drift_files) == 1
        drift_report = orjson.loads(drift_files[0].read_bytes())
        assert drift_report["project_id"] == "local"

        health_files = list(current_dir.glob("*.health-signal.json"))
        signal = orjson.loads(health_files[0].read_bytes())
        assert signal["drift_report_id"] == drift_report["id"]

    def test_content_capture_flag_extracts_genai_attributes(self, tmp_path: Path) -> None:
        payload = {
            "resourceSpans": [
                {
                    "resource": {},
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": "trace_cli_capture",
                                    "spanId": "span_1",
                                    "name": "chat",
                                    "startTimeUnixNano": "0",
                                    "endTimeUnixNano": "0",
                                    "status": {"code": 1},
                                    "attributes": [
                                        {
                                            "key": "gen_ai.operation.name",
                                            "value": {"stringValue": "chat"},
                                        },
                                        {
                                            "key": "gen_ai.prompt",
                                            "value": {"stringValue": "what is my order status?"},
                                        },
                                        {
                                            "key": "gen_ai.completion",
                                            "value": {"stringValue": "your order shipped"},
                                        },
                                    ],
                                }
                            ]
                        }
                    ],
                }
            ]
        }
        payload_path = tmp_path / "capture.json"
        payload_path.write_text(json.dumps(payload))

        result = runner.invoke(
            app,
            [
                "monitor",
                "--ingest",
                str(payload_path),
                "--output-dir",
                str(tmp_path),
                "--content-capture",
            ],
        )
        assert result.exit_code in (int(ExitCode.PASS), int(ExitCode.WARN))
        # CLI mode has no persistent ArtifactStore (single-shot process) — captured content is
        # used directly, in-process, unlike the service's ArtifactRef-indirected storage.
        dataset_path = tmp_path / "production-online-eval.jsonl"
        assert "what is my order status?" in dataset_path.read_text()
