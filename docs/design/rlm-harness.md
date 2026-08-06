# Design Doc: RLM Harness — rebuild an o1/R1-class Reasoning Language Model with the Vidbyte SDK

**Status:** Draft
**Author:** Claude
**Created:** 2026-08-06
**Last Updated:** 2026-08-06

---

## 1. Overview

A new cookbook example, `sdk/rlm-harness/rlm_harness.ipynb`, that rebuilds the
**Reasoning Language Model (RLM)** architecture — the system behind
o1/R1-class "world-class reasoning" models — minimally with `vidbyte-sdk`.
An RLM is not a new model; it is a **generate → verify → refine** loop run at
inference time over an ordinary LLM. The notebook builds that loop from native
SDK primitives (an `AdversarialAgent` whose worker generates and whose
adversary verifies, typed verdicts via `output_schema`, SDK eval graders as the
RLM's verifiers), and wraps it in a **harness**: a small reasoning benchmark
graded with `vidbyte.evals` that measures the RLM against a single-shot
baseline and reports the measured uplift. The "world class" claim is made
honestly and measurably: the RLM architecture is the one world-class models
use, and the harness demonstrates it beating its own baseline on a
discriminating mini-benchmark — or explicitly says the claim is not supported
by the run.

---

## 2. Goals & Non-Goals

### Goals
- Add one self-contained cookbook notebook (`sdk/rlm-harness/rlm_harness.ipynb`)
  that rebuilds the RLM blueprint: generator → verifier → feedback → refinement,
  with an evaluation harness measuring quality.
- Use **native `vidbyte-sdk` features in quantity and creatively**, each doing
  its real job: `AdversarialAgent` (verification-driven refinement),
  `output_schema` (typed `Verdict`/`Answer` boundaries), `vidbyte.evals`
  (graders as verifiers + the benchmark harness), `EvalClient`/`EvalRegistry`
  (persisted baseline-vs-RLM comparison), repository prompt assets
  (`Prompt.EVALS_LLM_JUDGE` seeding the verifier prompt, the `reflexion.*`
  assets consumed by the reflexion context-window algorithm), and
  budget/safety middleware.
- Teach the RLM concept chronologically: what an RLM is, then each loop
  component, then the harness, then measurement — every markdown cell teaching
  something, per the cookbook skill.
- Produce a "world-class RLM" demonstrably: the RLM must beat the single-shot
  baseline on the harness benchmark, with the review→revise transcript visible
  per question and per-question cost accounted.
- Conform to the cookbook skill's notebook structure (the skill's 7-section
  template, extended the same way the accepted `self-refine` sibling extends
  it: Problem/Description/TOC intro, typed-contracts and harness sections,
  and no static example-output section — the live cells print the real
  outputs) and update both index READMEs.
- Ship a deterministic offline verification script
  (`scripts/test_rlm_harness.py`) that execs only the `# [rlm-core]` notebook
  cells with fake agents — no network, no SDK, no model calls.

### Non-Goals
- Training or fine-tuning weights. RL training (GRPO/verifiable-reward RL) is
  named in the notebook as "what production adds," but the notebook rebuilds
  the inference-time loop — the part that fits in a notebook and works with any
  provider model.
- Reaching actual o1-class SOTA on GSM8K/GPQA. The notebook is honest that its
  mini-benchmark is a teaching instrument, not a leaderboard.
- A tool-using RLM. The core loop needs no tools; the notebook explains where
  tools enter (coding/agentic RLMs) instead of bolting one on.
- Multi-agent orchestration (that is `sakana-fugu`'s sibling example; RLM is
  one-model-with-verifiers).

---

## 3. Background & Context

- **Why now:** Reasoning models (o1, R1, Gemini-Think) set the current quality
  bar, and the load-bearing architecture — generation + verification +
  refinement loops (the "Reasoning Language Models: A Blueprint" framing,
  Khashabi et al.) — is exactly what the SDK's headline feature implements:
  "runnerless adversarial worker refinement with exact sequential
  review/revision rounds." No cookbook example currently teaches it.
- **Problem it solves for the reader:** most users treat "reasoning" as a model
  attribute they cannot buy or build. This notebook shows it is a *system* you
  assemble: verifier-driven refinement converts a base model into an RLM, and
  an eval harness is what proves it.
