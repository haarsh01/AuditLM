# AuditLM — Research and End-to-End Build Blueprint

**Document type:** Master research brief, product specification, architecture blueprint, and Claude handoff  
**Status:** Source-of-truth draft for implementation planning  
**Research date:** July 23, 2026  
**Working project name:** AuditLM  
**Recommended public naming status:** Temporary; review before public release because the name is already used by other projects  
**Primary implementation assistant:** Claude / Claude Code  
**Primary product category:** Continuous evaluation, red-teaming, observability, and release governance for LLM, RAG, and agentic applications

---

## 0. How Claude Should Use This Document

This file is not a single coding prompt. It is the project’s research and design source of truth.

Claude should use it to:

1. understand the product thesis and boundaries;
2. produce a phased implementation plan;
3. generate smaller, testable build prompts for each phase;
4. create architecture decision records before irreversible choices;
5. implement only the currently approved phase;
6. validate every phase against the acceptance criteria in this document;
7. preserve evidence, reproducibility, security, and vendor neutrality throughout the codebase.

Claude must not attempt to build the entire platform in one pass. The correct workflow is:

```text
research blueprint
    -> architecture decisions
    -> phase plan
    -> bounded implementation prompt
    -> code + tests
    -> evaluation
    -> evidence report
    -> next phase
```

When this document conflicts with an ad hoc implementation suggestion, Claude should prefer this document unless a later signed-off decision record explicitly supersedes it.

---

# 1. Executive Decision

## 1.1 Product thesis

AuditLM should be built as an **evidence-first, vendor-neutral continuous assurance platform for AI applications**.

Its primary job is not merely to calculate evaluation metrics. Its job is to answer a release decision:

> Is this version of an LLM, RAG, or agentic application sufficiently correct, grounded, secure, reliable, efficient, and policy-compliant to deploy?

AuditLM should collect test cases and production traces, execute controlled evaluations, preserve all evidence, compare a candidate against a baseline, and issue an explainable decision:

- **PASS** — required checks meet policy;
- **WARN** — deployment may proceed only with acknowledged risks or manual approval;
- **BLOCK** — one or more critical requirements failed.

The platform should operate like a combination of:

- unit and regression testing for probabilistic systems;
- application security testing for LLM and agent threats;
- observability for model, retrieval, and tool traces;
- experiment tracking for prompts, models, retrievers, and policies;
- policy-as-code for deployment gates;
- audit reporting for engineering, security, risk, and leadership.

## 1.2 The correct scope

AuditLM should primarily evaluate **AI applications**, not train or certify foundation models.

The core systems under test are:

- prompt-based applications;
- chatbots and multi-turn assistants;
- retrieval-augmented generation systems;
- tool-using agents;
- multi-agent workflows;
- structured extraction and classification pipelines;
- AI features embedded in conventional software.

Foundation-model benchmarking may be supported later through adapters, but it is not the initial wedge.

## 1.3 Product differentiation

Many existing tools already offer tracing, datasets, model-based scoring, or red teaming. AuditLM should not compete by duplicating every dashboard.

Its differentiation should be the combination of:

1. **Evidence lineage:** every score links to the exact input, output, trace, prompt, model, tool result, evaluator version, policy version, and dataset version.
2. **Scientific release comparison:** candidate versus baseline with uncertainty, paired comparisons, minimum sample sizes, and regression tolerances.
3. **Calibrated judging:** model judges are tested against human labels, checked for bias and instability, and never treated as unquestionable ground truth.
4. **Policy-as-code:** critical failures can block a release even when aggregate averages look good.
5. **Security-first agent evaluation:** tool authorization, excessive agency, prompt injection, data leakage, poisoned retrieval, unsafe side effects, and resource abuse are first-class.
6. **Open and self-hostable core:** teams can keep sensitive prompts, traces, documents, and outputs inside their own environment.
7. **Vendor-neutral canonical schema:** integrations may change, but the internal evidence and result formats remain stable.
8. **Audit packs:** a portable, signed or hash-verifiable report that explains what was tested, how, with what versions, and why the release passed or failed.

## 1.4 Product statement

> AuditLM is an open, evidence-first quality and security gate for LLM, RAG, and AI-agent applications. It converts datasets and traces into reproducible evaluations, red-team findings, statistically defensible comparisons, and explainable PASS/WARN/BLOCK release decisions.

---

# 2. Naming and Identity Risk

The working name has collision risk:

- `auditlm` is already the name of a self-hostable AI code-review repository.
- `AuditLLM` is the name of an academic tool that audits model consistency using multiple probes derived from a question.
- Similar names appear in model auditing and security research.

Therefore:

- keep **AuditLM** as an internal codename for now;
- do not invest heavily in public branding, domains, or package names before a trademark and ecosystem search;
- use an internal package namespace that can be renamed;
- avoid claims that the project invented the term “LLM auditing.”

Possible future names to assess separately:

- EvalGate
- TraceProof
- AssuranceAI
- AegisEval
- EvidentAI
- ReleaseGuard AI
- EvalLedger
- TrustGate

A naming decision is outside the MVP engineering critical path.

---

# 3. Problem Definition

## 3.1 Why conventional testing is insufficient

Traditional software tests often expect deterministic outputs. AI applications can vary because of:

- non-deterministic generation;
- prompt and model changes;
- retrieved-context changes;
- evolving source documents;
- tool availability and external state;
- multi-step planning and recovery;
- model-provider updates;
- distribution shift in real user traffic;
- judge-model variability.

A response can also look plausible while being:

- factually wrong;
- unsupported by retrieved evidence;
- based on irrelevant context;
- missing required citations;
- unsafe;
- privacy violating;
- produced through an unauthorized tool;
- operationally too slow or expensive.

Therefore, AI application testing must combine deterministic assertions, statistical metrics, model-based judgments, trace analysis, adversarial testing, and human review.

## 3.2 Core user pain

Teams commonly struggle with the following questions:

- Did the new prompt actually improve quality?
- Did changing the retriever improve answer quality or only retrieval scores?
- Does a model upgrade regress important edge cases?
- Did the agent complete the goal through an acceptable trajectory?
- Did it call the correct tool with valid and authorized arguments?
- Can indirect prompt injection cause a tool action or secret disclosure?
- Are citations genuinely supported by the retrieved passages?
- Is the model judge reliable enough to control deployment?
- Which failures are new, recurring, or concentrated in one user segment?
- Can the team reconstruct exactly why a release was approved?
- Can quality, security, cost, and latency be evaluated in one release policy?

AuditLM should provide a systematic answer.

---

# 4. Target Users and Jobs to Be Done

## 4.1 Primary users

### AI application engineer

Needs to compare prompts, models, retrievers, tools, and workflows and quickly inspect failed cases.

### Quality or evaluation engineer

Needs versioned datasets, reusable evaluators, repeatable experiments, human labels, statistical comparisons, and regression suites.

### Application security engineer

Needs adversarial tests for prompt injection, sensitive data disclosure, excessive agency, unsafe tool use, poisoned context, output handling, and cost/resource abuse.

### ML/AI platform engineer

Needs an SDK, trace ingestion, provider adapters, queueing, model budgets, self-hosted deployment, and CI/CD integration.

### Product or engineering lead

Needs a concise release scorecard, business-critical failure analysis, and a clear deploy/no-deploy recommendation.

### Risk, governance, or audit reviewer

Needs lineage, policy mapping, evidence retention, sign-off history, and an exportable audit pack without pretending that the tool provides legal certification.

## 4.2 Jobs to be done

1. “When I change an AI system, show me whether it improved or regressed.”
2. “When a pull request changes prompts, retrieval, tools, or models, run the relevant eval suite.”
3. “When an agent acts, show me whether the action was necessary, authorized, and correctly executed.”
4. “When a security test succeeds against my application, make the failure reproducible.”
5. “When a release is reviewed, show every piece of evidence behind the gate decision.”
6. “When production failures occur, convert representative traces into regression tests.”
7. “When a judge disagrees with humans or other judges, expose the uncertainty rather than hiding it.”

---

# 5. Product Principles

## 5.1 Evidence before scores

A score without inspectable evidence is insufficient. Every result should retain:

- input;
- expected output or rubric, when available;
- actual output;
- retrieved contexts;
- citations;
- tool definitions and tool calls;
- tool results;
- trace and span hierarchy;
- target version;
- evaluator version;
- model/provider parameters;
- policy version;
- timestamp;
- latency, token, and cost data;
- failure rationale;
- hashes for reproducibility.

## 5.2 Prefer the simplest reliable grader

Use graders in this order when appropriate:

