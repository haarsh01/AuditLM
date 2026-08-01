#!/usr/bin/env bash
set -euo pipefail

# Smoke-tests Phase 6C's server-side execution path against a REAL, running `docker compose up -d`
# stack (ADR 0013): trigger a run via POST /runs, poll until the worker finishes it, verify it's
# visible via GET /runs, and verify SSRF protection rejects a private-IP target. Requires real
# internet access (the demo target is httpbin.org) and a real Docker environment — this is the
# "must-verify outside the sandbox" check PROJECT_STATE.md's Known Limitations refers to.
#
# Usage (ADR 0014 — every route, reads included, now requires a valid per-principal API key):
#   docker compose up -d
#   docker compose exec api uv run --no-sync auditlm bootstrap-admin-key
#   ./scripts/smoke_service_mode.sh [api_base_url] [api_key]

API_BASE="${1:-http://localhost:8000}"
API_KEY="${2:-${AUDITLM_API_ADMIN_BOOTSTRAP_KEY:-}}"
if [ -z "$API_KEY" ]; then
  echo "FAIL: no API key given and AUDITLM_API_ADMIN_BOOTSTRAP_KEY is unset."
  echo "Bootstrap one first: docker compose exec api uv run --no-sync auditlm bootstrap-admin-key"
  echo "then re-run with AUDITLM_API_ADMIN_BOOTSTRAP_KEY set (or pass it as \$2)."
  exit 1
fi

echo "==> health check"
curl -sf "$API_BASE/health" | grep -q '"status":"ok"' || { echo "FAIL: /health did not report ok"; exit 1; }
echo "OK"

echo "==> triggering a run (support-bot-http against httpbin.org — exact_match won't pass against"
echo "    an echo endpoint, that's expected; this checks the pipeline, not the demo suite's verdict)"
RESPONSE=$(curl -sf -X POST "$API_BASE/runs" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"suite_key": "support-bot-http", "target_url": "https://httpbin.org/anything"}')
echo "$RESPONSE"
REQUEST_ID=$(echo "$RESPONSE" | python3 -c "import json,sys; print(json.load(sys.stdin)['request_id'])")
echo "request_id=$REQUEST_ID"

echo "==> polling /run-requests/$REQUEST_ID for completion (up to 60s)"
STATUS="pending"
for i in $(seq 1 30); do
  STATUS_RESPONSE=$(curl -sf "$API_BASE/run-requests/$REQUEST_ID" -H "Authorization: Bearer $API_KEY")
  STATUS=$(echo "$STATUS_RESPONSE" | python3 -c "import json,sys; print(json.load(sys.stdin)['status'])")
  echo "  [$i] status=$STATUS"
  if [ "$STATUS" = "succeeded" ] || [ "$STATUS" = "failed" ]; then
    break
  fi
  sleep 2
done

if [ "$STATUS" != "succeeded" ]; then
  echo "FAIL: run did not reach 'succeeded' (last status=$STATUS)"
  echo "$STATUS_RESPONSE"
  exit 1
fi

RUN_ID=$(echo "$STATUS_RESPONSE" | python3 -c "import json,sys; print(json.load(sys.stdin)['run_id'])")
echo "==> verifying the run is visible via GET /runs/$RUN_ID"
curl -sf "$API_BASE/runs/$RUN_ID" -H "Authorization: Bearer $API_KEY" \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print('decision:', d['gate']['decision'], 'cases:', len(d['cases']))"

echo "==> verifying SSRF protection: a cloud-metadata target must be rejected with 400"
SSRF_STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$API_BASE/runs" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"suite_key": "support-bot-http", "target_url": "http://169.254.169.254/"}')
if [ "$SSRF_STATUS" != "400" ]; then
  echo "FAIL: expected 400 for a private-IP target, got $SSRF_STATUS"
  exit 1
fi
echo "OK (rejected with 400)"

echo
echo "ALL CHECKS PASSED: trigger -> worker -> ingest -> visible via the API the dashboard itself uses."