- **Current state:** `vidbyte-cookbook/sdk/` has `droid/`, `deep-research/`,
  `sierra-support/` (committed) plus in-flight `prompt-gateway/` and a design
  doc for `sakana-fugu/`. The cookbook skill (`.claude/skills/vidbyte-cookbook-example.md`)
  mandates one notebook per folder, the 7-section structure, budget + safety
  middleware, real SDK built-ins, and clean top-to-bottom runs on Python 3.11+
  with one provider key.
- **Constraints/dependencies:** `vidbyte-sdk` imported as `vidbyte`; only
  documented public primitives; `AdversarialAgent` children take provider/model
  config (facade takes none); a live run costs real API money, so every agent
  sits under budget middleware and the benchmark is small (~12 questions).

---

## 4. Requirements

### Functional Requirements
1. The notebook MUST define an RLM as a **generate → verify → refine** loop:
   a worker `BaseAgent` (the generator) and an adversarial verifier, composed
   through the SDK's `AdversarialAgent` facade with an exact, finite number of
   review/revision rounds.
2. The verifier MUST return a **typed verdict** — `Verdict(score, critique,
   approved)` via `output_schema` on the adversary child — so the loop's
   feedback is structured, not prose-only.
3. The generator MUST return a typed `Answer(value, reasoning)` via
   `output_schema`, so deterministic grading has a machine-readable field and
   the notebook never parses free text for the numeric subset. If structured
   output is missing/invalid, the notebook MUST fall back to `reply.content`
   rather than crash. The harness also measures the loop itself: the
   `Answerer` case log records each question's initial draft value vs final
   value, and the comparison cell counts how many wrong drafts the verifier
   caught and fixed (flip statistics).
4. The **harness** MUST be built on `vidbyte.evals`: a mini-benchmark
   `EvalSuite` with (a) a verifiable subset — multi-step arithmetic/word
   problems with exact answers graded deterministically (numeric/contains
   graders, zero judge-model cost) — and (b) an open-ended subset graded by an
   LLM judge (`RubricGrader`). The teaching point: the RLM's verifier and the
   benchmark's grader are the same SDK machinery.
5. The notebook MUST run the same suite against a **single-shot baseline
   agent** and against the **RLM**, then print a per-case comparison, pass
   rates, and total cost — and store both runs in the local eval registry
   (`EvalClient`) so the "world class" evidence is persisted and repeatable.
6. The benchmark MUST discriminate: the verifiable half uses multi-step
   questions whose intermediate quantities or second operations a rushed
   single pass loses (buy-3-get-1-free, +50%/−50%, compound interest,
   halving tanks, permutations, modular days, widget rates, digit-7 count).
   Acceptance: RLM pass rate ≥ baseline on a real calibration run; the
   comparison cell pre-commits to an explicit verdict ("supported / not
   supported by this run / mixed") — a zero delta with zero corrections, or
   a negative delta, prints "not supported", never a reframe. All expected
   answers are pinned and re-verified by the offline script.
7. Every agent (baseline, worker, verifier, judge) MUST run under budget +
   safety middleware (`TokenBudgetMiddleware`, `CostBudgetMiddleware`,
   `RuntimeLimitMiddleware`, `LoopDetectionMiddleware`, `AuditLogMiddleware`,
   `ModelRetryMiddleware`), per cookbook skill.
8. The notebook MUST show the **review→revise transcript** for at least one
   question from `AdversarialAgent.last_result.rounds` (typed records, not a
   hand-rendered string) — `last_result` is the RLM's run report (the
   continual-trace artifact is the droid notebook's mechanism; this notebook
   deliberately keeps the worker lean so the 5-call cost formula stays
   exact).
9. The notebook MUST build the verifier prompt from a repository prompt asset
   (`Prompts().get(Prompt.EVALS_LLM_JUDGE)`) and show the reflexion assets as
   internal algorithm templates consumed by the reflexion context-window
   algorithm in the turn-it-up section — not drop-in system prompts.