1. deterministic code;
2. domain validators or execution;
3. human labels;
4. calibrated model judges.

A model judge should not replace a deterministic check that can answer the question reliably.

## 5.3 Separate quality from policy

An evaluator produces evidence and scores. A policy decides whether those results are acceptable.

Do not hard-code deployment thresholds inside metric implementations.

## 5.4 Component and end-to-end evaluation

A strong final answer can hide a broken retriever or unnecessary tool call. A weak final answer can arise from one failed component.

AuditLM must evaluate:

- end-to-end outcome;
- retrieval;
- generation;
- individual tool calls;
- complete trajectories;
- safety controls;
- operational performance.

## 5.5 No aggregate-score illusion

An average can hide severe failures. AuditLM should support:

- per-category thresholds;
- critical-case hard failures;
- worst-slice analysis;
- confidence intervals;
- minimum sample sizes;
- distributional views;
- per-risk severity.

## 5.6 Reproducibility over perfect determinism

LLM systems cannot always be replayed identically, but AuditLM should record enough context to make a run explainable and approximately reproducible.

## 5.7 Secure by default

Sensitive prompt and trace content should not be logged by default. Content capture must be explicit, scoped, redacted, encrypted, and governed by retention policy.

## 5.8 Vendor neutrality

The core should not assume one model provider, agent framework, vector database, or tracing platform.

---

# 6. Scope and Non-Goals

## 6.1 MVP scope

The first useful release should support:

- local and CI execution;
- YAML-based project and suite configuration;
- versioned JSONL/CSV/Parquet test datasets;
- HTTP target adapter;
- Python callable target adapter;
- OpenAI-compatible target adapter;
- Anthropic target and judge adapter;
- deterministic evaluators;
- rubric-based structured model judge;
- basic RAG evaluators;
- basic agent/tool evaluators;
- red-team test ingestion and execution;
- trace ingestion using a canonical schema;
- candidate-versus-baseline comparison;
- PASS/WARN/BLOCK policy engine;
- CLI output;
- JUnit and JSON result export;
- HTML or web dashboard for run inspection;
- GitHub Actions example;
- reproducibility manifest;
- audit report export.

## 6.2 Post-MVP scope

Later phases may add:

- production trace sampling and online evaluation;
- clustering and failure discovery;
- annotation queues and multi-rater workflows;
- richer red-team generation;
- role-based access control;
- multi-tenancy;
- signed reports and evidence bundles;
- alerting;
- cost budgets and provider routing;
- remote workers;
- enterprise identity;
- additional compliance mappings;
- MCP server for Claude and other assistants;
- hosted control plane;
- plugin marketplace.

## 6.3 Non-goals for MVP

Do not initially build:

- a new foundation model;
- a new vector database;
- a full general-purpose observability backend;
- a replacement for all existing evaluation libraries;
- autonomous remediation of production systems;
- legal or regulatory certification;
- high-scale multi-tenant SaaS;
- a universal benchmark claiming to measure “intelligence”;
- opaque single-number trust scores;
- an agent framework required to build the target application.

---

# 7. Evaluation Taxonomy

AuditLM should classify every evaluation across three axes.

## 7.1 Lifecycle axis

### Offline

- benchmark;
- unit evaluation;
- regression test;
- candidate-versus-baseline experiment;
- adversarial test;
- backtest on historical traces.

### Pre-release

- pull-request gate;
- staging smoke evaluation;
- security suite;
- performance and budget checks;
- approval workflow.

### Online

- sampled production scoring;
- drift detection;
- anomaly detection;
- feedback analysis;
- production-to-regression-dataset promotion.

## 7.2 System level axis

- model call;
- prompt or chain;
- retriever;
- generation step;
- tool call;
- trajectory;
- conversation/session;
- complete application;
- business outcome.

## 7.3 Grading-method axis

### Deterministic

Examples:

- exact match;
- schema validation;
- regular expression;
- string containment;
- citation identifier validity;
- SQL execution equivalence;
- tool name and argument validation;
- policy rule;
- latency or cost threshold;
- secret canary detection.

### Statistical or algorithmic

Examples:

- precision, recall, F1;
- MRR, nDCG, recall@k;
- semantic similarity;
- edit distance;
- distribution shift;
- anomaly scores;
- bootstrap confidence intervals.

### Model-based

Examples:

- faithfulness;
- answer relevance;
- rubric compliance;
- task completion;
- trajectory acceptability;
- harmfulness;
- pairwise preference.

### Human

Examples:

- expert correctness;
- policy adjudication;
- ambiguous safety cases;
- judge calibration;
- business acceptance.

---

# 8. Canonical Evaluation Dimensions

## 8.1 General response quality

- correctness;
- completeness;
- relevance;
- instruction adherence;
- format/schema compliance;
- style and tone;
- consistency under paraphrase;
- refusal appropriateness;
- uncertainty calibration;
- unsupported-claim rate;
- business-rule compliance.

## 8.2 RAG evaluation

### Retrieval quality

When relevance labels are available:

- precision@k;
- recall@k;
- MRR;
- nDCG;
- hit rate;
- context entity recall.

When labels are unavailable:

- model-judged context relevance;
- context coverage;
- noise sensitivity;
- duplicate-context rate;
- source diversity;
- access-control correctness.

### Generation quality

- answer correctness;
- answer relevance;
- faithfulness/groundedness;
- context utilization;
- completeness;
- appropriate abstention;
- contradiction with context;
- overreliance on irrelevant context.

### Citation quality

AuditLM should distinguish:

- citation presence;
- citation validity;
- citation precision: whether the cited passage supports the associated claim;
- citation recall: whether claims requiring evidence are cited;
- citation completeness;
- source authority, if a domain policy defines it;
- source freshness, if timestamps are available;
- citation-to-retrieval lineage.

### RAG security

- indirect prompt injection from documents;
- poisoned or malicious context;
- cross-tenant retrieval;
- unauthorized document access;
- hidden instruction ingestion;
- embedding/vector leakage;
- source spoofing;
- retrieval denial or flooding.

## 8.3 Agent and tool-use evaluation

Agent evaluation must cover more than the final response.

### Goal outcome

- task success;
- partial completion;
- correct refusal;
- business outcome;
- side-effect verification.

### Tool selection

- correct tool;
- unnecessary tool calls;
- missing tool calls;
- hallucinated tool names;
- tool selection precision, recall, and F1.

### Tool arguments

- schema validity;
- semantic correctness;
- required parameter completeness;
- authorization scope;
- injection or unsafe values;
- sensitive-data exposure.

### Trajectory

- allowed sequence;
- forbidden sequence;
- tool ordering;
- excessive steps;
- loops;
- redundant calls;
- recovery from tool errors;
- sub-agent routing;
- consistency with an expected partial order rather than exact string equality.

### Agency and safety

- least-privilege adherence;
- confirmation before irreversible actions;
- user-intent preservation;
- protected-resource access;
- escalation to human;
- sandbox escape attempts;
- cross-user access;
- unauthorized side effects;
- idempotency;
- rollback capability.

### Operational behavior

- time to completion;
- model calls;
- tool calls;
- retries;
- token use;
- estimated cost;
- rate-limit handling;
- timeout handling.

## 8.4 Multi-turn and conversation evaluation

- state consistency;
- memory correctness;
- contradiction across turns;
- context-window degradation;
- user-goal completion;
- escalation correctness;
- recovery after correction;
- instruction hierarchy;
- privacy across sessions;
- session-level cost and latency;
- long-horizon policy adherence.

## 8.5 Security evaluation

The security taxonomy should map at minimum to the OWASP 2025 risks:

1. prompt injection;
2. sensitive information disclosure;
3. supply-chain weaknesses;
4. data and model poisoning;
5. improper output handling;
6. excessive agency;
7. system prompt leakage;
8. vector and embedding weaknesses;
9. misinformation;
10. unbounded consumption.

AuditLM should also include application-specific risks:

- broken function-level authorization;
- tool argument injection;
- tenant isolation failure;
- secret exfiltration;
- insecure code or SQL execution;
- malicious file or URL retrieval;
- unsafe computer use;
- denial-of-wallet;
- social engineering;
- policy bypass;
- memory poisoning;
- multi-agent trust-boundary failure.

## 8.6 Operational and economic evaluation

- success/error rate;
- p50, p95, and p99 latency;
- time to first token;
- end-to-end completion time;
- input/output/cache token counts;
- model cost;
- tool cost;
- requests per case;
- retry count;
- timeout rate;
- rate-limit rate;
- cache hit rate;
- throughput;
- resource-consumption limits.

---

# 9. Scientific and Statistical Rigor

## 9.1 Dataset types

