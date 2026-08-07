# Design Doc: Harness Examples — RLM, RL Environment Generator, Graph Engineering

**Status:** Draft
**Author:** Claude
**Created:** 2026-08-06
**Last Updated:** 2026-08-06

---

## 1. Overview

Three new SDK cookbook notebooks — `sdk/rlm/`, `sdk/rl-env-generator/`, and
`sdk/graph-engineering/` — that are the first cookbook examples built on the SDK's
`vidbyte.harnesses.Harness` execution envelope. Each rebuilds a recognizable system
(a Recursive Language Model, an RL environment/taskset generator, and AlphaCodium-style
flow engineering), and each ends by emitting a redacted `TrajectoryRecord` JSONL line
carrying the run's full multi-agent trajectory plus a scalar `reward`. The three share
one spine so the pattern is learnable across them, and they chain: the environment
generator produces a taskset, the graph-engineering harness solves tasks against
code-owned control flow, and both score their runs through the same `Harness.score()`
hook. The notebooks teach as they build — every markdown cell explains why a primitive
is load-bearing, and each major section ends with a reflection question.

---

## 2. Goals & Non-Goals

### Goals

- Add three self-contained, runnable notebooks that use **native SDK features** rather
  than hand-rolled equivalents: `vidbyte.harnesses` (envelope, sessions capture,
  trajectory sink, reward hook), `vidbyte.workflows` (`StateGraph`, validators, guards,
  semantic rejection codes), `vidbyte.evals` graders, `output_schema`, the durable
  `Session` layer, agent-owned usage/cost accounting, and the middleware budget guards.
- Introduce the `Harness` envelope to the cookbook, which no existing example uses,
  with an identical five-part spine in all three notebooks.
- Teach explicitly. Each notebook shows the naive approach failing before showing the
  architecture that fixes it, and each major section ends with a reflection question.
- Make every notebook verifiable offline: a sentinel-marked orchestration core plus a
  network-free driver script, following the `scripts/test_sakana_fugu.py` precedent.
- Keep the repo's authoring contract intact by amending it once, explicitly, for
  harness-shaped examples rather than silently deviating from it.

### Non-Goals

- **No** new test files beyond the three offline core-verification scripts (the
  `design-doc-no-tests` workflow; the scripts are verification harnesses, not a test
  suite, and mirror an existing repo pattern).
- **No** changes to the `vidbyte-sdk` package. Everything is composed from the public
  surface at a pinned commit.
- **No** SDK version bump or PyPI release. The install-source problem in §3 is solved
  inside the cookbook by pinning a git ref; publishing is a separate SDK-repo decision.
- **No** real training. These produce RL *data* and *environments*; nothing performs
  gradient updates.
- **No** production sandbox for generated verifier code. §6.3 states the limitation
  plainly rather than pretending a restricted namespace is a security boundary.
- **No** fixture files on disk. The cookbook style rules forbid setup cells; all
  corpora, tasksets, and problems are constructed inline.
- **No** rewrite of the four existing notebooks.

---

## 3. Background & Context

**Why now.** The cookbook's premise is "rebuild a well-known production agentic system,
minimal and from the ground up, in a single walkthrough notebook." Five examples are on
`main`: `sdk/droid` (tools + continual trace), `sdk/deep-research` (`output_schema` +
pipeline), `sdk/sierra-support` (middleware + guardrails), `sdk/self-refine` (loop +
handoff + `.fork()`), and `sdk/sakana-fugu` (multi-vendor pool + route-around). Between
them they cover a narrow slice of the SDK: agents, tools, middleware, structured output,
and hand-written orchestration. No example touches persistence, control-flow validation,
evaluation, or dataset production.

An audit of `origin/main` in `vidbyte-sdk` shows the significant uncovered surfaces are
`vidbyte.harnesses`, `vidbyte.workflows`, `vidbyte.evals`, the durable-session verbs
(`fork`, `batch_fork`, `rewind`, `resume_*`), the MCTS and actor runtimes, the
`MultiAgent` ledger, the context-primitive and compaction families, and the security
middleware trio. This change takes the first three, which are the three that matter for
harness engineering and are the three the user asked for.

**What the harness envelope already is.** `vidbyte/harnesses/` on `origin/main`
(README, `execution.py`, `config.py`, `contracts.py`, `dataset.py`, `registry.py`,
`serialization.py`, `stores/`) provides: config-as-source-of-truth with a deterministic
`spec_id`; a per-execution `run_id`; `self.session(agent)`, which returns a durable
`Session` forced to `PER_STEP` policy and `FULL` trace and tagged with the `run_id`; a
`TrajectoryCollector` that fans those tagged sessions into one self-contained,
redacted `TrajectoryRecord`; and an optional `Harness.score(request, output) -> float |
None` reward label. Task + full trajectory + resolved config + scalar reward, one JSONL
line per run, is an RL dataset unit. The envelope was built for this and nothing
demonstrates it.

**The blocking constraint discovered during the audit.** The published
`vidbyte-sdk` on PyPI is a single release, `0.1.0`. Inspecting the sdist:

| Package | In PyPI 0.1.0 | On `origin/main` |
|---|---|---|
| `vidbyte/workflows` | absent | 9 modules |
| `vidbyte/harnesses` | 2 modules (old namespace client) | 13 modules (execution envelope) |
| `vidbyte/config` | absent | 4 modules |