10. The "turn it up" section MUST contain live code (not prose) demonstrating
    at least two of: `ContextWindow.preset.reflexion` (in-context
    self-reflection), `ContextWindow.preset.multi_provider_agentic_grader`
    (multi-provider meta-grading, key-gated), `agent.persist(...)` sessions
    with usage rollups (cost-of-reasoning comparison), and a best-of-N search
    via forked generators selected by the verifier (the blueprint's search
    pillar).
11. The notebook MUST run top-to-bottom with a single provider key
    (`OPENAI_API_KEY`), on Python 3.11+ in stock Jupyter. Live cells use
    `await ...arun(...)` because Jupyter executes every cell inside its own
    event loop (autoawait, enabled explicitly in the first cell); the SDK's
    sync `.run()` variants raise inside an active loop by design (this was
    verified empirically with ipykernel 7 during the PR build — the sibling
    notebooks share the latent issue and this one does not).
12. The offline script `scripts/test_rlm_harness.py` MUST pass deterministically
    with no network: it execs only `# [rlm-core]` cells and drives the loop
    with fake generator/verifier/judge objects.

### Non-Functional Requirements
- **Minimalism:** RLM core cells a few hundred lines; orchestrator wiring ~100
  lines; prefer SDK built-ins over custom code. Every custom class earns its
  place; nothing is added just to look thorough.
- **Cost control:** benchmark ≈ 12 questions; default
  `ADVERSARIAL_ROUNDS=2`, `NUM_ADVERSARIES=1` → 5 child calls per RLM question
  plus grading calls; cost middleware caps every agent; the notebook prints
  total spend.
- **Observability:** a `VERBOSE` switch gates the rendered per-round
  transcript; typed `last_result` rendered per question.
- **Testability:** core cells import only stdlib + pydantic at definition time;
  agents are duck-typed in the verification script.
- **Honesty:** the notebook says what is real (architecture, measured uplift,
  per-question transcripts) vs. stubbed (mini-benchmark, no weight training).

---

## 5. High-Level Design

One notebook, one `RLM` facade built from SDK parts, one eval harness:

```
                    ┌─────────────────────────  RLM (AdversarialAgent)  ─────────────────────────┐
 question ──▶ WORKER (generator) ──▶ typed Answer ──▶ VERIFIER (adversary, output_schema=Verdict) │
    (the        BaseAgent,             value +            Verdict{score, critique, approved}     │
    harness      reflexion-style        reasoning          ──▶ WORKER revises in the exact       │
    loop)        system prompt                             adversarial round                     │
                    └─────────────────── final answer after N exact rounds ──────────────────────┘
         │
         │  same question also → BASELINE (plain BaseAgent, single shot)
         │
         ▼
   HARNESS: EvalSuite (verifiable subset → deterministic graders; open subset → RubricGrader/LLMJudgeGrader)
         │
         ▼
   EvalRunner(baseline)  vs  EvalRunner(RLM)  →  per-case table, pass rates, cost
         │
         ▼
   EvalClient registry: both runs persisted + ComparisonReport (the "world-class" evidence)
```

Key design decisions:
- **`AdversarialAgent` is the RLM loop.** The SDK's headline feature is
  literally "adversarial worker refinement with exact sequential
  review/revision rounds" — the verifier-feedback loop of the RLM blueprint.
  The facade's child-call formula (1 + rounds × (adversaries + 1)) makes cost
  exactly predictable, which is what a harness needs.
- **The verifier is a typed judge.** The adversary child carries
  `output_schema=Verdict(score, critique, approved)`. Scores are bounded
  (0–10), so the notebook can render a per-round score trajectory and the
  harness can show that later rounds converge.
- **Graders are verifiers; the harness is the evals system.** The RLM
  blueprint's "verifiable reward" maps to `numeric_answer`-style deterministic
  graders; the "learned verifier" maps to `RubricGrader`/`LLMJudgeGrader`.
  One conceptual muscle, two jobs — this is the notebook's central teaching
  move and its most creative SDK usage.
- **Prompt assets, not hand-rolled strings.** The verifier prompt is built
  from the SDK's `evals.llm_judge` asset (identity-and-scale head); the
  `reflexion.*` assets are consumed by the reflexion context-window algorithm
  in Section 9 (they are internal algorithm templates, not drop-in system
  prompts — the worker prompt is house-style, and the notebook says so).