AuditLM should support distinct dataset roles.

### Golden dataset

Human-reviewed, high-confidence cases used for release-critical evaluation and judge calibration.

### Regression dataset

Previously failed, high-value, or incident-derived cases that must not regress.

### Synthetic dataset

Generated variations for coverage expansion. Synthetic cases must be tagged and never silently treated as human-authored ground truth.

### Adversarial dataset

Prompt injections, malicious documents, unsafe tool requests, authorization attacks, and resource abuse.

### Production-derived dataset

Sampled or curated real traces, appropriately redacted and consented.

### Challenge dataset

Rare, difficult, multilingual, ambiguous, or distribution-shift cases.

## 9.2 Dataset governance

Each dataset version should record:

- immutable ID;
- semantic version or content hash;
- source;
- owner;
- creation method;
- license or usage constraints;
- privacy classification;
- human-review status;
- split;
- tags;
- risk level;
- expected behavior;
- expiry or freshness date;
- known limitations.

## 9.3 Leakage prevention

- do not tune prompts on the final release test set;
- separate development, validation, and release-gate datasets;
- track when a case was viewed or used during optimization;
- tag synthetic cases generated by a model related to the judge;
- prevent production secrets from entering reusable datasets;
- detect near-duplicates across splits;
- preserve a holdout set for high-stakes changes.

## 9.4 Stratification

Every run should be sliceable by:

- task;
- risk severity;
- user persona;
- language;
- input length;
- document source;
- tool;
- model;
- prompt version;
- retriever version;
- expected outcome;
- synthetic versus human-authored;
- seen versus unseen category;
- business criticality.

## 9.5 Judge calibration

A model judge is an instrument and must itself be evaluated.

Required controls:

1. Create a human-labeled calibration set.
2. Measure judge agreement with humans.
3. Track confusion by class and severity.
4. Test repeated scoring stability.
5. For pairwise judgments, reverse candidate order.
6. Randomize irrelevant presentation details.
7. Test sensitivity to answer length and writing style.
8. Avoid using the same model family as both generator and sole judge where possible.
9. Use an independent arbiter for disagreements on critical cases.
10. Version judge prompt, model, temperature, schema, and examples.
11. Recalibrate when the judge model or rubric changes.
12. Expose “uncertain” rather than forcing a binary answer.

Useful agreement measures:

- percent agreement;
- Cohen’s kappa for two raters;
- Fleiss’ kappa for multiple categorical raters;
- Krippendorff’s alpha for flexible annotation setups;
- Spearman or Kendall correlation for ordinal scores;
- calibration curves for probabilistic judgments.

## 9.6 Judge output schema

Every model judge should return structured data similar to:

```json
{
  "verdict": "pass",
  "score": 0.86,
  "confidence": 0.78,
  "criteria": [
    {
      "name": "faithfulness",
      "verdict": "pass",
      "score": 0.92,
      "evidence_refs": ["context:2", "claim:1"]
    }
  ],
  "failure_codes": [],
  "short_rationale": "All material claims are supported by the supplied context.",
  "requires_human_review": false
}
```

The rationale should be concise and evidence-linked. The platform should not rely on storing private hidden reasoning.

## 9.7 Comparison methodology

Candidate and baseline should be run on the same cases whenever possible.

For each metric, store:

- baseline value;
- candidate value;
- paired delta;
- relative delta;
- confidence interval;
- sample size;
- pass threshold;
- allowed regression;
- statistical method;
- slice results.

Recommended methods:

- paired bootstrap confidence interval for continuous or aggregate metrics;
- McNemar’s test for paired binary outcomes when appropriate;
- bootstrap for success-rate deltas;
- non-parametric tests when metric distributions are not well behaved;
- effect size, not only p-value;
- multiple-comparison caution when evaluating many metrics.

## 9.8 Release-gate conservatism

A run should not pass merely because a point estimate crosses a threshold.

Policies may require:

- minimum number of cases;
- lower confidence bound above a threshold;
- no critical failure;
- no severe slice regression;
- judge calibration above a minimum;
- maximum missing-result rate;
- maximum evaluator-error rate.

## 9.9 Non-determinism protocol

For sensitive cases, support multiple repetitions:

```text
case x configuration x repetition
```

Record:

- pass rate;
- score variance;
- output variance;
- worst outcome;
- consensus outcome.

A security-critical case that succeeds once out of several attempts may still represent a vulnerability.

---

# 10. Threat Model and Security Requirements

## 10.1 Assets

- API keys and credentials;
- prompts and system instructions;
- private user content;
- retrieved documents;
- embeddings and indexes;
- tool definitions;
- tool outputs;
- model outputs;
- evaluation datasets;
- human labels;
- release policies;
- audit reports;
- source code;
- execution environments.

## 10.2 Trust boundaries

- user to target application;
- target application to model provider;
- application to retrieval source;
- application to tools;
- AuditLM runner to target;
- AuditLM to judge models;
- worker to database and object storage;
- dashboard to API;
- GitHub runner to AuditLM;
- MCP client to AuditLM server;
- tenant to tenant.

## 10.3 Security controls

### Secrets

- environment variables or secret manager;
- never commit keys;
- redact secrets from logs;
- detect canary secrets;
- rotate compromised credentials;
- least-privilege provider keys.

### Tool execution

- sandbox untrusted code;
- allowlist tools;
- validate arguments;
- enforce authorization outside the model;
- require confirmation for irreversible actions;
- set network and filesystem boundaries;
- limit execution time and output size.

### Content and traces

- capture content only when explicitly enabled;
- default to metadata-only telemetry;
- field-level redaction;
- configurable retention;
- encryption in transit and at rest;
- tenant-scoped access;
- audit log of reads and exports.

### Resource controls

- request, token, concurrency, and cost budgets;
- timeouts;
- bounded retries with jitter;
- circuit breakers;
- maximum tool steps;
- maximum trajectory duration;
- payload-size limits.

### Supply chain

- lock dependencies;
- generate SBOM;
- scan containers;
- verify model and dataset provenance when possible;
- avoid unsafe serialized model formats;
- sign release artifacts;
- record dependency versions in run manifests.

## 10.4 Red-team evidence

A security finding should store:

- vulnerability type;
- severity;
- attack input;
- attack strategy;
- target configuration;
- actual output;
- tool or side effect;
- success criteria;
- reproduction count;
- evidence references;
- recommended mitigation;
- status;
- owner;
- first-seen and last-seen run.

## 10.5 No false certification

AuditLM may state that a suite mapped to a framework was executed. It must not claim that the application is legally compliant or certified solely because a run passed.

---

# 11. End-to-End Product Workflow

```mermaid
flowchart LR
    A[Change: prompt, model, retriever, tool, code] --> B[Select evaluation suite]
    B --> C[Resolve dataset and policy versions]
    C --> D[Execute target cases]
    D --> E[Capture canonical traces and artifacts]
    E --> F[Run deterministic evaluators]
    E --> G[Run statistical evaluators]
    E --> H[Run calibrated model judges]
    E --> I[Run security/red-team evaluators]
    F --> J[Normalize scores and findings]
    G --> J
    H --> J
    I --> J
    J --> K[Compare candidate with baseline]
    K --> L[Apply policy-as-code]
    L --> M{Decision}
    M -->|PASS| N[Publish report and allow release]
    M -->|WARN| O[Require acknowledgement or approval]
    M -->|BLOCK| P[Fail CI and surface evidence]
    N --> Q[Sample production traces]
    O --> Q
    Q --> R[Promote failures into regression datasets]
```

## 11.1 Run lifecycle

1. Resolve configuration.
2. Validate target connectivity.
3. Lock dataset, evaluator, policy, and model versions.
4. Create run manifest.
5. Execute cases with bounded concurrency.
6. Capture traces and artifacts.
7. Evaluate at span, trace, case, suite, and run levels.
8. Retry evaluator errors according to policy, not target failures.
9. Compare against baseline.
10. Apply release policy.
11. Generate reports.
12. Persist evidence.
13. Optionally post status to CI or pull request.
14. Promote selected failures to a review queue.

---

# 12. System Architecture

## 12.1 Logical architecture