`vidbyte/workflows` landed in commit `ef36015` (2026-07-13, SDK #268) and the harness
execution contract in `ff6dfd6` (2026-07-19, SDK #297) — both after 0.1.0 was cut, and
`version` in `pyproject.toml` on main is still `0.1.0`, so the release cannot be
refreshed without a bump. The packaging config is `include = ["vidbyte*"]`, so this is a
release-cadence gap, not a packaging bug.

Therefore the existing install line, `%pip install -q vidbyte-sdk`, **cannot** run these
notebooks. `github.com/cerredz/Vidbyte-SDK` is public (verified), so the resolution is a
SHA-pinned git install. See §6.1 and §10; this is the one place the change departs from
an established repo convention, and §13 records the alternatives.

**Field guide.** `field-guide/vidbyte-cookbook/` does not exist and is treated as empty.
`field-guide/vidbyte-sdk/runtime-boundaries.md` carries one memory that applies here even
though we are not modifying the SDK: *"Keep model usage accounting agent-owned — propagate
and use the agent's `UsageTracker`; the tracker is the shared source for exact
provider-reported usage and final rollups."* The RLM cost comparison in §6.2 therefore
reads `agent.get_usage()` / `agent.get_cost_usd()` and never counts tokens by hand.

**Terminology decision.** "Graph engineering" is interpreted as *designing an agent's
control flow as an explicit, validated state graph where code — not prompt instructions —
owns legal stage progression*. This is the SDK's own framing of `vidbyte.workflows`
("the reusable control-flow layer for harnesses where code, rather than prompt
instructions, must own legal stage progression"). It is taught by rebuilding AlphaCodium's
flow engineering. Recorded in §12 as confirmable.

---

## 4. Requirements

### Functional Requirements

**Shared across all three notebooks**

1. Each notebook must live at `sdk/<name>/<name>.ipynb`, be self-contained, and run
   top-to-bottom on a clean Python 3.11+ environment with a single provider key in a
   root `.env`.
2. Each notebook must install its dependencies in exactly one `%pip install` cell, at
   the top, pinning the SDK to git ref `f5cb7f42e1b7abda83a23751620fbb5444aa1ba5`.
3. Each notebook must load `.env` via `load_dotenv()` then `load_dotenv("../../.env")`
   and read `VIDBYTE_COOKBOOK_PROVIDER` / `VIDBYTE_COOKBOOK_MODEL`, defaulting to
   `openai` / `gpt-4.1`, and assert a provider key is present.
4. Each notebook must define a `Harness` subclass with class attributes `type` and
   `version = "1"`, override `async def run(self, request)`, and override
   `async def score(self, request, output)` to return a real reward in `[0.0, 1.0]`.
5. Every agent participating in a run must be created through `self.session(agent)`.
   Directly constructed agents are silently excluded from the trajectory and are
   forbidden.
6. Each notebook must load its config as an inline `Mapping` through `Harness.load(...)`
   and display the equivalent YAML in a markdown cell.
7. Each notebook must bind a `file_sink` and pass `collect=True`, then, in its final
   code cell, read the JSONL back and print `run_id`, `spec_id`, `status`, `reward`,
   agent count, and total turns.
8. Each notebook must carry at least one budget guard (`CostBudgetMiddleware` or
   `TokenBudgetMiddleware`) and one runtime guard (`RuntimeLimitMiddleware`) on every
   agent it constructs.
9. Each notebook must contain a naive-baseline cell that visibly underperforms or fails,
   executed before the architecture that fixes it.
10. Each major section must end with a specific, content-anchored reflection question.
11. Each notebook must mark its orchestration-core cells with a sentinel comment
    (`# [rlm-core]`, `# [envgen-core]`, `# [graph-core]`) importing only stdlib +
    pydantic, so a driver script can exec them with no network and no key.
12. Each notebook must print an estimated model-call count and USD cost range in its
    constants section.

**RLM notebook (`sdk/rlm/rlm.ipynb`)**

13. Must construct a synthetic corpus of at least `HAYSTACK_CHARS = 400_000`
    characters inline, with a target fact planted at roughly 78% depth.
14. Must expose a `repl(code)` tool over a persistent namespace dict in which the corpus
    lives as the variable `ctx`, so the root agent's context window never contains it.
15. The REPL namespace must expose `llm(prompt, text)` (a leaf sub-agent call) and
    `rlm(prompt, text)` (a depth-budgeted recursive descent), so recursion happens
    inside Python rather than as model-visible tool calls.
16. Must truncate any single REPL stdout to `MAX_REPL_STDOUT` characters and say so in
    the returned text.
17. Must enforce `MAX_DEPTH` and `MAX_SUB_CALLS`; exceeding either returns an error
    string to the model rather than raising.
18. Must reject rebinding of the reserved names `ctx`, `llm`, and `rlm`.
19. Must run a naive single-call baseline over a truncated corpus and print a comparison
    table of tokens, USD cost, and correctness for baseline vs RLM, sourced from
    `agent.get_usage()` / `agent.get_cost_usd()`.
20. `score()` must return `1.0` when the planted fact appears in the output, else `0.0`.

**RL environment generator (`sdk/rl-env-generator/rl_env_generator.ipynb`)**

21. Must define a pydantic `EnvSpec` and generate environments through `output_schema`,
    never by parsing free text.
22. Must demonstrate mode collapse by asking one agent for many "diverse" tasks in a
    single call and printing the near-duplicates it returns.
23. Must then generate per taxonomy-grid cell (`domain × skill × difficulty`), one call
    per cell, defaulting to a 2×2×1 grid.
24. Must run every candidate through a compiled `StateMachine` with stages
    `generate → schema_check → dedupe → solvability → discrimination → calibrate` and
    terminals `accepted` / `rejected`, using semantic rejection codes
    (`needs_regeneration`, `duplicate`, `unsolvable`, `non_discriminating`) that route
    back to `generate`.
25. The **solvability** gate must run a solver agent and require the environment's
    verifier to pass; the **discrimination** gate must run a null solver and require the
    verifier to fail. An environment failing either is rejected.
26. Must calibrate difficulty by pass@k with `k = CALIBRATION_K` (default 2) and attach
    the observed pass rate to the accepted `EnvSpec`.
27. Must compose verifiers from `vidbyte.evals` graders (`ExactMatchGrader`,
    `ContainsAllGrader`, `NumericMatchGrader`, `JSONSchemaGrader`) where the check is
    expressible, falling back to `LLMJudgeGrader` only where it is not, and must state
    why programmatic verifiers are preferred.
28. Must set `StateMachineSettings.max_transitions` sized as
    `grid_cells × (1 + MAX_REGENERATIONS) × STAGE_COUNT` and explain the sizing, since
    every selected transition attempt including a guard rejection consumes the budget.
29. Must write the accepted taskset to `taskset.jsonl` alongside the trajectory JSONL.
30. `score()` must return the acceptance rate (accepted / candidates generated).

**Graph engineering (`sdk/graph-engineering/graph_engineering.ipynb`)**

31. Must rebuild AlphaCodium-style flow engineering as a `StateGraph` over a frozen
    dataclass state, with stages `reflect → design_tests → generate_code → run_tests`
    plus a `repair` cycle, and terminals `solved` (SUCCEEDED) / `gave_up` (FAILED).
32. Must use at least one `CallableValidator`, one `SchemaValidator`, and one transition
    `guard`, and must demonstrate a cycle (`run_tests → repair → run_tests`).
33. The repair cycle must be bounded by a guard on an iteration counter routing to
    `gave_up` when exhausted, in addition to `max_transitions`.
34. Must run a naive one-shot codegen baseline on the same problem that passes the
    visible example and fails a hidden edge case, before running the graph.
35. Must print the `StateMachineResult` evidence — `terminal`, `status`, the ordered
    `transitions` with their outcome codes, and `duration_ms` — so the reader can read
    the path the run actually took.
36. Generated code must execute in a subprocess-free restricted namespace with a wall
    clock cap, and the notebook must state that this is a teaching guard, not a sandbox.
37. `score()` must return the fraction of hidden tests passed.

**Repo integration**

38. `.claude/skills/vidbyte-cookbook-example.md` must gain a "harness-example variant"
    subsection defining sections 4–6 for `Harness`-based examples and stating the
    `self.session(agent)` capture rule.
39. `README.md` and `sdk/README.md` example-index tables must each gain three rows.
40. Three offline verification scripts must exist under `scripts/` and exit non-zero on
    failure.

### Non-Functional Requirements

- **Cost.** Default constants must keep each notebook under roughly 30 model calls.
  Estimated ranges at `gpt-4.1` pricing: RLM ~$0.40–0.90 (dominated by the naive
  baseline), env generator ~$0.30–0.70, graph engineering ~$0.15–0.40. Each notebook
  prints its own estimate. The cookbook's "under five minutes" guidance is met only at
  default constants; scale-up knobs are named with their cost multiplier.
- **Observability.** Persistence and capture are automatic via `self.session(agent)`;
  no notebook writes tracing code. `AuditLogMiddleware` is offered as an optional cell.
- **Reliability.** Trajectory collection is fail-open by contract and must never fail a
  run. Notebooks must tolerate a missing or `None` reward. Structured-output validation
  failures must raise a clear, readable error rather than silently degrading.
- **Security.** No secrets in notebooks. The redaction pass runs before anything reaches
  a sink. Executing model-generated Python is called out as unsafe outside a real
  sandbox in both notebooks that do it (§6.3, §6.4).
- **Portability.** Provider and model are env-driven; switching to Anthropic requires no
  code change. Paths must be relative and must work on Windows.
- **Determinism of verification.** The offline scripts must not import `vidbyte`, must
  not touch the network, and must pass with no API key set.

---

## 5. High-Level Design

Three notebooks, one spine. The spine is deliberately identical in all three so that a
reader who works through one can skim the other two: **inline config → `Harness`
subclass → agents created only via `self.session(...)` → `execute()` → read the JSONL
back**. What differs between them is only what happens inside `run()`.

```
                        ┌──────────────────────────────────────────┐
  inline config dict ──▶│  Harness.load()  →  spec_id (sha256)      │
                        └──────────────────────────────────────────┘
                                          │
                        ┌─────────────────▼────────────────────────┐
                        │  Harness.execute(request)                 │
                        │    run_id = hrun_...                      │
                        │    ┌────────────────────────────────┐     │
                        │    │  run():  the algorithm          │     │
                        │    │  agents via self.session(a)     │     │
                        │    └────────────────────────────────┘     │
                        │    score(request, output) -> reward       │
                        └─────────────────┬────────────────────────┘
                                          │ finally, fail-open
              SessionStore ──(tag=run_id)─┴─▶ TrajectoryCollector ─▶ file_sink
              (operational)                    (redacted join)        trajectories.jsonl
```

**Notebook 1 — RLM.** The interesting decision is *where the recursion lives*. In the
real Recursive Language Model the root LM never sees the corpus; it manipulates it as a
Python variable and calls sub-LMs on slices. If recursion were expressed as model-visible
tool calls (e.g. `ForkConversationTool`), each sub-answer would re-enter the root's
window and the cost curve that makes RLM work would disappear. So `llm()` and `rlm()` are
plain Python callables bound into the REPL namespace, and the model writes
`answers = [llm(q, c) for c in chunks]` inside a *single* tool call. The corpus lives in
the namespace, never in a message.

```
   root agent ──repl(code)──▶ namespace { ctx: 400k str, llm(), rlm(), re, json }
        ▲                            │
        │  truncated stdout only     ├─ llm(prompt, chunk) ─▶ leaf BaseAgent (depth+1)
        └────────────────────────────┴─ rlm(prompt, chunk) ─▶ recursive descent (bounded)
```

**Notebook 2 — RL environment generator.** The interesting decision is that *diversity
is a sampling problem, not a prompting problem*, and that *a generated verifier is
untrustworthy until proven to discriminate*. One call asking for many diverse tasks
mode-collapses; the notebook shows this, then generates one call per taxonomy-grid cell.
Each candidate then passes a compiled `StateMachine` whose two most important gates run
in opposite directions: a real solver **must pass** the verifier (solvable) and a null
solver **must fail** it (discriminating). Skipping the second is how tasksets full of
always-true verifiers get built.

```
  grid cell ─▶ generate ─▶ schema_check ─▶ dedupe ─▶ solvability ─▶ discrimination ─▶ calibrate ─▶ [accepted]
                  ▲            │              │           │               │
                  └── needs_regeneration ─────┴─ duplicate┴─ unsolvable ──┴─ non_discriminating ─▶ [rejected]
```

**Notebook 3 — Graph engineering.** The interesting decision is what belongs in the graph
versus the prompt. A prompt that says "write tests first, then code, then fix failures"
is a suggestion; a graph that cannot reach `generate_code` until a validator confirms
`len(tests) >= MIN_TESTS` is a guarantee. The notebook rebuilds AlphaCodium's flow with
that distinction as its thesis, and prints the realized transition path so the reader
sees the graph route a failing run back through `repair` and then out to `gave_up` when
the guard trips.

```
  reflect ─▶ design_tests ─▶ generate_code ─▶ run_tests ──(all pass)──▶ [solved]
      ▲            │                              │
      │            └─ needs_more_tests            └─(tests_failed)─▶ repair ─┐
      └──────────────────────────────────────────────  guard: budget ────────┤
                                                        exhausted ─▶ [gave_up]
                                                        else ──▶ run_tests ◀─┘
```

**Key decisions.** (a) Build on `Harness` rather than hand-composing agents, because the
reward + trajectory export is the entire point of RL-shaped examples. (b) Inline `dict`
config rather than a YAML sidecar, because `Harness.load()` accepts a `Mapping` and the
one-notebook-per-folder rule survives; the YAML equivalent is shown as teaching. (c) One
PR containing all three, because they share the spine, the skill amendment, and the
README rows; splitting would create either a stacked-PR chain (which has orphaned work in
this workspace twice) or three copies of the same substrate.

---

## 6. Detailed Design

### 6.1 Shared spine and install pin

**File(s):** all three notebooks (sections 1, 4, 5, 6)
**Type:** New

#### What it does

Establishes the five-part structure every harness example repeats, and fixes the
install-source problem from §3.

#### Interface / API

```python
# Section 1 — the one install cell, in every notebook
%pip install -q "vidbyte-sdk @ git+https://github.com/cerredz/Vidbyte-SDK.git@f5cb7f42e1b7abda83a23751620fbb5444aa1ba5" python-dotenv pydantic

# Section 5 — the spine
from vidbyte import VidbyteSDK
from vidbyte.harnesses import Harness

sdk   = VidbyteSDK()
store = sdk.harnesses.memory_store()
sink  = sdk.harnesses.file_sink("./trajectories.jsonl")

class ExampleHarness(Harness):
    type = "rlm"          # must equal config["harness"]["type"]
    version = "1"         # code identity; folded into spec_id; NOT in the config

    async def run(self, request: dict) -> dict: ...
    async def score(self, request: dict, output: dict) -> float | None: ...

harness = ExampleHarness(store=store, sink=sink, collect=True)
harness.load(CONFIG)                       # CONFIG is an inline Mapping
result = await harness.execute(REQUEST)    # -> HarnessExecutionResult(output, run)
```

The config envelope is strict — `schema_version`, `harness`, `agents`, optional
`metadata` and `orchestration`; unknown top-level keys fail at `load()`. Each agent
entry requires a unique `name` and may carry `provider`, `model`, `system_prompt`,
`params`, `tools`.

#### Logic / Algorithm

1. Install pinned SDK + `python-dotenv` + `pydantic` in one cell.
2. `load_dotenv()`, then `load_dotenv("../../.env")`; read provider/model; assert a key.
3. Declare all tunable constants with inline comments and print the cost estimate.
4. Build `CONFIG` as an inline dict; render the YAML equivalent in the markdown cell.
5. Subclass `Harness`; build every agent through `self.session(agent)`.
6. `execute()`, then read `trajectories.jsonl` and print the record summary.

#### Edge Cases & Error Handling

- **`load()` before `execute()`** — omitted, raises `HarnessConfigurationError`. The
  spine always calls `load()` immediately after construction.
- **`self.session()` outside `execute()`** — raises; agents are therefore built *inside*
  `run()`, not at module scope. This is a real trap and gets a callout in the markdown.
- **Sink write failure** — swallowed by contract. The read-back cell must handle a
  missing file with a clear message rather than a traceback.
- **Sync `run()` bodies** cannot be interrupted by `timeout_seconds`; all three `run()`
  overrides are `async` and await every model call.
- **Reader on PyPI-only SDK** — a guard cell immediately after the install asserts
  `from vidbyte.harnesses import Harness` and `from vidbyte.workflows import StateGraph`
  import, with an error message naming the pin.

---

### 6.2 RLM harness

**File(s):** `sdk/rlm/rlm.ipynb`
**Type:** New

#### What it does

Rebuilds the Recursive Language Model: the corpus lives as a variable in a persistent
Python namespace, the root agent explores it through a REPL tool, and sub-LM calls made
from inside that namespace answer questions about slices.

#### Interface / API

```python
# [rlm-core]
@dataclass
class ReplBudget:
    max_depth: int
    max_sub_calls: int
    sub_calls_used: int = 0

class ReplEnvironment:
    def __init__(self, corpus: str, budget: ReplBudget, leaf: Callable[[str, str], str]) -> None: ...
    def execute(self, code: str) -> str: ...
    def _guard_reserved_names(self, code: str) -> str | None: ...
    def _run_in_namespace(self, code: str) -> str: ...
    def _truncate(self, text: str) -> str: ...
```

```python
@tool
def repl(code: str) -> str:
    """Run Python in a persistent namespace where `ctx` holds the full corpus."""
```

#### Logic / Algorithm

1. Build the corpus inline: `HAYSTACK_CHARS` of filler paragraphs with one planted
   sentence at ~78% depth. Deterministic given a fixed seed.
2. Construct `ReplEnvironment` with `ctx`, `llm`, `rlm`, `re`, `json`, `len` bound in the
   namespace and nothing else.
3. `execute(code)` → reject reserved-name rebinds → exec into the persistent namespace
   with stdout captured → truncate → return.
4. `llm(prompt, text)` builds a leaf `BaseAgent` through `self.session(...)`, runs it,
   increments `sub_calls_used`, returns the text.
5. `rlm(prompt, text)` recurses: if `depth >= max_depth`, degrade to `llm`; otherwise
   chunk and fan out, then aggregate with one leaf call.
6. Root agent runs with the operating-procedure system prompt and the `repl` tool.
7. Baseline cell: one direct call with the corpus truncated to the model's window.
8. Comparison cell: tokens and USD from `get_usage()` / `get_cost_usd()` on both paths.
9. `score()` — substring match on the planted fact.

#### Edge Cases & Error Handling

- **`print(ctx)`** returns 400k characters into a tool result and would blow the window.
  `_truncate` caps at `MAX_REPL_STDOUT` and appends an explicit
  `"[truncated: N of M chars]"` marker so the model learns to slice instead. Without
  this the first run looks broken; it is the single most important guard in the notebook.
- **Recursion blowup** — `ReplBudget` is checked in Python, not requested in the prompt.
  Exhaustion returns `"[budget exhausted]"` as a string so the model can adapt.
- **`ctx` rebinding** — `_guard_reserved_names` refuses and explains.
- **Exceptions inside `exec`** — caught, formatted as a traceback string, returned as
  tool output. A crashing snippet must not fail the harness run.
- **`CodeExecutionTool` is not used.** The SDK built-in at
  `vidbyte/tools/builtins/code_execution.py` is a simulation: it string-matches
  `print(...)` lines, `eval`s their contents with empty builtins, keeps no namespace
  between calls, and blacklists `exec(`. It cannot hold `ctx`. The notebook says this
  explicitly and defines its own tool — a deliberate, documented deviation from the
  "prefer built-ins" style rule.
- **Executing model-written Python** is unsafe outside a sandbox; stated in markdown.

---

### 6.3 RL environment generator

**File(s):** `sdk/rl-env-generator/rl_env_generator.ipynb`
**Type:** New

#### What it does

Generates a diversified taskset of verifiable environments, then proves each one is both
solvable and discriminating before accepting it, and labels its difficulty by pass@k.

#### Interface / API

```python
# [envgen-core]
class EnvSpec(BaseModel):
    env_id: str
    domain: str
    skill: str
    difficulty: str
    prompt: str
    fixtures: dict[str, str] = {}
    verifier_kind: Literal["exact", "contains_all", "numeric", "json_schema", "judge"]
    verifier_arg: str
    reference_solution: str
    observed_pass_rate: float | None = None

@dataclass(frozen=True)
class GenerationState:
    cell: GridCell
    candidate: EnvSpec | None = None
    accepted: tuple[EnvSpec, ...] = ()
    seen_fingerprints: frozenset[str] = frozenset()
    attempts: int = 0

class VerifierFactory:
    def build(self, spec: EnvSpec) -> BaseGrader: ...
class TasksetPipeline:
    def compile_graph(self) -> StateMachine[GenerationState]: ...
```

#### Logic / Algorithm

1. **Collapse demo** — one agent call requesting `N` diverse tasks; print them and a
   normalized-fingerprint duplicate count.
2. **Grid** — `DOMAINS × SKILLS × DIFFICULTIES` (default 2×2×1 = 4 cells).
3. **Graph** per cell, compiled once and reused across cells (the compiled machine
   serves concurrent independent runs by contract):
   - `generate` — `AgentStage` with `output_schema=EnvSpec`.
   - `schema_check` — `SchemaValidator`; rejects `needs_regeneration`.
   - `dedupe` — `CallableValidator` over normalized fingerprints; rejects `duplicate`.
   - `solvability` — solver agent runs the prompt; the built grader must pass; else
     `unsolvable`.
   - `discrimination` — a null solver (fixed uninformative answer) runs; the grader must
     **fail**; else `non_discriminating`.
   - `calibrate` — `CALIBRATION_K` cheap-solver samples; attach `observed_pass_rate`.
   - Terminals `accepted` (SUCCEEDED) / `rejected` (FAILED).
   - Rejection codes route back to `generate` with `WorkflowFeedback`; a guard on
     `attempts >= MAX_REGENERATIONS` routes to `rejected`.
4. **Verifier construction** — `VerifierFactory.build` maps `verifier_kind` to a grader:
   `exact → ExactMatchGrader`, `contains_all → ContainsAllGrader`,
   `numeric → NumericMatchGrader`, `json_schema → JSONSchemaGrader`,
   `judge → LLMJudgeGrader`. Dispatch is a dict, not an if/else ladder. Graders are
   invoked as `await grader.agrade(EvalCase(prompt=spec.prompt, expected=spec.verifier_arg), actual)`.
5. **Export** — accepted specs to `taskset.jsonl`; the run's trajectory to
   `trajectories.jsonl`.
6. `score()` — `len(accepted) / candidates_generated`.

#### Edge Cases & Error Handling

- **Every cell rejects** — the run still succeeds with an empty taskset and a `0.0`
  reward. The notebook prints the rejection-code histogram, which is the diagnostic.
- **`max_transitions` exhaustion** raises `TransitionLimitError`. Sizing is
  `cells × (1 + MAX_REGENERATIONS) × 6` and the markdown explains that *every* selected
  transition, including guard rejections, consumes budget — the common sizing mistake.
- **A grader that throws** — `ValidatorErrorPolicy.FAIL_CLOSED` (the default) turns an
  errored validator into a rejection rather than a crash; called out as intentional.
- **Non-determinism in calibration** — pass@k with small `k` is noisy; the notebook
  labels the number as an estimate and names `CALIBRATION_K` as the accuracy knob.
- **`PredicateGrader` is deliberately not used** — it grades a `RunProbe` (behavioral
  evals), not a text answer, so it does not fit verifier construction.
- **Verifier text is model-generated.** It is consumed as grader *arguments*, never
  `exec`'d — a deliberate narrowing versus generating verifier source code, which would
  be arbitrary code execution for no teaching gain.

---

### 6.4 Graph engineering harness

**File(s):** `sdk/graph-engineering/graph_engineering.ipynb`
**Type:** New

#### What it does

Rebuilds AlphaCodium-style flow engineering, using `vidbyte.workflows` so that legal
stage progression is owned by a compiled graph rather than by prompt instructions.

#### Interface / API

```python
# [graph-core]
@dataclass(frozen=True)
class CodeState:
    problem: str
    visible_example: TestCase
    reflection: str = ""
    tests: tuple[TestCase, ...] = ()
    code: str = ""
    failures: tuple[str, ...] = ()
    repairs: int = 0

class TestRunner:
    def run_all(self, code: str, tests: Sequence[TestCase]) -> tuple[str, ...]: ...
class FlowGraph:
    def compile_machine(self) -> StateMachine[CodeState]: ...
    def _add_stages(self, graph: StateGraph[CodeState]) -> None: ...
    def _add_routes(self, graph: StateGraph[CodeState]) -> None: ...
```

#### Logic / Algorithm

1. **Baseline** — one agent call: "solve this problem"; run the hidden tests; it passes
   the visible example and fails an edge case.
2. **Stages** — `reflect` (restate constraints and edge cases), `design_tests` (produce
   `TestCase`s via `output_schema`), `generate_code`, `run_tests`, `repair`.
3. **Gates** — `SchemaValidator` on the test list shape; `CallableValidator` requiring
   `len(tests) >= MIN_TESTS` (rejects `needs_more_tests` back to `design_tests`);
   `CallableValidator` on `run_tests` returning `passed()` when `failures` is empty and
   `rejected("tests_failed", ...)` otherwise.
4. **Routes** — `run_tests → solved` on success; `run_tests → repair` on `tests_failed`;
   `repair → run_tests`; `repair → gave_up` guarded by `repairs >= MAX_REPAIRS`.
5. **Execution** — `StateMachineSettings(max_transitions=..., timeout_seconds=...)`;
   `arun(CodeState(...))` returns `StateMachineResult`.
6. **Evidence cell** — print `terminal`, `status`, `duration_ms`, and each
   `TransitionRecord` as `source -(outcome)-> target`.
7. Wrapped in a `Harness`; `score()` = hidden tests passed / total.

#### Edge Cases & Error Handling

- **Infinite repair loop** — two independent bounds: the `repairs` guard and
  `max_transitions`. The guard is the graceful path (`gave_up`); the limit is the
  backstop (`TransitionLimitError`). The markdown explains why both exist.
- **Generated code that hangs or raises** — `TestRunner` executes in a restricted
  namespace with a wall-clock cap and converts any exception into a failure string.
  Stated as a teaching guard, not a sandbox.
- **State rollback is in-memory only** — a rejected candidate state is discarded, but any
  side effect a stage already performed is not undone. `TestRunner` is therefore pure.
- **Empty `reflection` or `code`** — validators reject with semantic codes rather than
  letting a blank artifact reach the next stage.

---

### 6.5 Offline verification scripts

**File(s):** `scripts/test_rlm.py`, `scripts/test_env_generator.py`,
`scripts/test_graph_engineering.py`
**Type:** New

#### What it does

Execs only the sentinel-marked cells from each notebook into a fresh namespace and drives
the orchestration core with fake duck-typed agents. No network, no key, no `vidbyte`
import.

#### Interface / API

```python
def load_core_namespace(nb_path: Path, sentinel: str) -> dict: ...
```

Mirrors `scripts/test_sakana_fugu.py`, including
`compile(src, "<core>", "exec", dont_inherit=True)` so the cell is compiled exactly as
written and does not inherit the driver's `__future__` flags (which breaks pydantic
forward refs).

#### Logic / Algorithm

Per notebook: load core → construct with fakes → assert behavior → exit non-zero on any
failure. Assertions:

- **RLM:** stdout truncation at the cap; `ctx` rebinding refused; depth budget degrades
  `rlm` to `llm` at `max_depth`; `max_sub_calls` exhaustion returns the budget string;
  exceptions in a snippet return a traceback string rather than raising.
- **Env generator:** duplicate fingerprints rejected as `duplicate`; a null-passing
  verifier rejected as `non_discriminating`; a failing solver rejected as `unsolvable`;
  `MAX_REGENERATIONS` exhaustion routes to `rejected`; `VerifierFactory` dispatch covers
  every `verifier_kind`.
- **Graph engineering:** the happy path terminates at `solved`; a permanently failing
  `TestRunner` terminates at `gave_up` after exactly `MAX_REPAIRS` repairs; too-few tests
  routes back to `design_tests`; the transition record sequence matches the expected path.

#### Edge Cases & Error Handling

Missing sentinel cells raise a clear `RuntimeError` naming the notebook, matching the
Fugu precedent, so a cell renumbering does not silently produce a vacuous pass.

---

### 6.6 Authoring-skill amendment

**File(s):** `.claude/skills/vidbyte-cookbook-example.md`
**Type:** Modified

Appends one subsection after the section-7 block. Sections 0–3 and 7 are unchanged;
4–6 are redefined for harness examples as **Config + middleware**, **Constructing the
harness**, **Running + the trajectory record**. It also records the two traps: agents must
be created via `self.session(agent)` (a directly constructed agent produces no error and
is silently absent from the trajectory), and `self.session()` is only valid during
`execute()`. Finally it records the pinned-git install line and why PyPI is insufficient.

---

### 6.7 Index updates

**File(s):** `README.md`, `sdk/README.md`
**Type:** Modified

Three rows in each example-index table, matching existing column structure
(`Example | Rebuilds | Core SDK pieces` in the root README; `Notebook | Rebuilds | The
architecture you'll build` in `sdk/README.md`). The root README's layout tree gains the
three folders.

---

## 7. Data Model Changes

No database. The change introduces three durable on-disk artifacts and three in-memory
typed shapes.

### 7.1 `trajectories.jsonl` (per notebook)

**Change type:** New (produced at runtime, git-ignored)

Shape is owned by the SDK's `TrajectoryRecord`; the notebooks only consume it:

```jsonc
{
  "schema_version": 1,
  "run_id": "hrun_<hex>",
  "task": { /* the request, redacted */ },
  "spec": { /* full resolved config, prompts inlined */ },
  "agents": [
    { "session_id": "...", "agent_name": "...",
      "turns": [ { "history": [...], "trace_artifact": {...}, "trace_events": [...] } ] }
  ],
  "output": { /* run() return value, redacted */ },
  "status": "succeeded",
  "reward": 1.0,
  "created_at": "2026-08-06T00:00:00+00:00"
}
```

**Migration strategy:** N/A — append-only run artifact, regenerated per run.

### 7.2 `taskset.jsonl` (env generator only)

**Change type:** New (produced at runtime, git-ignored)

One `EnvSpec` per line, as defined in §6.3. This is the file the graph-engineering
harness could consume as input; that wiring is documented as a "try next", not built.

### 7.3 In-memory typed state

**Change type:** New

`EnvSpec` (pydantic), `GenerationState` (frozen dataclass), `CodeState` (frozen
dataclass), `TestCase` (pydantic), `GridCell` (frozen dataclass), `ReplBudget`
(dataclass). Frozen where the workflow layer requires clone-and-replace semantics.

### 7.4 `.gitignore`

**Change type:** Modified — add `sdk/*/trajectories.jsonl`, `sdk/*/taskset.jsonl`, and
`sdk/*/.vidbyte/` so run artifacts are never committed.

---

## 8. API Changes

N/A — this change adds no HTTP endpoints, no service routes, and no MCP tools. It is
documentation-and-example code that consumes the existing `vidbyte-sdk` public surface.
The only externally visible contracts introduced are the two JSONL artifact shapes in
§7.1 and §7.2, which are consumed by the notebooks themselves.

---

## 9. File Change Manifest

| Action | File Path | Reason |
|--------|-----------|--------|
| CREATE | `docs/design/harness-examples.md` | This design doc |
| CREATE | `sdk/rlm/rlm.ipynb` | Recursive Language Model harness |
| CREATE | `sdk/rl-env-generator/rl_env_generator.ipynb` | Taskset + verifier generator harness |
| CREATE | `sdk/graph-engineering/graph_engineering.ipynb` | AlphaCodium-style validated-graph harness |
| CREATE | `scripts/test_rlm.py` | Offline core verification |
| CREATE | `scripts/test_env_generator.py` | Offline core verification |
| CREATE | `scripts/test_graph_engineering.py` | Offline core verification |
| MODIFY | `.claude/skills/vidbyte-cookbook-example.md` | Harness-example section variant + traps + install pin |
| MODIFY | `README.md` | Three example-index rows + layout tree |
| MODIFY | `sdk/README.md` | Three example-index rows |
| MODIFY | `.gitignore` | Ignore generated JSONL and session dirs |

**Totals: 7 created, 4 modified, 0 deleted.**

---

## 10. Dependencies & External Services

| Dependency | Version / Endpoint | Purpose | Risk |
|---|---|---|---|
| `vidbyte-sdk` | git `cerredz/Vidbyte-SDK@f5cb7f4` | `Harness`, `StateGraph`, graders, sessions, agents | **Primary risk.** PyPI 0.1.0 lacks `workflows` entirely and ships the pre-#297 `harnesses`. The pin is required until the SDK cuts a release; the pin must be refreshed if the harness or workflow API changes |
| `python-dotenv` | latest | `.env` loading, existing convention | None |
| `pydantic` | `>=2,<3` (SDK dep) | `output_schema` models | None |
| OpenAI or Anthropic API | provider key from `.env` | Model calls | Cost; mitigated by default constants and budget middleware |
| `git` on the reader's machine | any | Required by the pinned `pip install` from git | Readers without git get a clear pip error; the guard cell names the cause |

No new services. No Vidbyte platform credentials required — these are `sdk/` examples.

---

## 11. Rollout & Deployment

- **Feature flags:** N/A — additive example notebooks.
- **Breaking change:** No. No existing notebook, script, or doc changes behavior. The
  `.claude/skills` edit is additive; the four existing notebooks stay conformant to
  sections 0–7 as written.
- **Deployment order:** Single PR to `main` in `vidbyte-cookbook`. No coordination with
  other repos is required, because the SDK is consumed at an already-pushed commit.
- **CI:** `vidbyte-cookbook` has no `.github/` directory and no CI workflow — verified.
  The canonical local gate for this change is therefore:
  ```bash
  python scripts/test_rlm.py
  python scripts/test_env_generator.py
  python scripts/test_graph_engineering.py
  python -c "import json,sys;[json.load(open(p,encoding='utf-8')) for p in sys.argv[1:]]" \
      sdk/rlm/rlm.ipynb sdk/rl-env-generator/rl_env_generator.ipynb sdk/graph-engineering/graph_engineering.ipynb
  ```
  plus one live end-to-end run of each notebook with a real key before the PR leaves
  draft. The three scripts must exit 0 with no API key set.
- **Rollback:** revert the merge commit; nothing else consumes these files.
- **Post-merge follow-up (not in this PR):** when the SDK cuts a release containing
  `workflows` and the current `harnesses`, replace the git pin with a version pin across
  all three notebooks.

---

## 12. Open Questions

- [ ] **"Graph engineering" interpretation.** Read as *code-owned control flow via
      `vidbyte.workflows` `StateGraph`*, taught through AlphaCodium. If it meant knowledge
      graphs / graph-structured memory instead, §6.4 is the section that changes; the
      other two notebooks and the shared spine are unaffected.
- [ ] **AlphaCodium as the vehicle for notebook 3.** It scores well on recognizability
      and gives a natural cycle. A pure "flow engineering" example with a generic task
      would be simpler but less memorable. Confirm before implementation.
- [ ] **Ship as one PR or three?** Recommended as one, since all three share the spine,
      the skill amendment, and the README rows, and stacked PRs have orphaned work in
      this workspace before. Splitting means either a stack or three copies of §6.1.
- [ ] **`session.usage(prices=...)` vs `agent.get_usage()` for the RLM cost table.**
      `agent.get_usage()` / `get_cost_usd()` are confirmed on `BaseAgent` and align with
      the field-guide memory; whether the aggregate across leaf sessions is better read
      from `session.usage()` needs one experiment during implementation.
- [ ] **Default provider/model.** The repo default is `gpt-4.1`. RLM's leaf calls would
      be cheaper on a small model via the config's per-agent `model`. Confirm whether the
      notebook should hardcode a cheaper leaf model or keep one model throughout for
      portability.

---

## 13. Alternatives Considered

### Alternative 1: Plain notebooks without the `Harness` envelope

- **What:** Match the four existing notebooks exactly — hand-composed agents, no
  `Harness`, no trajectory export.
- **Why rejected:** The reward and the trajectory record are the substance of an
  RL-shaped example. Without them the RL framing is decorative, and the envelope — which
  exists, is documented in-repo, and was clearly built for this — stays invisible. The
  user also explicitly chose the `Harness` route.

### Alternative 2: A new top-level `harnesses/` folder in the cookbook

- **What:** A third top-level directory beside `api/` and `sdk/` with its own README.
- **Why rejected:** Splits the example index in two and adds structure to maintain for
  three files. `sdk/<name>/` already means "one notebook rebuilding one system," which is
  exactly what these are.

### Alternative 3: `ForkConversationTool` for RLM recursion

- **What:** Use the SDK's model-invoked fork tool as the recursive-call primitive.
- **Why rejected:** It runs one child per model-visible tool call and returns the child's
  answer into the parent's window. RLM's cost profile depends on fan-out happening inside
  a *single* tool call, in Python, with only the aggregate returning. Using the fork tool
  would produce a different (and worse) architecture wearing RLM's name.

### Alternative 4: `CodeExecutionTool` as the RLM REPL

- **What:** Use the SDK built-in instead of a custom `@tool`.
- **Why rejected:** It is a simulation. It string-matches `print(...)` lines, `eval`s
  their contents with empty builtins, blacklists `exec(`, and keeps no namespace between
  calls. It cannot hold `ctx`, which is the entire premise.

### Alternative 5: Generating verifier *source code* in the env generator

- **What:** Have the model emit `def check(output) -> bool` and `exec` it.
- **Why rejected:** Arbitrary code execution on the reader's machine for no teaching
  gain. Mapping a typed `verifier_kind` onto real `vidbyte.evals` graders is safer, uses
  a native SDK feature, and makes the "prefer programmatic verifiers" lesson concrete.

### Alternative 6: Vendoring the SDK or waiting for a PyPI release

- **What:** Copy SDK modules into the cookbook, or block until 0.2.0 ships.
- **Why rejected:** Vendoring guarantees drift and misrepresents the SDK surface.
  Blocking makes this change depend on a release decision in another repo. A SHA pin is
  reproducible, honest about what it needs, and trivially swapped for a version pin later.

### Alternative 7: A YAML sidecar per notebook instead of an inline config dict

- **What:** `sdk/rlm/harness.yaml` loaded via `Harness.load(path)`.
- **Why rejected:** Breaks the one-notebook-per-folder rule and makes the notebook
  non-self-contained. `Harness.load()` accepts a `Mapping`, so the inline dict is fully
  native; the YAML equivalent is shown in markdown, which teaches the production shape
  without the file.

---

## 14. Implementation Deviations

Recorded during implementation. Each is a deliberate departure from Sections 4–9,
with the reason it was necessary.

### 14.1 `CallableStage` instead of `AgentStage` (§6.3, §6.4)

**Deviation:** the design specified `AgentStage` for agent-running workflow stages.
The implementation uses `CallableStage` with an explicit
`await self.session(agent).arun(...)`.

**Why:** `AgentStage.run()` calls `agent.arun(prompt)` directly, and with the default
`fresh_fork=True` it first calls `agent.fork(...)` — a different object. Meanwhile
`Session.__init__` stores `self._agent = agent` and does **not** bind anything back
onto the agent, so persistence only happens through `Session.arun`. An `AgentStage`
therefore runs entirely outside the capture seam: the run succeeds and the exported
trajectory contains zero agent turns. FR5 requires every agent to be captured, so the
adapter cannot be used. Documented in both notebooks as a transferable lesson.

### 14.2 Three stages, not six, in the environment generator (FR24)

**Deviation:** FR24 named six stages (`generate → schema_check → dedupe → solvability
→ discrimination → calibrate`). The implementation has three — `generate`,
`solvability`, `calibrate`.

**Why:** `schema_check` and `dedupe` are *gates*, and the SDK's gate mechanism is a
validator, not a stage; they are `CallableValidator`s on `generate`. `discrimination`
needs the same grader calls as `solvability`, so it is one of three opposing checks
inside that stage (reference must pass, solver must pass, non-answer must fail),
yielding three distinct rejection codes. Every gate in FR24 and FR25 is present and
enforced; only the stage count changed. This also shrinks the transition budget, which
matters because of 14.3.

### 14.3 `max_transitions` is per-run, not per-notebook (FR28)

**Deviation:** FR28 specified `grid_cells × (1 + MAX_REGENERATIONS) × STAGE_COUNT`.
The implementation uses `(1 + MAX_REGENERATIONS) × STAGE_COUNT + 3`.

**Why:** the compiled machine is run once **per grid cell** (`machine.arun(...)` per
cell, with counters and records local to each run by contract), so the budget applies
per cell. Multiplying by `grid_cells` would have made the guard effectively
unreachable and let a runaway cycle burn every cell's budget.

### 14.4 A second guarded cycle in graph engineering (FR31–FR33)

**Deviation:** the design bounded only the repair cycle. The implementation adds
`MAX_TEST_ROUNDS`, a guard on the `design_tests → design_tests` transition, and a
`design_tests → gave_up` route on `budget_exhausted`.

**Why:** found by `scripts/test_graph_engineering.py`. With a scripted agent that
keeps returning a too-small suite, the unguarded `needs_more_tests` cycle spun until
`max_transitions` raised `TransitionLimitError` — a crash rather than a result. Every
cycle needs its own guard and its own `budget_exhausted` route out of its source
stage, because a rejected guard redirects from the same source keyed on the guard's own
code. This became one of the notebook's central lessons.

### 14.5 Retry counters live in the run ledger, not in state

**Deviation:** not specified in the design; discovered from `machine.py`.

**Why:** a validator rejection discards the candidate state and re-routes with the
committed state, so a counter incremented by a stage would be rolled back on every
rejection and never advance — an infinite cycle. The run ledger is explicitly
non-transactional and is the correct home. Both notebooks document this.

### 14.6 `subprocess` instead of `multiprocessing` for candidate code (§6.4)

**Deviation:** the design implied an in-process restricted namespace; the first
implementation used `multiprocessing`.

**Why:** `multiprocessing` spawn (the default on Windows and macOS) re-imports
`__main__` to start a child, so a target function defined in a notebook cell is not
importable and the runner fails outright. A self-contained driver program handed to
`sys.executable -I` on stdin has no such requirement and behaves identically on every
platform. This also strengthened the honest caveat: process isolation is not a sandbox.

### 14.7 `SchemaValidator` signature (§6.4)

**Deviation:** the design sketched a JSON-schema dict with an `extractor`. The real
API is `SchemaValidator(schema, *, selector=..., strict=..., reject_code=...)` where
`schema` goes through `pydantic.TypeAdapter` — so it takes the `TestSuite` **type** and
a `selector`.

### 14.8 Verification scripts gained a second layer (§6.5, FR40)

**Deviation:** the design specified stdlib-only scripts. `test_env_generator.py` and
`test_graph_engineering.py` additionally compile the notebook's **real** `StateGraph`
and drive every terminal path with fake agents and fake graders, when
`vidbyte.workflows` is importable; they print `SKIP` and still exit 0 otherwise.

**Why:** the stdlib layer cannot reach route declarations, guard redirects, or cycle
bounds — and that is where the defects were (14.3, 14.4 were both found this way). No
API key is required, so the gate stays key-free as FR40 requires. No new files.

### 14.9 Middleware signatures corrected against the SDK

The authoring skill documented `CostBudgetMiddleware(max_cost_usd=...)`,
`ModelRetryMiddleware(max_retries=...)`, `LoopDetectionMiddleware(max_repeats=...)`,
and `RuntimeLimitMiddleware(max_iterations=...)`. None of those kwargs exist. The real
signatures are `CostBudgetMiddleware(max_spend_usd=, cost_per_million_tokens=)`,
`ModelRetryMiddleware(max_attempts=)`, `LoopDetectionMiddleware(max_repeated_calls=,
window=)`, and `RuntimeLimitMiddleware(max_elapsed_seconds=, max_model_calls=,
max_tool_calls=)`. These notebooks use the verified names. **Four pre-existing
notebooks — `droid`, `deep-research`, `sierra-support`, `self-refine` — still pass the
non-existent kwargs and would raise `TypeError`.** That is a pre-existing defect
outside this change's scope; see the handoff follow-ups.

### 14.10 Hardening added after adversarial review

Two defects were found by an adversarial pass after implementation and are now fixed
and regression-tested. Both are additions beyond Sections 4–9.

**The reserved-name guard was porous.** It inspected only top-level `ast.Name`
assignment targets, so six binding forms clobbered `ctx` unchallenged: tuple
unpacking, list unpacking, starred targets, walrus, `import json as ctx`, and
`except E as ctx` — the last also *deletes* the name at block exit, so every later
cell raises `NameError`. The guard now matches any `Name` in `Store`/`Del` context
plus the four string-named binders (`ExceptHandler`, `alias`, `FunctionDef`/`ClassDef`,
`Global`/`Nonlocal`). Function parameters remain allowed: they bind locally and cannot
reach the module namespace.

**Neither graph was total.** Under the default `ValidatorErrorPolicy.FAIL_CLOSED`, a
validator that raises becomes a rejection carrying
`StateMachineSettings.validation_error_outcome` (`"validation_error"`). With no route
declared, a bug in any gate produced an unroutable-outcome error that hid the real
exception. Both graphs now route it to their failure terminal.

Three checks were **not** defects, verified against SDK source rather than assumed:
the run ledger is created per `arun()` (`_WorkflowRun.__init__`), so reusing one
compiled machine across grid cells is safe; `ContainsAllGrader`, `NumericMatchGrader`
and `JSONSchemaGrader` each read `expected` the way `VerifierFactory` supplies it; and
frozen dataclass state containing `frozenset` and pydantic models survives the
machine's clone path.

### 14.11 Verification not performed: a live notebook run

FR1 and §11 require one live end-to-end run of each notebook against a real provider.
**This was not done: no `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` is available in the
implementation environment, and no `.env` exists in the repo.**

The three adversarial reviews commissioned for this change were also cut short by an
account spend limit and returned no findings; the review recorded in 14.10 was
performed inline instead. Everything reachable
without a key was verified: notebook JSON validity and cell hygiene, the single-`%pip`
rule, section ordering, stdlib-only core cells, the pure logic of all three notebooks,
and real `StateGraph` compilation with every terminal path driven. The live run remains
the one outstanding gate and is called out in the handoff.

---

END OF DESIGN DOC