- **Core cells are marked `# [rlm-core]`** and import nothing from `vidbyte`
  at definition time (following the in-flight `sakana-fugu` design-doc
  precedent), so `scripts/test_rlm_harness.py` can exec them offline with
  duck-typed fakes.
- **The "world-class" claim is measured, not asserted.** Baseline vs RLM pass
  rate on a discriminating benchmark, per-case table, persisted registry
  comparison, and an honest statement of the mini-benchmark's limits.

---

## 6. Detailed Design

The deliverable is one notebook plus one offline verification script. Cells
that define the RLM core are marked with a leading `# [rlm-core]` sentinel so
the script can exec exactly those cells offline.

### 6.1 Schemas (`# [rlm-core]`)

**File(s):** `sdk/rlm-harness/rlm_harness.ipynb` (Section 5 cell)
**Type:** New

Typed boundaries for the loop.

```python
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

class Answer(BaseModel):
    value: str = Field(description="The final answer, machine-gradeable.")
    reasoning: str = Field(description="Step-by-step reasoning that led to the answer.")

class Verdict(BaseModel):
    score: int = Field(ge=0, le=10, description="0-10 correctness/quality score.")
    approved: bool = Field(description="True if the answer is ready to ship.")
    critique: str = Field(description="Concrete defects to fix in the next revision.")
```

#### Edge Cases & Error Handling
- Structured output missing on the worker → fall back to `reply.content` as
  `value`; missing/unparseable on the adversary → `parse_verdict` returns
  `None` and the transcript renders the review with its raw content/error —
  the loop still terminates (rounds are exact) and the failure is visible.

### 6.2 The `Answerer` harness wrapper (`# [rlm-core]`)

**File(s):** same notebook (Section 6 cell)
**Type:** New

#### What it does
Wraps an agent (the RLM facade or the baseline) behind the harness contract:
`run(question) -> str` returns the machine-gradeable value, `arun(...)` is the
async path `EvalRunner` uses, and `transcript()` renders `last_result` into
display dicts and keeps a `case_log` (one transcript per run) that powers the
flip statistics in the comparison cell. The wrapper exists because (a) `EvalRunner` forks `BaseAgent`
targets with `fork(AgentForkSettings(...))` while `AdversarialAgent.fork`
takes keyword-only safe overrides — the raw facade would crash in `EvalRunner`
— and (b) both arms must present the same surface and normalize replies to a
value via `extract_value`. The wrapper clears the agent's `history` before
every case so question N never sees questions 1..N-1.

#### Interface / API
```python
class Answerer:
    def __init__(self, agent, *, name="answerer", model_name=None): ...
    async def arun(self, question: str) -> str: ...   # EvalRunner contract
    def run(self, question: str) -> str: ...          # sync notebook path
    def _transcript(self, reply) -> dict: ...         # single-shot or adversarial rounds
```

#### Logic / Algorithm
1. Build `AdversarialAgent(name=..., system_prompt=..., worker=worker,
   adversary=verifier, settings=AdversarialSettings(num_adversaries=adversaries,
   adversarial_rounds=rounds, min_successful_adversaries=1))` directly in the
   agent-construction cell (the facade call is one line; teaching it inline is
   the point). `Answerer` wraps whichever agent it is handed.
2. `Answerer.arun` clears the agent's history, runs it, extracts the value,
   and stores the rendered transcript; `run` is the sync wrapper that refuses
   to run inside an active event loop (mirroring `BaseAgent.run`).
3. `_transcript` maps `agent.last_result` — `initial_worker_output`,
   `AdversarialRoundResult` records (reviews + `revised_worker_output`),
   `final_output` — into plain dicts for display, rendering each worker
   output through `answer_text` and each review through `parse_verdict`
   (bare JSON first, then the first `{...}` block in prose — the same trick
   `RubricGrader` uses). `initial_value`/`final_value` fields (via
   `value_from_text`) power the flip statistics. If
   `last_result` is `None` (a plain agent, or a failed run), the renderer
   falls back to a `single_shot` record instead of crashing.