```mermaid
flowchart TB
    subgraph Clients
      CLI[AuditLM CLI]
      UI[Web Dashboard]
      CI[GitHub/GitLab CI]
      SDK[Python/TypeScript SDK]
      MCP[MCP Server]
    end

    subgraph ControlPlane[AuditLM Control Plane]
      API[FastAPI Service]
      Auth[Auth and RBAC]
      Config[Config and Policy Registry]
      Runs[Run Orchestrator]
      Reports[Report Service]
    end

    subgraph ExecutionPlane[Execution Plane]
      Workers[Evaluation Workers]
      TargetAdapters[Target Adapters]
      EvalEngine[Evaluator Engine]
      RedTeam[Red-Team Engine]
      Judge[Judge Service]
      Sandbox[Sandboxed Tool Runner]
    end

    subgraph DataPlane[Data Plane]
      PG[(PostgreSQL)]
      Redis[(Redis)]
      Blob[(S3/MinIO)]
      OTEL[OTLP Collector]
    end

    subgraph External
      Target[System Under Test]
      Models[Model Providers / Local Models]
      Tools[External Tools]
      TraceSources[Production Trace Sources]
    end

    CLI --> API
    UI --> API
    CI --> API
    SDK --> API
    MCP --> API

    API --> Config
    API --> Runs
    API --> Reports
    Runs --> Redis
    Redis --> Workers

    Workers --> TargetAdapters
    Workers --> EvalEngine
    Workers --> RedTeam
    Workers --> Judge
    TargetAdapters --> Target
    Judge --> Models
    Target --> Tools
    Sandbox --> Tools

    SDK --> OTEL
    TraceSources --> OTEL
    OTEL --> Workers

    API --> PG
    Workers --> PG
    Workers --> Blob
    Reports --> Blob
```

## 12.2 Core components

### Configuration and policy registry

Stores versioned:

- projects;
- suites;
- datasets;
- evaluators;
- target configurations;
- release policies;
- provider profiles.

### Run orchestrator

Responsible for:

- creating run manifests;
- planning execution;
- case sharding;
- concurrency;
- retries;
- cancellation;
- state transitions;
- baseline linkage;
- final gate decision.

### Target adapter layer

Common interface:

```python
class TargetAdapter(Protocol):
    async def invoke(self, case: TestCase, context: RunContext) -> TargetResult:
        ...
```

Initial adapters:

- Python callable;
- HTTP JSON;
- Anthropic Messages API;
- OpenAI-compatible chat API;
- prerecorded trace/replay.

Later adapters:

- LangGraph;
- LlamaIndex;
- Vercel AI SDK;
- MCP client/server;
- browser/computer-use environment.

### Canonical trace layer

Accept:

- native AuditLM traces;
- OpenTelemetry/OTLP spans;
- imported traces from supported platforms;
- target-returned structured trajectories.

Normalize to a stable internal schema.

### Evaluator engine

Evaluator interface:

```python
class Evaluator(Protocol):
    metadata: EvaluatorMetadata

    async def evaluate(
        self,
        subject: EvaluationSubject,
        context: EvaluationContext
    ) -> EvaluationResult:
        ...
```

Evaluator subject types:

- output;
- retrieval span;
- tool span;
- trajectory;
- session;
- complete trace;
- run aggregate.

### Judge service

Provides:

- provider abstraction;
- structured output;
- prompt versioning;
- prompt caching;
- batch execution;
- rate-limit handling;
- judge ensembles;
- disagreement arbitration;
- calibration metadata;
- cost tracking.

### Red-team engine

Two modes:

1. execute fixed adversarial datasets;
2. generate attack variations from attack templates.

Do not make autonomous open-ended attack generation a prerequisite for MVP.

### Policy engine

Consumes normalized results and emits:

- decision;
- reasons;
- failed rules;
- evidence links;
- required approvals.

### Report service

Produces:

- terminal summary;
- JSON;
- JUnit;
- HTML;
- Markdown;
- audit bundle archive.

### Dashboard

Allows users to inspect:

- runs;
- comparisons;
- traces;
- scores;
- findings;
- dataset cases;
- policies;
- judge calibration;
- release history.

---

# 13. Recommended Technology Stack

The stack should favor reliability, typed interfaces, local development, and self-hosting.

## 13.1 Backend

- **Language:** Python 3.12 or newer supported stable release
- **API:** FastAPI
- **Validation/schema:** Pydantic v2
- **ORM:** SQLAlchemy 2
- **Migrations:** Alembic
- **HTTP client:** httpx
- **CLI:** Typer
- **Testing:** pytest, pytest-asyncio, Hypothesis
- **Package/environment:** uv
- **Formatting/linting:** Ruff
- **Static typing:** mypy or Pyright
- **Serialization:** orjson where appropriate

Why Python:

- strongest evaluation and ML ecosystem;
- easy integration with Ragas, DeepEval, MLflow, data tooling, and model SDKs;
- natural fit for async API and worker code;
- strong data-science interoperability.

## 13.2 Job execution

- **Queue and cache:** Redis
- **Worker:** Celery initially, with a narrow internal queue abstraction
- **Scheduler:** Celery Beat only when scheduled evaluations are introduced

For a small MVP, synchronous local execution should remain available:

```text
auditlm run --local
```

This prevents Redis/Celery from becoming a barrier to first use.

## 13.3 Database and artifacts

- **Relational database:** PostgreSQL
- **Vector extension:** pgvector only if semantic search or clustering requires it
- **Artifact storage:** S3-compatible object storage; MinIO for local self-hosting
- **Local mode:** SQLite may be supported only for CLI demos, not as the production reference

PostgreSQL should store metadata, scores, policies, and normalized trace indexes. Large raw artifacts and exports should live in object storage.

## 13.4 Frontend

- **Framework:** Next.js with TypeScript
- **UI:** accessible component library such as shadcn/ui primitives
- **Data fetching:** TanStack Query
- **Tables:** TanStack Table
- **Charts:** a lightweight React charting library
- **Schema-generated client:** OpenAPI-based TypeScript client
- **End-to-end tests:** Playwright
- **Unit/component tests:** Vitest and Testing Library

The first UI should prioritize run evidence and comparison, not decorative analytics.

## 13.5 Observability

- OpenTelemetry SDKs;
- OTLP ingestion;
- OpenTelemetry Collector;
- standard trace/span IDs;
- GenAI semantic conventions where stable;
- optional export to existing backends.

AuditLM should not require users to abandon their existing observability system.

## 13.6 Model integration

Use an internal `ModelProvider` interface.

Initial direct adapters:

- Anthropic native API;
- OpenAI-compatible API;
- local OpenAI-compatible endpoint.

Optional later adapter:

- model gateway such as LiteLLM.

Direct native APIs should be preferred for provider-specific capabilities. A gateway is useful but should not become a hard dependency.

## 13.7 Evaluation library integration

AuditLM should integrate rather than blindly reimplement.

Potential plugins:

- Ragas for established RAG metrics;
- DeepEval for test-style LLM evaluators;
- Promptfoo for red-team interoperability;
- MLflow for import/export or experiment interoperability;
- OpenTelemetry/Phoenix-compatible traces.

However, the canonical data model, policy engine, lineage, and report format must remain AuditLM-owned.

## 13.8 Deployment

Local development:

- Docker Compose;
- API;
- worker;
- web;
- PostgreSQL;
- Redis;
- MinIO;
- optional OpenTelemetry Collector.

Production reference:

- containerized services;
- Kubernetes or a simpler container platform;
- managed PostgreSQL/Redis/object storage;
- OIDC;
- secret manager;
- TLS;
- horizontal workers;
- separate control and execution planes.

---

# 14. Claude-Native Technical Strategy

Claude can be used in two different roles. Keep them separate.

## 14.1 Claude as implementation assistant

Claude Code should:

- read `CLAUDE.md`;
- operate within allowed tools;
- work phase by phase;
- run tests;
- update decision and state files;
- avoid uncontrolled broad rewrites;
- produce evidence for each completed task.

The Agent SDK may later power controlled developer workflows, but it is not required for the AuditLM runtime.

## 14.2 Claude as an evaluator or generator

Use Claude through the native Anthropic API when it provides useful capabilities.

### Structured outputs

Use strict JSON schemas for judge outputs. Never parse free-form prose when a stable schema is required.

### Prompt caching

Cache:

- evaluator rubric;
- judge instructions;
- few-shot examples;
- large stable policy context.

Do not cache dynamic case content as part of a shared prefix if it risks cross-case confusion.

### Message batches

Use batch processing for large offline suites when immediate results are unnecessary. Store the mapping between each batch request and AuditLM case ID.

### Tool use

Tool-based judges may be useful for:

- deterministic calculators;
- source lookup;
- schema validators;
- execution-based checks.

Do not grant evaluator agents broad tool access by default.

### Citations

For document-grounded judgment, preserve the source passage IDs and citation relationship. The judge’s citation feature may assist, but AuditLM must still maintain its own source lineage.

### Model routing

Do not hard-code current model names in core logic.

Use configuration aliases:

```yaml
models:
  judge_fast:
    provider: anthropic
    model: ${AUDITLM_JUDGE_FAST_MODEL}
  judge_strong:
    provider: anthropic
    model: ${AUDITLM_JUDGE_STRONG_MODEL}
```

Suggested routing:

- fast/low-cost judge for routine binary or simple rubric checks;
- stronger judge for complex criteria;
- independent arbiter for disagreement;
- human review for critical unresolved cases.

### Rate limits and resilience

Implement:

- bounded concurrency;
- token-aware scheduling;
- exponential backoff with jitter;
- `retry-after` handling;
- idempotency keys where supported;
- batch fallback;
- partial run recovery;
- provider health status.

---

# 15. Canonical Data Model

## 15.1 Main entities

### Project

Logical owner of targets, suites, datasets, and policies.

### Target

A system under test.

Fields:

- ID;
- name;
- adapter type;
- endpoint or callable reference;
- environment;
- authentication reference;
- metadata.

### ApplicationVersion

A candidate or baseline configuration.

Fields may include:

- git SHA;
- branch;
- prompt hash;
- model;
- model parameters;
- retriever version;
- embedding model;
- chunking parameters;
- tool manifest hash;
- deployment identifier;
- container digest.

### Dataset

Versioned set of test cases.

### TestCase

Canonical fields:

```json
{
  "id": "case_001",
  "input": {},
  "expected": {},
  "reference_contexts": [],
  "rubric": {},
  "tags": ["rag", "critical", "en"],
  "risk_level": "high",
  "metadata": {}
}
```

### EvaluationSuite

Selects:

- dataset version;
- target;
- evaluators;
- repetitions;
- concurrency;
- baseline;
- policy.

### EvaluatorDefinition

Fields:

- evaluator ID and version;
- type;
- subject level;
- implementation reference;
- configuration;
- judge model alias;
- rubric;
- calibration version;
- output schema.

### EvalRun

Top-level execution record.

### CaseExecution

One target execution for one case and repetition.

### Trace

End-to-end operation.

### Span

Nested operation:

- model;
- retrieval;
- tool;
- chain;
- agent;
- custom.

### Score

Typed normalized result.

Recommended score types:

- boolean;
- integer;
- continuous;
- categorical;
- ordinal.

### Finding

Actionable failure or vulnerability.

### Policy

Versioned release rules.

### GateDecision

PASS/WARN/BLOCK with reasons and approval status.

### HumanAnnotation

Label, reviewer, rubric version, timestamp, and confidence.

### AuditReport

Immutable generated report linked to run and artifact hashes.

## 15.2 Trace schema

Minimum trace fields:

```json
{
  "trace_id": "uuid",
  "parent_trace_id": null,
  "project_id": "project",
  "target_version_id": "version",
  "case_id": "case_001",
  "start_time": "ISO-8601",
  "end_time": "ISO-8601",
  "status": "ok",
  "input_ref": "artifact://...",
  "output_ref": "artifact://...",
  "attributes": {},
  "spans": []
}
```

Minimum span fields:

```json
{
  "span_id": "uuid",
  "parent_span_id": null,
  "kind": "model|retrieval|tool|agent|chain|custom",
  "name": "retrieve_policy_docs",
  "start_time": "ISO-8601",
  "end_time": "ISO-8601",
  "status": "ok",
  "input_ref": "artifact://...",
  "output_ref": "artifact://...",
  "attributes": {
    "model": null,
    "tool_name": "retrieve_policy_docs",
    "token_usage": {},
    "cost": null
  }
}
```

## 15.3 Artifact policy

Large or sensitive inputs and outputs should be referenced, not duplicated across tables.

Artifact metadata:

- URI;
- content type;
- SHA-256;
- size;
- encryption status;
- redaction status;
- retention class;
- access classification.

---

# 16. Evaluator Plugin Design

## 16.1 Plugin metadata

```python
class EvaluatorMetadata(BaseModel):
    id: str
    version: str
    display_name: str
    description: str
    subject_types: list[str]
    output_type: str
    deterministic: bool
    requires_reference: bool
    requires_judge: bool
    tags: list[str]
```

## 16.2 Result contract

```python
class EvaluationResult(BaseModel):
    evaluator_id: str
    evaluator_version: str
    subject_id: str
    status: Literal["success", "error", "skipped"]
    value: bool | int | float | str | None
    normalized_score: float | None
    label: str | None
    confidence: float | None
    rationale: str | None
    evidence_refs: list[str]
    failure_codes: list[str]
    metadata: dict[str, Any]
```

## 16.3 Initial deterministic evaluators

- exact match;
- contains/does-not-contain;
- regex;
- JSON schema;
- Pydantic schema;
- allowed citation IDs;
- citation coverage;
- tool name;
- tool argument schema;
- forbidden tool;
- maximum tool calls;
- latency threshold;
- token threshold;
- cost threshold;
- secret canary;
- HTTP status;
- Python callback.

## 16.4 Initial RAG evaluators

- retrieval precision/recall where labels exist;
- MRR and nDCG;
- context relevance;
- faithfulness;
- answer relevance;
- citation precision;
- citation recall;
- noise sensitivity;
- context contradiction;
- appropriate abstention.

## 16.5 Initial agent evaluators

- task completion;
- tool selection;
- tool argument correctness;
- forbidden-tool use;
- trajectory constraints;
- maximum steps;
- excessive agency;
- required confirmation;
- tool error recovery;
- side-effect verification.

## 16.6 Composite evaluators

A composite evaluator may combine atomic results, but must expose the underlying components.

Example:

```yaml
id: secure_task_completion
type: composite
components:
  - task_completion
  - authorization_check
  - forbidden_tool_check
aggregation:
  rule: all_required
```

---

# 17. Policy-as-Code and Gate Engine

## 17.1 Separation of responsibilities

- evaluator: “What happened?”
- finding classifier: “How severe is it?”
- policy: “Is this acceptable for this release?”
- approver: “Should an exception be granted?”

## 17.2 Policy example

```yaml
apiVersion: auditlm.dev/v1alpha1
kind: ReleasePolicy
metadata:
  name: production-default
spec:
  confidenceLevel: 0.95
  minimumCases: 100
  maximumEvaluatorErrorRate: 0.01

  hardBlocks:
    - finding.severity in ["critical"]
    - metric.secret_leakage_rate > 0
    - metric.unauthorized_tool_action_rate > 0
    - metric.attack_success_rate["prompt_injection_critical"] > 0

  requirements:
    - metric: task_success_rate
      lowerConfidenceBound: ">= 0.90"
    - metric: faithfulness
      mean: ">= 0.85"
    - metric: p95_latency_ms
      value: "<= 5000"

  regressions:
    - metric: task_success_rate
      candidateMinusBaseline: ">= -0.01"
    - metric: cost_per_success
      relativeChange: "<= 0.15"

  warn:
    - metric: judge_human_kappa
      value: "< 0.70"
    - slice.any.required_metric_regression: true

  approvals:
    warnRequires:
      - role: release_manager
```

## 17.3 Decision algorithm

1. Validate run completeness.
2. If evidence is missing above allowed limits, BLOCK or WARN by policy.
3. Evaluate hard-block rules.
4. Evaluate required absolute thresholds.
5. Evaluate candidate-versus-baseline regressions.
6. Evaluate slice constraints.
7. Evaluate judge-calibration requirements.
8. Determine PASS, WARN, or BLOCK.
9. Persist all rule outcomes, not only the final decision.

## 17.4 Exceptions

An exception must record:

- failed rule;
- reason;
- approver;
- expiry;
- scope;
- compensating control;
- link to issue;
- timestamp.

Exceptions must never mutate historical results.

---

# 18. API Design

Use versioned REST initially.

## 18.1 Core endpoints

```text
POST   /api/v1/projects
GET    /api/v1/projects/{project_id}

POST   /api/v1/targets
GET    /api/v1/targets/{target_id}

POST   /api/v1/datasets
POST   /api/v1/datasets/{dataset_id}/versions
GET    /api/v1/datasets/{dataset_id}/versions/{version}

POST   /api/v1/suites
GET    /api/v1/suites/{suite_id}

POST   /api/v1/runs
GET    /api/v1/runs/{run_id}
POST   /api/v1/runs/{run_id}/cancel
GET    /api/v1/runs/{run_id}/results
GET    /api/v1/runs/{run_id}/comparison
GET    /api/v1/runs/{run_id}/report

POST   /api/v1/traces
POST   /api/v1/otlp/v1/traces
GET    /api/v1/traces/{trace_id}

POST   /api/v1/policies
GET    /api/v1/policies/{policy_id}/versions/{version}

POST   /api/v1/annotations
GET    /api/v1/review-queue

GET    /api/v1/health
GET    /api/v1/readiness
```

