# auditlm-provider-anthropic

`AnthropicProvider`: the `auditlm_core.schemas.provider.ModelProvider` implementation backed by
the official `anthropic` SDK. The only package in this repository that depends on `anthropic` —
`auditlm-core` stays provider-free (ADR 0007). Requires `ANTHROPIC_API_KEY` in the environment (or
an explicit `api_key`); used by `auditlm_evaluators.judge.RubricJudge` when a suite config
requests `provider: anthropic`.