#### Edge Cases & Error Handling
- `AdversarialExecutionError` (worker blank, round below
  `min_successful_adversaries`) → surfaced to the harness as a failed case;
  the notebook's grading table shows it, never silently passes it.
- `Verdict` forwarding: the facade forwards bounded review text to the worker
  (`max_review_chars=4000` default). If the structured verdict JSON is not
  forwarded verbatim (implementation checkpoint — the facade serializes review
  envelopes deterministically), the critique field still carries the feedback
  and `last_result` retains full verdicts; the notebook renders from
  `last_result` either way.

### 6.3 The harness (`# [rlm-core]`)

**File(s):** same notebook (Section 5 cell)
**Type:** New

#### What it does
Pure benchmark data (`BENCHMARK_CASES`, `# [rlm-core]`) plus the suite/
grader/comparison wiring (live cell): 12 cases, 8 verifiable + 4 open.

```python
BENCHMARK_CASES = [  # # [rlm-core]: prompt, expected, kind ("verifiable"|"open"), rubric for open cases
    {"prompt": ..., "expected": "24", "kind": "verifiable"},
    {"prompt": ..., "expected": None, "kind": "open", "rubric": {"correctness": 0.4, "completeness": 0.3, "clarity": 0.3}},
    ...
]

def build_grader(case_spec, judge_agent): ...   # ExactMatchGrader() for verifiable;
                                                # RubricGrader(judge_runner, rubric, threshold=0.7) for open
```

#### Logic / Algorithm
- Verifiable cases carry `expected=` exact answers, graded by
  `ExactMatchGrader` on the extracted `Answer.value` — deterministic, zero
  judge-model calls.
- Open cases carry a per-case `grader=` of `RubricGrader(judge_runner=
  judge_runner, rubric=..., threshold=GRADER_THRESHOLD)`; an open case passes
  when the weighted rubric score ≥ 0.7. The judge is wrapped in a
  `FreshJudge` that clears history per grading call, so case N never
  influences the grading of case N+1.
- Comparison: both arms run sequentially (`concurrency=1`) through
  `Answerer` wrappers (per-case history isolation); the wrapper clears the
  RLM's `case_log` before the benchmark so the showcase entry cannot shift
  the transcripts, and it appends a `kind="error"` entry on any failed case
  so the log stays one-per-case. Retries are symmetric between arms
  (`ModelRetryMiddleware` on both; `EvalRunner.max_retries` is unused by the
  SDK and is not set). Results render into a stdlib-printed per-case
  table whose detail column shows the grader's reason (or the error) on
  failed rows, so failures are never silent; `EvalClient(db_path=
  EVALS_DB_PATH).registry` (a property — no call) records both runs;
  `registry.compare("rlm-benchmark", "baseline", "rlm")` prints the
  `ComparisonReport`. The comparison cell also prints **flip statistics**
  from the RLM case log (answers changed after review, wrong drafts
  corrected, correct drafts drifted wrong, failed cases — with values
  normalized via `normalize_value` so "24.0" vs "24" never counts as a
  change) and a **pre-commit verdict**: "supported" only when the delta is
  positive, or zero with real corrections; a negative delta or zero-with-
  zero-corrections prints "not supported by this run", never a reframe. A
  deterministic core-call count (baseline + RLM + judge calls) is printed;
  per-question dollars come from `Session.usage()` in Section 9.

#### Edge Cases & Error Handling
- Empty suite → explicit message, never a silent pass.
- A grader error on one case → recorded as failed with reason, other cases
  still run (EvalRunner semantics).
- Baseline vs RLM run on the same suite instance (immutable `EvalCase`s), so
  the comparison is apples-to-apples.

### 6.4 System prompts (Section 2 cell)

**File(s):** same notebook
**Type:** New

- `WORKER_PROMPT` — house-style generator prompt (Identity → Goal →
  Checklist). The SDK's reflexion assets are internal algorithm templates
  with `{placeholders}` and are consumed by the reflexion context-window
  algorithm in the turn-it-up section — not drop-in system prompts (the
  notebook says so explicitly).