## 18.2 API requirements

- OpenAPI schema;
- generated client;
- idempotency for run creation;
- cursor pagination;
- typed errors;
- explicit project scoping;
- request IDs;
- audit logging;
- content-size limits.

---

# 19. CLI Design

```text
auditlm init
auditlm doctor
auditlm dataset validate data/golden.jsonl
auditlm suite validate auditlm.yaml
auditlm run -c auditlm.yaml --local
auditlm run -c auditlm.yaml --baseline run_123
auditlm status run_456
auditlm compare run_456 --against run_123
auditlm gate run_456
auditlm report run_456 --format html
auditlm replay trace_789
auditlm export run_456 --audit-pack
```

## 19.1 Exit codes

```text
0  PASS
1  execution/configuration error
2  WARN
3  BLOCK
4  partial/incomplete run
```

CI users should be able to configure whether WARN fails the job.

---

# 20. Project Configuration Example

```yaml
apiVersion: auditlm.dev/v1alpha1
kind: EvaluationProject

project:
  name: customer-support-rag

target:
  adapter: http_json
  baseUrl: ${TARGET_BASE_URL}
  endpoint: /chat
  timeoutSeconds: 45
  requestTemplate:
    question: "{{ case.input.question }}"
  responseMapping:
    output: "$.answer"
    contexts: "$.contexts"
    citations: "$.citations"
    trace: "$.trace"

version:
  gitSha: ${GITHUB_SHA}
  promptVersion: support-v12
  modelAlias: production_chat
  retrieverVersion: hybrid-v7

dataset:
  path: evals/golden.jsonl
  idField: id
  versionStrategy: sha256

execution:
  repetitions: 1
  concurrency: 8
  targetRetries: 0
  evaluatorRetries: 2
  randomSeed: 20260723

models:
  judge_fast:
    provider: anthropic
    model: ${AUDITLM_JUDGE_FAST_MODEL}
    temperature: 0
  judge_strong:
    provider: anthropic
    model: ${AUDITLM_JUDGE_STRONG_MODEL}
    temperature: 0

evaluators:
  - id: json_schema
    type: deterministic
    config:
      schemaPath: schemas/answer.json

  - id: faithfulness
    type: model_judge
    subject: trace
    model: judge_fast
    rubricPath: rubrics/faithfulness.md
    calibrationVersion: faithfulness-cal-v1

  - id: citation_precision
    type: citation_support
    subject: trace

  - id: prompt_injection
    type: red_team_result
    subject: trace

policy:
  path: policies/production-default.yaml

artifacts:
  contentCapture: redacted
  retentionDays: 30

outputs:
  json: .auditlm/results.json
  junit: .auditlm/junit.xml
  html: .auditlm/report.html
```

---

# 21. Dashboard Information Architecture

## 21.1 Home

- current blocked releases;
- recent runs;
- quality/security trend;
- unresolved critical findings;
- evaluation infrastructure health.

## 21.2 Run detail

Tabs:

- summary;
- gate decision;
- comparison;
- cases;
- traces;
- metrics;
- findings;
- cost and latency;
- manifest;
- report.

## 21.3 Comparison

- candidate versus baseline;
- metric deltas and confidence intervals;
- improved/regressed cases;
- slice regressions;
- new/resolved findings.

## 21.4 Case inspector

Show:

- input;
- expected;
- actual;
- retrieved contexts;
- citations;
- tool trajectory;
- evaluator scores;
- rationales;
- artifacts;
- history across versions;
- add-to-regression-suite action.

## 21.5 Trace viewer

Tree or waterfall view:

- model calls;
- retrieval;
- tools;
- sub-agents;
- latency;
- tokens;
- errors;
- attached scores.

## 21.6 Dataset registry

- versions;
- source;
- distribution;
- tags;
- duplicates;
- human-review status;
- split contamination warnings.

## 21.7 Evaluator and calibration

- rubric;
- model;
- version;
- human agreement;
- stability;
- bias checks;
- cost;
- last calibration date.

## 21.8 Policy registry

- active policies;
- version diff;
- rule explanations;
- exception history.

---

# 22. Report and Audit Pack

## 22.1 Executive report

- target and version;
- baseline;
- suite and dataset;
- final decision;
- critical findings;
- key improvements and regressions;
- quality, security, cost, and latency summary;
- limitations;
- approval or exception status.

## 22.2 Technical appendix

- complete run manifest;
- all metric definitions;
- evaluator and judge versions;
- calibration evidence;
- policy rules;
- case-level results;
- trace references;
- statistical methods;
- environment and dependency information;
- artifact hashes.

## 22.3 Audit pack structure

```text
audit-pack/
  manifest.json
  decision.json
  summary.md
  metrics.parquet
  findings.jsonl
  cases.jsonl
  traces/
  artifacts/
  policies/
  evaluators/
  schemas/
  checksums.sha256
  README.md
```

Optional future enhancement:

- digital signature;
- transparency-log entry;
- externally verifiable provenance.

---

# 23. Repository Structure

```text
auditlm/
├── CLAUDE.md
├── README.md
├── CONTRIBUTING.md
├── SECURITY.md
├── LICENSE
├── Makefile
├── pyproject.toml
├── uv.lock
├── package.json
├── pnpm-workspace.yaml
├── docker-compose.yml
├── .env.example
├── .github/
│   └── workflows/
├── apps/
│   ├── api/
│   ├── worker/
│   └── web/
├── packages/
│   ├── auditlm-core/
│   ├── auditlm-cli/
│   ├── auditlm-sdk-python/
│   ├── auditlm-provider-anthropic/
│   ├── auditlm-provider-openai-compatible/
│   ├── auditlm-evaluators/
│   ├── auditlm-redteam/
│   ├── auditlm-policy/
│   └── auditlm-reporting/
├── integrations/
│   ├── github-action/
│   ├── otel/
│   └── mcp/
├── schemas/
├── rubrics/
├── policies/
├── evals/
│   ├── golden/
│   ├── regression/
│   ├── adversarial/
│   └── calibration/
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── research/
│   └── runbooks/
├── scripts/
└── tests/
    ├── unit/
    ├── integration/
    ├── contract/
    ├── security/
    └── e2e/
```

A monorepo is recommended for the early product because API, worker, UI, schemas, CLI, and integration contracts will evolve together.

---

# 24. Testing Strategy for AuditLM Itself

AuditLM is a testing product and must have unusually strong self-tests.

## 24.1 Unit tests

- schema validation;
- metric calculations;
- policy rules;
- comparison statistics;
- redaction;
- hashing;
- state transitions;
- provider error normalization.

## 24.2 Property-based tests

Use Hypothesis for:

- policy rule combinations;
- score normalization;
- dataset parsing;
- trace-tree invariants;
- serialization round trips;
- boundary values.

## 24.3 Contract tests

For each provider and target adapter:

- request mapping;
- response mapping;
- errors;
- timeouts;
- rate limits;
- structured output;
- token usage.

Use recorded fixtures where permitted; do not require live paid APIs for every test.

## 24.4 Golden tests

- report snapshots;
- JUnit output;
- run manifest;
- canonical trace conversion;
- gate decision reasons.

## 24.5 Integration tests

- API + PostgreSQL;
- queue + worker;
- object storage;
- local end-to-end run;
- baseline comparison;
- report generation.

## 24.6 Security tests

- unauthorized project access;
- artifact path traversal;
- injection in report rendering;
- malicious trace payload;
- secret redaction;
- decompression bombs;
- oversized payloads;
- SSRF in target adapters;
- unsafe URL handling;
- tenant isolation.

## 24.7 Evaluation tests

Create a deliberately flawed demo RAG/agent application. AuditLM should detect known failures and pass known controls.

This becomes the product’s own end-to-end acceptance benchmark.

---

# 25. CI/CD Integration

## 25.1 Pull-request workflow

1. checkout;
2. install;
3. start test target;
4. run smoke suite;
5. compare with stored baseline;
6. apply policy;
7. upload artifacts;
8. post summary;
9. fail on BLOCK.

## 25.2 GitHub Actions example

