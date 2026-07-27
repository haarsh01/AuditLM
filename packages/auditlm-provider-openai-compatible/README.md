# auditlm-provider-openai-compatible

`OpenAICompatibleProvider`: the `auditlm_core.schemas.provider.ModelProvider` implementation for
any OpenAI-compatible `/chat/completions` endpoint, implemented directly against the wire format
via `httpx` — no `openai` SDK dependency, so `httpx` (already a dependency elsewhere in the repo)
is the only thing this package adds. Configurable `base_url` serves OpenAI itself or any
compatible endpoint. Requires `OPENAI_API_KEY` (or the env var named by `api_key_env`) or an
explicit `api_key`. Used by `auditlm_evaluators.judge.JuryJudge` panel members with
`provider: "openai_compatible"`.