- `VERIFIER_PROMPT` — built **from** the `Prompt.EVALS_LLM_JUDGE` repository
  asset via `Prompts().get(...)`, taking only the identity-and-scale head
  (`JUDGE_SEED.split("Output only a valid JSON object")[0]` — the asset's
  `{{...}}` JSON template and `{prompt}/{actual}/{expected}` tail are inert
  in-loop), with the `Verdict` output contract appended. The worker and
  facade prompts frame verifier critique as a **strong signal, not an
  override**: the SDK's review envelope treats reviews as untrusted
  suggestions and keeps the worker the final authority.
- `RLM_WORKFLOW_PROMPT` — facade-level workflow instructions.

### 6.5 Agent construction + middleware (Sections 5–6 cells; NOT `# [rlm-core]`)

**File(s):** same notebook
**Type:** New

Builds worker/verifier/judge/baseline `BaseAgent`s with
`provider=PROVIDER`, `model_name=MODEL`, `output_schema`, and the mandatory
middleware list (`build_middleware()` — one guard set per agent). No tools;
`PermissionPolicy` defaults suffice. `AdversarialSettings` uses the
`MIN_SUCCESSFUL_ADVERSARIES` constant.

### 6.6 Running + example output (Sections 6–7 cells)

**File(s):** same notebook
**Type:** New

- One showcase question run through the RLM: prints each round's verdict and
  the final revision when `VERBOSE=True`, then renders
  `rlm.last_transcript`/`last_result` (gated on `VERBOSE`). `SHOWCASE` is
  `BENCHMARK_CASES[0]["prompt"]` so the showcase and the benchmark can never
  drift apart.
- The full benchmark comparison (baseline vs RLM, both sequential with
  per-case history isolation via the wrapper), per-case tables, flip
  statistics, deterministic core-call count, registry comparison, and the
  pre-commit claim verdict. Per-question dollars are shown via
  `Session.usage()` in the turn-it-up section.
- Turn-it-up cells (live code): `ContextWindow.preset.reflexion` applied to a
  text-only worker variant (no `output_schema` — reflexion's trials emit
  plain text); `ContextWindow.preset.multi_provider_agentic_grader`
  (key-gated: skips with an honest message when fewer than 2 provider keys
  are configured, instead of a misleading catch-all except);
  `agent.persist(FileSessionStore(...))` with `usage(prices={MODEL:
  PRICE_PER_TOKEN})` rollups (note: `Session.usage` prices are per-token, not
  per-million — the notebook teaches the unit gotcha); best-of-N via
  `worker.fork(AgentForkSettings(name=...))` + verifier selection.
- No static "example output" section: the live cells print the real tables
  and transcripts when run (matching the sibling `self-refine` convention).

### 6.7 Verification script

**File(s):** `scripts/test_rlm_harness.py`
**Type:** New

Loads the notebook JSON, execs `# [rlm-core]` cells in a controlled namespace,
and drives the logic with fake duck-typed replies and agents. Asserts:
`extract_value`/`value_from_text`/`parse_verdict` (including JSON embedded in
prose) fallback chains, `answer_text` rendering, `Answerer` run/arun contract
and event-loop guard, per-case history clearing, one-transcript-per-case
`case_log` including `kind="error"` entries on failure (so flip statistics
can never shift alignment), model-name registry keys, the pinned benchmark
shapes and expected answers, and that no `vidbyte` import happened at
core-definition time.

### 6.8 Index README updates

**File(s):** `README.md` (root), `sdk/README.md`
**Type:** Modified

Add an `rlm-harness` row to both example-index tables, matching existing tone
and the trademark/independent-reimplementation disclaimer (RLM blueprint /
o1 / R1 referenced as prior art, not affiliation).

---

## 7. Data Model Changes

N/A — no database or schema migration. The only "schemas" are the in-notebook
Pydantic models (`Answer`, `Verdict`) from §6.1 and the `EvalClient`'s local
SQLite registry (`<repo>/.vidbyte_evals.db`, gitignored or ephemeral), which is
SDK-managed state, not application data.

---

## 8. API Changes

N/A — no HTTP/service API. The "RLM API" is the in-process
`await Answerer.arun(question) -> str` and the harness's
`await EvalRunner(rlm, ...).arun(suite) -> EvalSuiteResult`, consistent with
the other cookbook notebooks' plain-Python entry points (cells run inside
Jupyter's event loop, so live calls are awaited).

