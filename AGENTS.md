# Vidbyte Cookbook

The Vidbyte Cookbook is the runnable-examples repository for Vidbyte's two developer surfaces: the **Vidbyte API** — the REST and MCP surface of the learning platform, which generates quizzes, exams, roadmaps, and quick-hits and reads and writes persistent per-learner state — and the **Vidbyte SDK** (`vidbyte-sdk`), the Python framework for building agents with tools, managed context windows, structured output, tracing, and swappable runtimes. Reach for the API when you are building a product that needs durable learning features; reach for the SDK when you are building the agent itself.

The SDK examples all share one format and one premise: **rebuild a well-known production agentic system, minimal and from the ground up, in a single walkthrough notebook.** Systems like Factory's Droid or OpenAI's Deep Research are large products, but the architecture that makes each of them work fits in a few hundred lines, and building that skeleton yourself is the fastest way to understand both the system and the SDK. Each notebook narrates as it builds — what the real system does, which parts are load-bearing, the minimal version of each part, a live end-to-end run, and what the production system adds beyond the skeleton. This repository is small (22 tracked files) and deliberately so: one folder per rebuilt system, one notebook per folder.

> **This file is a Map.** It is a lossy compression of what this repository already contains in full — folder topology and what each folder is for, nothing that isn't derivable from the tree itself. It exists to answer *where do I look next*, not to be correct in every detail. It is expected to drift; regenerate it rather than patching it.

## File Index

**Root files:** `README.md` — the entry point, with the two-surface table and the full repository layout. `.env.example` — copy to `.env`; every notebook loads it, and it is the single place credentials are declared. `.vidbyte_evals.db` — a checked-in SQLite eval run registry produced by SDK eval examples. `.gitignore`.

### `.claude/`

Harness-local configuration for Claude Code when working inside this repository. It holds a single skill file that encodes the house format for cookbook examples, so a coding agent writing a new notebook follows the same narration structure as the existing ones. Contents are not expanded here — skill files are instructions for the agent, not repository structure.

### `api/`

Examples for the Vidbyte API: the REST and MCP surface of the learning platform. The API's two halves are content generation (quizzes, exams, roadmaps, and quick-hits produced from a topic, document, or video transcript, grounded in learning-science defaults such as retrieval practice, desirable difficulties, and interleaving) and learner state (persistent per-user mastery, spaced-repetition schedule, calibration, and gap map). The same capabilities are exposed as MCP tools, so any MCP-capable agent can generate study material and query learner context directly. Currently a README describing the planned example set rather than finished notebooks.

### `docs/`

Design documentation for the cookbook itself — the reasoning behind example selection and structure, not documentation of Vidbyte products. Read this before adding a new example to understand what a cookbook notebook is supposed to prove. It is small � three docs � because most of the reasoning for an example lives in the notebook's own narration.

#### `docs/design/`

One design doc per non-trivial example or example family. `harness-examples.md` defines what makes an example a *harness* example rather than a plain notebook; `sakana-fugu.md` and `self-refine-harness.md` cover their respective rebuilds. These are the authored rationale for why an example exists and what it must demonstrate, written before the notebook.

### `scripts/`

Offline test scripts that exercise the load-bearing cells of the harness notebooks without launching Jupyter or spending provider credits. Each script corresponds to one notebook — `test_rlm.py`, `test_graph_engineering.py`, `test_env_generator.py`, `test_sakana_fugu.py` — and imports the notebook's core logic to check it still runs against the pinned SDK. Run these after an SDK bump to find out which notebooks broke before opening any of them.

### `sdk/`

One self-contained notebook per rebuilt production agentic system, built on `vidbyte-sdk`. This is the substance of the repository: eight folders, eight notebooks, each a ground-up minimal reconstruction of a system you have heard of. `sdk/README.md` indexes them and states the shared premise. The last three (`rlm/`, `rl-env-generator/`, `graph-engineering/`) are **harness examples** — built on the SDK's `vidbyte.harnesses.Harness` envelope, each ending by exporting a `TrajectoryRecord` (task, full multi-agent trajectory, resolved config, scalar reward) as one JSONL line; they require a newer `vidbyte-sdk` than PyPI publishes and pin a git commit in their install cell.

#### `sdk/droid/`

Rebuilds Factory's Droid: an autonomous software-engineering agent that reads a codebase, plans a change, edits files, and verifies its own work. The notebook builds the filesystem tool surface, the plan-act-verify loop, and the context management that keeps a long editing session inside the window. Useful as the reference for how the SDK's filesystem and code-search tools compose into a real coding agent.

#### `sdk/deep-research/`

Rebuilds OpenAI's Deep Research as a planner/researcher/synthesizer pipeline. A planner decomposes a question into sub-questions, researchers gather and cite sources in parallel, and a synthesizer folds the findings into a single report. This is the canonical example for SDK multi-agent pipelines and for source-grounded output.

#### `sdk/sierra-support/`

Rebuilds Sierra's guardrailed customer-support agent. The load-bearing parts are the guardrails, not the conversation: what the agent is permitted to promise, when it must escalate, and how policy is enforced deterministically rather than by prompt. Demonstrates SDK middleware as a policy layer sitting outside the model's discretion.

#### `sdk/self-refine/`

Rebuilds a Reflexion-style planner/worker/debator refinement loop, where output is critiqued and revised across iterations rather than accepted on first generation. Shows how the SDK's reflexion and critic algorithms wire into an agent loop, and how to stop refining before it becomes an infinite argument. See `docs/design/self-refine-harness.md` for the rationale.

#### `sdk/sakana-fugu/`

Rebuilds Sakana's Fugu: multi-agent orchestration hidden behind a single model API, so callers see one model while a pool of vendors and specialized agents runs underneath. The notebook builds a Fugu facade, a multi-vendor pool, and route-around behavior when a vendor fails. See `docs/design/sakana-fugu.md`; the core cells are tagged so `scripts/test_sakana_fugu.py` can exercise them offline.

#### `sdk/rlm/`

Rebuilds a Recursive Language Model — a model that operates over a REPL environment, calling itself recursively on sub-problems rather than solving in one pass. A harness example: it ends by exporting a `TrajectoryRecord` with a scalar reward. This is the clearest demonstration of the SDK's harness envelope and trajectory export.

#### `sdk/rl-env-generator/`

Rebuilds a generator for diversified RL tasksets paired with discriminating verifiers — the environment-authoring half of RL infrastructure rather than the training half. Generates tasks that vary meaningfully and verifiers sharp enough to separate a good attempt from a lucky one. A harness example with `TrajectoryRecord` export; exercised offline by `scripts/test_env_generator.py`.

#### `sdk/graph-engineering/`

Rebuilds AlphaCodium-style flow engineering as a validated graph, where each node is a stage with explicit preconditions and the graph refuses to advance on invalid state. Maps directly onto the SDK's typed `workflows` layer with its validate-before-commit stages, branches, and guards. A harness example with `TrajectoryRecord` export; exercised offline by `scripts/test_graph_engineering.py`.