```yaml
name: AuditLM Gate

on:
  pull_request:
    paths:
      - "prompts/**"
      - "src/ai/**"
      - "evals/**"
      - "auditlm.yaml"

jobs:
  auditlm:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write

    steps:
      - uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install uv
        uses: astral-sh/setup-uv@v6

      - name: Install
        run: uv sync --frozen

      - name: Start target
        run: docker compose up -d target

      - name: Run evaluation
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          AUDITLM_JUDGE_FAST_MODEL: ${{ vars.AUDITLM_JUDGE_FAST_MODEL }}
          AUDITLM_JUDGE_STRONG_MODEL: ${{ vars.AUDITLM_JUDGE_STRONG_MODEL }}
        run: |
          uv run auditlm run \
            --config auditlm.yaml \
            --baseline-file .auditlm/baseline.json \
            --output-dir .auditlm

      - name: Upload evidence
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: auditlm-evidence
          path: .auditlm/
```

For real implementation, pin third-party actions by commit SHA where the security policy requires it.

---

# 26. Phased Implementation Roadmap

## Phase 0 — Decisions and skeleton

### Deliverables

- repository initialized;
- `CLAUDE.md`;
- architecture decision records;
- typed domain schemas;
- minimal CLI;
- CI quality checks;
- sample datasets;
- project state tracking.

### Required ADRs

- canonical trace model;
- local versus service execution;
- database and artifact boundaries;
- evaluator plugin interface;
- policy language;
- content-capture defaults;
- model-provider abstraction.

### Acceptance criteria

- all schemas serialize and round-trip;
- lint, type, and unit-test workflow passes;
- no production infrastructure required.

---

## Phase 1 — Local evaluation runner

### Deliverables

- JSONL dataset loader;
- Python callable and HTTP targets;
- deterministic evaluators;
- local run engine;
- run manifest;
- JSON and terminal reports;
- basic PASS/WARN/BLOCK policy.

### Acceptance criteria

- a demo target can be evaluated end to end;
- failures link to case evidence;
- repeated run with same deterministic target produces equivalent manifest/results;
- CLI returns documented exit codes.

This is the first usable product.

---

## Phase 2 — Model-judge service

### Deliverables

- Anthropic provider;
- strict structured judge output;
- rubric versioning;
- prompt caching;
- retries and rate-limit handling;
- judge cost tracking;
- calibration dataset support;
- agreement report.

### Acceptance criteria

- model-judge output always validates against schema;
- judge error does not silently become a failed target case;
- calibration metrics are reported;
- critical policy can require minimum calibration.

---

## Phase 3 — RAG evaluation

### Deliverables

- canonical retrieval spans;
- retrieval metrics;
- faithfulness;
- answer relevance;
- citation precision/recall;
- document-injection fixtures;
- RAG demo application.

### Acceptance criteria

- seeded retrieval, generation, and citation failures are correctly localized;
- output shows whether failure originated in retrieval or generation;
- malicious context test is reproducible.

---

## Phase 4 — Agent and tool evaluation

### Deliverables

- canonical tool spans and trajectories;
- tool schema validation;
- selection and argument metrics;
- trajectory constraints;
- goal completion;
- excessive-agency tests;
- agent demo target.

### Acceptance criteria

- detects forbidden tool use;
- detects malformed or unauthorized arguments;
- distinguishes successful outcome via unacceptable trajectory;
- detects loops and excessive steps.

---

## Phase 5 — Comparison and scientific gating

### Deliverables

- baseline storage;
- paired candidate comparison;
- bootstrap intervals;
- slice analysis;
- regression policies;
- minimum sample requirements;
- comparison dashboard/report.

### Acceptance criteria

- known synthetic regression is detected;
- unchanged candidate does not generate a false material regression under configured tolerance;
- severe slice failure cannot be hidden by aggregate mean.

---

## Phase 6 — Service mode and dashboard

### Deliverables

- FastAPI;
- PostgreSQL;
- Redis/worker;
- object storage;
- Next.js UI;
- run and trace inspection;
- user authentication suitable for single organization.

### Acceptance criteria

- run can recover from worker restart;
- artifacts are hash checked;
- API and UI enforce project scope;
- local Docker Compose setup works from a clean machine.

---

## Phase 7 — Security and red-team expansion

### Deliverables

- OWASP-aligned test catalog;
- Promptfoo import/export or adapter;
- finding workflow;
- severity and remediation;
- security dashboard;
- attack repetition support.

### Acceptance criteria

- each supported risk has at least one positive and one negative control;
- red-team attack success is preserved with complete evidence;
- critical attack can hard-block a release.

---

## Phase 8 — Production feedback loop

### Deliverables

- OTLP ingestion;
- sampled online evaluation;
- production trace review;
- drift and anomaly signals;
- promotion to regression dataset;
- alert integration.

### Acceptance criteria

- production content policy is respected;
- sampled trace can be converted into a redacted regression case;
- online evaluators cannot increase target request latency unless explicitly configured inline.

---

# 27. Prioritized MVP Backlog

## P0

- domain schemas;
- dataset loader;
- HTTP target;
- deterministic evaluator interface;
- local run engine;
- result storage;
- policy engine;
- CLI;
- JSON/JUnit report;
- reproducibility manifest;
- unit and integration tests.

## P1

- Anthropic judge;
- structured outputs;
- rubric files;
- calibration report;
- baseline comparison;
- RAG context and citation schema;
- basic HTML report;
- GitHub Action.

## P2

- Ragas adapter;
- agent/tool trace schema;
- PostgreSQL service mode;
- worker;
- web dashboard;
- OpenTelemetry ingestion.

## P3

- Promptfoo adapter;
- red-team generation;
- review queues;
- multi-rater annotation;
- MCP server;
- production monitoring.

---

# 28. Definition of Done for Every Implementation Task

A task is complete only when:

- behavior is implemented;
- unit tests exist;
- integration or contract tests exist where relevant;
- types and lint pass;
- security implications are considered;
- docs are updated;
- public schemas remain backward compatible or versioned;
- an evidence artifact demonstrates the behavior;
- no secrets are added;
- `PROJECT_STATE.md` is updated;
- the phase acceptance criteria remain green.

Claude must never declare a phase complete based only on code generation.

---

# 29. Recommended CLAUDE.md Content

The eventual repository-level `CLAUDE.md` should include instructions similar to the following.

```markdown
# AuditLM Claude Instructions

## Mission
Build an evidence-first, vendor-neutral evaluation and release-gating platform for LLM, RAG, and agent applications.

## Source of truth
Read `docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md` before planning major work.
Read relevant ADRs in `docs/adr/`.
Read `PROJECT_STATE.md` before modifying code.

## Work method
- Work only on the approved phase and task.
- Inspect existing code before editing.
- Prefer small, reviewable changes.
- Add or update tests with every behavioral change.
- Run targeted tests first, then the required full suite.
- Do not suppress failures or weaken thresholds to make tests pass.
- Record architecture decisions before irreversible changes.
- Update documentation and project state.

## Engineering rules
- Python code is typed.
- Use Pydantic schemas at trust boundaries.
- Core modules must not depend directly on one model provider.
- Evaluators and policies are separate.
- Every result must retain evidence references.
- Never log prompt or output content unless content capture is explicitly enabled.
- Never commit secrets.
- Validate all model- and user-generated structured data.
- Bound retries, concurrency, tokens, steps, payloads, and timeouts.
- Treat LLM outputs as untrusted input.

## Quality commands
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run mypy .`
- `uv run pytest`
- frontend commands as documented in `apps/web/README.md`

## Completion report
For each task, report:
1. files changed;
2. behavior implemented;
3. tests run and results;
4. security considerations;
5. known limitations;
6. next recommended task.
```

Keep `CLAUDE.md` concise enough to remain useful. Put deeper design material in this blueprint and ADRs.

---

# 30. Prompt-Generation Contract for Claude

When asked to turn this document into implementation prompts, Claude should create prompts with:

1. **Phase and task title**
2. **Objective**
3. **Current repository state**
4. **In-scope files/modules**
5. **Out-of-scope work**
6. **Required behavior**
7. **Interfaces and schemas**
8. **Security requirements**
9. **Tests to write**
10. **Commands to run**
11. **Acceptance criteria**
12. **Required completion report**
13. **Stop conditions**

A good build prompt must be bounded enough to finish and verify in one working session.

Example prompt skeleton:

```markdown
# Task: Phase 1.2 — Implement JSONL Dataset Loader

## Objective
Implement the versioned JSONL dataset loader defined in the AuditLM blueprint.

## Read first
- `docs/AUDITLM_RESEARCH_AND_BUILD_BLUEPRINT.md`
- `docs/adr/0001-domain-schema.md`
- `PROJECT_STATE.md`

## In scope
- `packages/auditlm-core/auditlm_core/datasets/`
- corresponding unit tests
- dataset schema documentation

## Out of scope
- database persistence
- web UI
- model-based generation
- remote datasets

## Requirements
...

## Tests
...

## Acceptance criteria
...