---

## 9. File Change Manifest

| Action | File Path | Reason |
|--------|-----------|--------|
| CREATE | `docs/design/rlm-harness.md` | This design doc (first commit on the branch). |
| CREATE | `sdk/rlm-harness/rlm_harness.ipynb` | The RLM harness notebook. |
| CREATE | `scripts/test_rlm_harness.py` | Deterministic offline verification of the RLM core. |
| MODIFY | `sdk/README.md` | Add `rlm-harness` to the SDK examples index table. |
| MODIFY | `README.md` | Add `rlm-harness` to the root Example Index table. |

Counts: **3 created, 2 modified, 0 deleted.**

---

## 10. Testing Plan

### Offline unit tests (`scripts/test_rlm_harness.py`, no network)
- `extract_value` fallback chain: typed payload → embedded `Answer` JSON →
  raw text; `value_from_text` on raw worker text; `parse_verdict` on bare
  JSON, JSON embedded in prose, and garbage/empty (→ `None`).
- `answer_text` renders `Answer` JSON as value + reasoning and passes prose
  through.
- `Answerer` run/arun contract (extracted value returned, transcript set),
  the event-loop guard on `run()`, per-case history clearing, model-name
  registry keys, and a `case_log` that appends exactly one entry per run —
  including `kind="error"` on a failed run so flip statistics can never
  shift alignment.
- Benchmark data: 12 cases, 8 verifiable + 4 open, pinned expected-answer
  set so the math cannot silently change, rubrics on every open case.
- Core cells import no `vidbyte` at definition time (offline contract).
- The full adversarial loop itself (round counts, verdict→revision handoff)
  is exercised by the fresh-kernel simulation during the PR build, not by
  this script — the facade requires real `BaseAgent` children, which fakes
  cannot be.

### Manual / QA test cases (live, notebook)
1. Given only `OPENAI_API_KEY`, running the notebook top-to-bottom completes
   with the benchmark tables, flip statistics, core-call count, and the
   pre-commit claim verdict printed.
2. The showcase question's transcript shows ≥1 review with a typed score and a
   revision where the verifier rejected the first draft.
3. Baseline vs RLM pass rates printed; the pre-commit verdict prints
   "supported", "not supported by this run" (zero delta and zero
   corrections), or "mixed" — never a silent reframe.
4. Registry comparison shows two persisted runs in `EVALS_DB_PATH`.
5. Turn-it-up cells run (reflexion worker, key-gated agentic grader, session
   usage rollups, best-of-N via `AgentForkSettings`) within budget middleware.

---

## 11. Dependencies & External Services

| Dependency | Version / Endpoint | Purpose | Risk |
|------------|--------------------|---------|------|
| `vidbyte-sdk` | current repo surface — installed from `git+https://github.com/cerredz/Vidbyte-SDK.git`, **not** the released PyPI wheel (0.1.0 lacks `vidbyte.agents.adversarial`) | `AdversarialAgent`, `output_schema`, evals, prompts, middleware, trace, sessions, pipelines | Pre-release API drift; mitigated by using only documented primitives (verified in the repo audit). |
| `pydantic` | 2.x | Structured-output schemas | Low; already used by `deep-research`. |
| `python-dotenv` | any | Load `.env` | Low. |
| OpenAI API | `OPENAI_API_KEY` | Baseline/worker/verifier/judge | Cost (~12 questions × 5 RLM calls + baseline + judge calls); mitigated by budget middleware + printed spend. |
| Anthropic | optional | Judge/verifier via alternate provider | None when absent. |
| stdlib `json` | stdlib | Verification script reads the notebook | Low. |

---

## 12. Rollout & Deployment

- **Feature flags:** None.
- **Breaking change:** No — purely additive (one new folder + two README rows).
- **Branch/process:** worktree `feat/rlm-harness` off the cookbook's current
  branch `feat/sdk-cookbook-v2` (per the in-flight `sakana-fugu` doc's
  assumption); design-doc commit first, then notebook, then verification
  script, then README updates; draft PR targeting `feat/sdk-cookbook-v2`.
