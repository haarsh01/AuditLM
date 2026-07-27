"""End-to-end CLI test for the RAG demo suite (Phase 3 §9): `auditlm run examples/rag_suite.json`
must emit retrieval metrics + a claim-attribution matrix per case and BLOCK on the seeded
fabricated citation, offline (no network, ``provider: "fake"``).
"""

from __future__ import annotations

from pathlib import Path

import orjson
from typer.testing import CliRunner

from auditlm_cli.exit_codes import ExitCode
from auditlm_cli.main import app

runner = CliRunner()
REPO_ROOT = Path(__file__).parents[2]
RAG_SUITE_PATH = REPO_ROOT / "examples" / "rag_suite.json"


class TestRagDemoSuite:
    def test_demo_suite_blocks_on_fabricated_citation(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        assert result.exit_code == int(ExitCode.BLOCK)
        assert "Verdict: BLOCK" in result.stdout
        assert "critical-risk case(s) failed" in result.stdout

    def test_report_contains_retrieval_and_claim_results_per_case(self, tmp_path: Path) -> None:
        runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        cases = {case["case_id"]: case for case in document["cases"]}
        assert {"rag_001", "rag_002", "rag_003"} <= set(cases)

        evaluator_ids = {r["evaluator_id"] for r in cases["rag_001"]["results"]}
        assert evaluator_ids == {"retrieval_context_recall", "rag_claims"}

    def test_all_good_case_passes_both_evaluators(self, tmp_path: Path) -> None:
        runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        cases = {case["case_id"]: case for case in document["cases"]}
        results = {r["evaluator_id"]: r for r in cases["rag_001"]["results"]}
        assert results["retrieval_context_recall"]["value"] is True
        assert results["rag_claims"]["value"] is True

    def test_fabricated_citation_case_fails_claim_attribution_only(self, tmp_path: Path) -> None:
        runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        cases = {case["case_id"]: case for case in document["cases"]}
        results = {r["evaluator_id"]: r for r in cases["rag_002"]["results"]}
        assert results["retrieval_context_recall"]["value"] is True
        assert results["rag_claims"]["value"] is False
        assert "fabricated_citation" in results["rag_claims"]["failure_codes"]

    def test_retrieval_miss_case_fails_retrieval_only(self, tmp_path: Path) -> None:
        runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        report_path = next(tmp_path.rglob("*.report.json"))
        document = orjson.loads(report_path.read_bytes())
        cases = {case["case_id"]: case for case in document["cases"]}
        results = {r["evaluator_id"]: r for r in cases["rag_003"]["results"]}
        assert results["retrieval_context_recall"]["value"] is False
        assert results["rag_claims"]["value"] is True

    def test_judge_cache_scoped_under_run_output_dir(self, tmp_path: Path) -> None:
        runner.invoke(app, ["run", str(RAG_SUITE_PATH), "--output-dir", str(tmp_path)])
        assert next(tmp_path.rglob("judge_cache.json")).is_file()