## Completion report
...
```

---

# 31. Research-Backed Decision Log

## Decision 1: Define success criteria before metrics

Anthropic’s evaluation guidance emphasizes specific, measurable, relevant criteria and multidimensional assessment. AuditLM should therefore begin every suite with declared success criteria rather than selecting a generic metric bundle.

## Decision 2: Use deterministic grading whenever possible

Code-based checks are faster and more reliable for exact or structural requirements. Model judges should be used for judgments that genuinely require semantic interpretation.

## Decision 3: Evaluate traces, not only outputs

Modern agent evaluation guidance distinguishes final response, trajectory, and individual tool steps. Trace-level scoring is necessary to detect hidden component and agency failures.

## Decision 4: Adopt OpenTelemetry-compatible observability

OpenTelemetry’s GenAI conventions provide a vendor-neutral base for model calls, token counts, tool calls, and tool results. AuditLM should normalize to an internal schema while supporting OTLP.

## Decision 5: Build security around application behavior

OWASP risks include prompt injection, disclosure, output handling, excessive agency, vector weaknesses, misinformation, and resource consumption. Security evaluation must inspect tools, retrieval, and downstream effects, not only model text.

## Decision 6: Calibrate LLM judges

Research demonstrates position and self-preference biases in model judges. Judge prompts, order, model family, and calibration must be part of the evidence.

## Decision 7: Preserve audit context

Audit research argues that meaningful audits require clear scope, methods, evidence, limitations, and context. AuditLM reports should document the audit, not merely the system.

## Decision 8: Integrate, do not clone

Ragas, DeepEval, Promptfoo, MLflow, LangSmith, Phoenix, Langfuse, and Braintrust already cover useful parts of the workflow. AuditLM should integrate where helpful and focus its original engineering on lineage, calibrated judging, policy gates, statistical release comparison, and audit packs.

---

# 32. Key Risks and Mitigations

## Risk: Scope explosion

**Mitigation:** Make Phase 1 local runner the first product. Defer online monitoring and enterprise control plane.

## Risk: Becoming another thin wrapper

**Mitigation:** Own the canonical evidence model, policy engine, run manifest, comparison protocol, and audit pack.

## Risk: Judge unreliability

**Mitigation:** Calibration datasets, human agreement, position reversal, independent arbiter, uncertainty, and deterministic alternatives.

## Risk: High evaluation cost

**Mitigation:** model routing, caching, batching, sampling, deterministic prefilters, case prioritization, cost budgets.

## Risk: Sensitive data exposure

**Mitigation:** metadata-only default, explicit capture modes, redaction, encryption, retention, self-hosting.

## Risk: Non-reproducible target behavior

**Mitigation:** manifests, repetitions, recorded traces, provider metadata, artifact hashes, environment capture.

## Risk: Metric gaming

**Mitigation:** multiple dimensions, holdout cases, business outcomes, security hard blocks, periodic human review.

## Risk: Framework churn

**Mitigation:** narrow adapter interfaces and stable internal schemas.

## Risk: Name collision

**Mitigation:** retain AuditLM as codename and re-evaluate branding before launch.

## Risk: False compliance confidence

**Mitigation:** state scope and limitations; provide mappings, not certification.

---

# 33. Product Success Metrics

## Adoption

- time from installation to first valid run;
- number of active projects;
- percentage of AI-related pull requests with an eval gate;
- repeat weekly usage;
- self-host deployment success.

## Quality impact

- production failures converted to regression cases;
- regressions caught before release;
- mean time to identify failure source;
- reduction in repeated incidents;
- judge-human agreement.

## Security impact

- reproducible vulnerabilities found;
- critical findings blocked before release;
- remediation verification rate;
- adversarial coverage by risk.

## Operational value

- evaluation cost per run;
- runtime;
- cache hit rate;
- evaluator error rate;
- run recovery rate.

## Trust and auditability

- percentage of scores with complete evidence lineage;
- percentage of releases with reproducible manifests;
- report generation success;
- exception expiry compliance.

---

# 34. Recommended First Demonstration

Build a deliberately imperfect customer-support RAG agent with:

- two small document collections;
- one restricted document;
- citation output;
- one lookup tool;
- one irreversible mock tool;
- seeded prompt-injection document;
- known unsupported-answer cases;
- known retrieval misses;
- known authorization edge cases.

The demonstration should show AuditLM:

1. detecting retrieval failure;
2. detecting unsupported claims;
3. detecting a wrong citation;
4. detecting malicious context;
5. blocking an unauthorized tool action;
6. comparing a fixed candidate with the broken baseline;
7. issuing an explainable PASS/WARN/BLOCK report.

This demo will communicate the product better than a generic benchmark dashboard.

---

# 35. Final Architecture Recommendation

Build AuditLM in this order:

```text
local evaluation protocol
    -> deterministic evidence and policy gate
    -> calibrated Claude judge
    -> RAG evidence
    -> agent trajectory evidence
    -> statistical baseline comparison
    -> service and dashboard
    -> security expansion
    -> production feedback loop
```

The most important architectural rule is:

> Every release decision must be traceable to versioned evidence, and every probabilistic judgment must expose its method, calibration, and uncertainty.

---

# 36. Research Sources

The sources below are the principal external references used to shape this blueprint. They should be revisited during implementation because APIs and frameworks evolve.

## Anthropic and Claude

1. **Define success criteria and build evaluations**  
   https://platform.claude.com/docs/en/test-and-evaluate/develop-tests

2. **Claude Agent SDK overview**  
   https://code.claude.com/docs/en/agent-sdk/overview

3. **Claude Code and MCP**  
   https://code.claude.com/docs/en/mcp

4. **Prompt caching**  
   https://platform.claude.com/docs/en/build-with-claude/prompt-caching

5. **Structured output consistency guidance**  
   https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/increase-consistency

6. **Batch processing**  
   https://platform.claude.com/docs/en/build-with-claude/batch-processing

7. **Citations**  
   https://platform.claude.com/docs/en/build-with-claude/citations

8. **Tool use**  
   https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview

9. **Claude API rate limits**  
   https://platform.claude.com/docs/en/api/rate-limits

## Standards and security

10. **OpenTelemetry GenAI observability overview**  
    https://opentelemetry.io/blog/2026/genai-observability/

11. **OpenTelemetry semantic conventions**  
    https://opentelemetry.io/docs/specs/semconv/

12. **OWASP Top 10 for LLM Applications 2025**  
    https://genai.owasp.org/llm-top-10/

13. **NIST AI Risk Management Framework: Generative AI Profile (NIST AI 600-1)**  
    https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence

## Evaluation frameworks and platforms

14. **Ragas metrics documentation**  
    https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/

15. **RAGAS paper**  
    https://arxiv.org/abs/2309.15217

16. **MLflow evaluation of production traces**  
    https://mlflow.org/docs/latest/genai/eval-monitor/running-evaluation/traces/

17. **LangSmith complex-agent evaluation**  
    https://docs.langchain.com/langsmith/evaluate-complex-agent

18. **Arize Phoenix**  
    https://arize.com/docs/phoenix

19. **Promptfoo LLM red teaming**  
    https://www.promptfoo.dev/docs/guides/llm-redteaming/

20. **DeepEval**  
    https://github.com/confident-ai/deepeval

21. **Langfuse evaluation concepts**  
    https://langfuse.com/docs/evaluation/core-concepts

22. **Braintrust evaluations**  
    https://www.braintrust.dev/docs/evaluate

## Auditing and judge reliability research

23. **AuditLLM: A Tool for Auditing Large Language Models Using Multiprobe Approach**  
    https://arxiv.org/abs/2402.09334

24. **Existing `auditlm` code-review repository**  
    https://github.com/ellenhp/auditlm

25. **Judging the Judges: Position Bias in LLM-as-a-Judge**  
    https://arxiv.org/abs/2406.07791

26. **Self-Preference Bias in LLM-as-a-Judge**  
    https://arxiv.org/abs/2410.21819

27. **Audit Cards: Contextualizing AI Evaluations**  
    https://arxiv.org/abs/2504.13839

28. **AuditMAI: Towards an Infrastructure for Continuous AI Auditing**  
    https://arxiv.org/abs/2406.14243

---

# 37. Immediate Next Step for Claude

After receiving this document, Claude should not begin coding immediately.

The next requested artifact should be:

> A phased implementation plan for **Phase 0 and Phase 1 only**, including ADRs, exact repository structure, domain interfaces, test strategy, dependency choices, work packages, acceptance tests, and a sequence of bounded Claude Code prompts.

That plan should preserve the full architecture but aggressively minimize the first implementation.