- **Rollback:** Revert the branch / delete `sdk/rlm-harness/` + README rows.
- **Build-review cycle:** after implementation, 10 adversarial reviews run in
  5 waves (2 parallel review agents per wave) against the three user-specified
  metrics — (1) native SDK feature breadth/creativity, (2) teaching clarity
  and chronological build-up, (3) world-class RLM quality (benchmark
  discrimination, loop rigor, honest claims) — with a fix wave between each
  review wave.

---

## 13. Open Questions

- [ ] **"rlm" interpretation.** This doc assumes **RLM = Reasoning Language
  Model** (the generate→verify→refine inference-time architecture behind
  o1/R1-class models). If the user means something else (recursive language
  model, an RL *training* harness in the verl/OpenRLHF sense, or an internal
  codename), the core loop design changes — the doc is written to be
  corrected at the approval gate before any code exists.
- [ ] **Folder name.** User said "rlm harness"; cookbook convention names
  folders by the rebuilt *system* (`droid`, `deep-research`). This doc uses
  `sdk/rlm-harness/` per the user's naming. Confirm or switch to
  `sdk/rlm/`.
- [ ] **Benchmark discrimination.** Whether the chosen questions separate
  baseline from RLM depends on the actual model. The implementation wave runs
  the benchmark live once (if a key is present) to calibrate; otherwise
  questions are chosen for known reasoning traps and the narrative is honest
  about expected vs measured uplift.
- [ ] **Verdict forwarding fidelity.** Whether the adversary's structured
  `Verdict` JSON or its rendered text reaches the worker's revision prompt is
  an SDK-internal detail; the design renders transcripts from
  `last_result` (which is typed and complete) regardless.
- [ ] **Base branch.** Assumed `feat/sdk-cookbook-v2` (current branch +
  in-flight doc precedent). Confirm.

---

## 14. Alternatives Considered

### Alternative 1: Plain custom loop (worker.run → judge.run → worker.run again, hand-written)
- **What:** Write the generate→verify→refine loop by hand with two `BaseAgent`s.
- **Why rejected:** This is exactly what `AdversarialAgent` does, with exact
  round semantics, typed `last_result` records, failure policy, and bounded
  forwarding — re-implementing it adds code, loses the typed transcript, and
  misses the SDK's headline feature. The notebook's teaching value *is*
  "the RLM loop is a first-class SDK primitive."

### Alternative 2: `ContextWindow.preset.reflexion` as the whole RLM
- **What:** Use the reflexion context-window algorithm alone (trial →
  reflect-after-failure → retry) and call that the RLM.
- **Why rejected:** Reflexion is *self*-reflection — the RLM blueprint's
  internal feedback, no external verifier, no typed scores. The notebook
  teaches reflexion as layer one and `AdversarialAgent` as layer two (external
  verification), which is both more faithful to the blueprint and a richer SDK
  story. Reflexion appears live in the turn-it-up section.

### Alternative 3: Train/fine-tune "a world-class RLM" (GRPO-style RL)
- **What:** Present the notebook as an RL training harness with weight updates.
- **Why rejected:** The SDK does not train weights, the cookbook runs in
  notebooks with provider APIs, and it would be dishonest theater. The
  inference-time loop is the load-bearing architecture the user can actually
  build and measure here; RL training is named in "what production adds."

### Alternative 4: Tool-using RLM (calculator/search tools in the core loop)
- **What:** Add `@tool` functions so the generator verifies arithmetic by
  calling a calculator.
- **Why rejected:** For a text-reasoning benchmark this is extra model-round
  cost and code without teaching the RLM loop itself. The notebook explains
  where tools belong (agentic/coding RLMs) in prose; the core stays the
  pure generate→verify→refine loop.

### Alternative 5: Notebook-only, no verification script
- **What:** Ship just the notebook; rely on manual runs for verification.
- **Why rejected:** "World class" needs a repeatable, CI-able check, and the
  in-flight `sakana-fugu` design doc establishes the `scripts/test_<name>.py`
  pattern for this repo. The script execs only `# [rlm-core]` cells so the
  single-notebook rule is preserved.

---

END OF DESIGN DOC
