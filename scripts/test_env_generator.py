"""Deterministic, offline verification of the RL environment generator.

Two layers, neither of which needs a provider key or the network:

1. Always runs — execs the cells marked `# [envgen-core]` (stdlib + pydantic, no
   vidbyte) and drives the pure decision functions the workflow validators adapt.
2. Runs when `vidbyte.workflows` is importable — execs the notebook's real graph
   cell, compiles the StateGraph, and drives every terminal path with fake agents
   and fake graders. This is what catches a mis-declared route or an unbounded cycle.

Run:  python scripts/test_env_generator.py
Exits non-zero if any test fails. Layer 2 prints SKIP when the SDK is absent.
"""
import asyncio
import json
import sys
import traceback
from pathlib import Path

NB_PATH = Path(__file__).resolve().parent.parent / "sdk" / "rl-env-generator" / "rl_env_generator.ipynb"
SENTINEL = "# [envgen-core]"


def load_core_namespace(nb_path: Path, sentinel: str) -> dict:
    """Exec every sentinel-marked code cell from the notebook into a fresh namespace."""
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    ns: dict = {}
    found = 0
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        src = cell["source"]
        src = "".join(src) if isinstance(src, list) else src
        if src.lstrip().startswith(sentinel):
            # dont_inherit=True keeps the cell's own semantics, notably for pydantic
            # forward references.
            exec(compile(src, "<envgen-core>", "exec", dont_inherit=True), ns)
            found += 1
    if found == 0:
        raise RuntimeError(f"No `{sentinel}` cells found in {nb_path.name}.")
    return ns


CORE = load_core_namespace(NB_PATH, SENTINEL)
EnvSpec = CORE["EnvSpec"]
Verdict = CORE["Verdict"]
GridCell = CORE["GridCell"]
GenerationState = CORE["GenerationState"]
TasksetPolicy = CORE["TasksetPolicy"]
expand_grid = CORE["expand_grid"]
fingerprint = CORE["fingerprint"]

VERIFIER_KINDS = ("exact", "numeric", "contains_all", "json_schema", "judge")


def make_spec(**overrides) -> "EnvSpec":
    """Builds a minimal valid EnvSpec, overriding any field the test cares about."""
    fields = {
        "env_id": "unit-demo-01",
        "domain": "unit conversion",
        "skill": "exact arithmetic",
        "difficulty": "medium",
        "prompt": "Convert 4.75 cubic metres per minute into litres per second.",
        "verifier_kind": "numeric",
        "expected": "79.1667",
        "reference_solution": "79.1667",
    }
    fields.update(overrides)
    return EnvSpec(**fields)


def policy(max_regenerations: int = 1, fingerprint_words: int = 12) -> "TasksetPolicy":
    """Builds a policy with explicit knobs so each test states its own assumptions."""
    return TasksetPolicy(fingerprint_words, max_regenerations)


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
def test_grid_expands_to_every_combination() -> None:
    """The taxonomy grid is the full cross product, in stable order, with no duplicates."""
    cells = expand_grid(("a", "b"), ("x", "y"), ("m",))
    assert len(cells) == 4, f"expected 4 cells, got {len(cells)}"
    assert len(set(cells)) == 4, "grid cells must be distinct"
    assert cells[0] == GridCell(domain="a", skill="x", difficulty="m")
    assert expand_grid(("a", "b"), ("x", "y"), ("m",)) == cells, "expansion must be deterministic"


def test_fingerprint_normalizes_and_bounds_length() -> None:
    """Fingerprints ignore case, punctuation, and anything past the word budget."""
    assert fingerprint("Convert 5 miles!", 12) == fingerprint("  convert 5 MILES?  ", 12)
    assert fingerprint("one two three four", 2) == "one two"
    assert fingerprint("one two zzz", 2) == fingerprint("one two qqq", 2), "tail beyond budget is ignored"


def test_env_spec_rejects_an_unknown_verifier_kind() -> None:
    """The typed contract fails at the boundary instead of deep inside a solver run."""
    try:
        make_spec(verifier_kind="vibes")
    except Exception:
        return
    raise AssertionError("EnvSpec should reject a verifier_kind outside the Literal")


def test_every_verifier_kind_is_accepted_by_the_contract() -> None:
    """All five documented verifier kinds construct, so the factory dispatch is exhaustive."""
    for kind in VERIFIER_KINDS:
        spec = make_spec(verifier_kind=kind, expected='{"type": "object"}' if kind == "json_schema" else "x")
        assert spec.verifier_kind == kind


def test_screen_rejects_missing_and_malformed_candidates() -> None:
    """A None candidate or a blank prompt/expected routes to regeneration, not onward."""
    p = policy()
    assert p.screen_candidate(None, frozenset()) is Verdict.NEEDS_REGENERATION
    assert p.screen_candidate(make_spec(prompt="   "), frozenset()) is Verdict.NEEDS_REGENERATION
    assert p.screen_candidate(make_spec(expected=""), frozenset()) is Verdict.NEEDS_REGENERATION


def test_screen_detects_a_near_duplicate_across_cells() -> None:
    """A prompt whose fingerprint was already accepted is rejected as a duplicate."""
    p = policy()
    spec = make_spec()
    seen = frozenset({fingerprint(spec.prompt, 12)})
    assert p.screen_candidate(spec, seen) is Verdict.DUPLICATE
    paraphrase = make_spec(prompt=spec.prompt.upper() + "   ")
    assert p.screen_candidate(paraphrase, seen) is Verdict.DUPLICATE, "normalization must catch casing"
    assert p.screen_candidate(make_spec(prompt="Name every service breaching its SLO."), seen) is Verdict.OK


def test_non_discriminating_verifier_is_rejected_first() -> None:
    """A verifier that accepts a non-answer is rejected even when everything else passes."""
    p = policy()
    verdict = p.judge_solvability(reference_passed=True, solver_passed=True, null_passed=True)
    assert verdict is Verdict.NON_DISCRIMINATING, f"got {verdict}"


def test_inconsistent_and_unsolvable_are_distinguished() -> None:
    """A self-contradicting spec and a merely hard spec produce different rejection codes."""
    p = policy()
    assert p.judge_solvability(reference_passed=False, solver_passed=False, null_passed=False) is Verdict.INCONSISTENT
    assert p.judge_solvability(reference_passed=True, solver_passed=False, null_passed=False) is Verdict.UNSOLVABLE
    assert p.judge_solvability(reference_passed=True, solver_passed=True, null_passed=False) is Verdict.OK


def test_difficulty_bands_are_monotonic_and_total() -> None:
    """Every pass rate in [0, 1] maps to a band, and the bands never invert."""
    p = policy()
    assert p.difficulty_label(1.0) == "trivial"
    assert p.difficulty_label(0.75) == "medium"
    assert p.difficulty_label(0.25) == "hard"
    assert p.difficulty_label(0.0) == "unsolved"
    ordering = ["unsolved", "hard", "medium", "trivial"]
    labels = [p.difficulty_label(rate / 20) for rate in range(21)]
    positions = [ordering.index(label) for label in labels]
    assert positions == sorted(positions), f"bands must not invert: {labels}"


def test_retry_budget_allows_exactly_max_regenerations() -> None:
    """may_retry permits the configured number of extra attempts and then stops."""
    zero = policy(max_regenerations=0)
    assert zero.may_retry(0) is True, "the first attempt is always allowed"
    assert zero.may_retry(1) is False, "with 0 regenerations, attempt 2 must be blocked"
    one = policy(max_regenerations=1)
    assert one.may_retry(1) is True
    assert one.may_retry(2) is False


def test_generation_state_is_frozen_and_carries_seen_forward() -> None:
    """State is immutable, so the workflow's clone-and-replace contract holds."""
    state = GenerationState(cell=GridCell("a", "x", "m"), seen=frozenset({"abc"}))
    try:
        state.candidate = make_spec()
    except Exception:
        assert state.verdicts == (), "a fresh state carries no verdicts"
        assert "abc" in state.seen
        return
    raise AssertionError("GenerationState must be frozen")


# --------------------------------------------------------------------------- #
# Layer 2 — the real compiled graph, driven with fakes (needs vidbyte, not a key)
# --------------------------------------------------------------------------- #
NULL_ANSWER = "I am not able to determine the answer from the information provided."


def load_graph_namespace(nb_path: Path) -> dict:
    """Execs the core cells plus the graph cell, seeding what earlier notebook cells bind."""
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    sources = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    graph_src = next((s for s in sources if "class TasksetGraph" in s), None)
    if graph_src is None:
        raise RuntimeError("graph cell not found in the notebook")
    ns: dict = {}
    for src in (s for s in sources if s.lstrip().startswith(SENTINEL)):
        exec(compile(src, "<envgen-core>", "exec", dont_inherit=True), ns)
    ns.update(GENERATOR_PROMPT="gen", SOLVER_PROMPT="solve", JUDGE_PROMPT="judge",
              NULL_ANSWER=NULL_ANSWER, PROVIDER="openai", MODEL="gpt-4.1",
              agent_middleware=lambda **kwargs: [])
    exec(compile(graph_src, "<envgen-graph>", "exec", dont_inherit=True), ns)
    return ns


class FakeAgent:
    """Returns one canned reply, standing in for a captured BaseAgent."""

    def __init__(self, content: str, structured) -> None:
        # Mirrors just enough of AgentMessage for the stages under test.
        self.content = content
        self.metadata = {"structured": structured} if structured is not None else {}

    async def arun(self, prompt: str, **kwargs):
        return self


class FakeHarness:
    """Supplies the graph's capture seam without sessions, a store, or a provider."""

    def __init__(self, spec) -> None:
        # Holds the spec the fake generator will "produce".
        self._spec = spec

    def captured_agent(self, name: str, prompt: str, schema, *, temperature: float):
        """Returns a fake agent whose structured output is the canned spec."""
        return FakeAgent(self._spec.reference_solution, self._spec if schema is not None else None)


class FakeVerifiers:
    """Grades from an explicit truth table instead of running real graders."""

    def __init__(self, *, reference: bool = True, solver: bool = True, null: bool = False) -> None:
        # Encodes the three opposing checks the solvability gate depends on.
        self._reference, self._solver, self._null = reference, solver, null

    async def passes(self, spec, answer: str) -> bool:
        """Answers the three probe questions the way this scenario requires."""
        if answer == NULL_ANSWER:
            return self._null
        if answer == spec.reference_solution:
            return self._reference and self._solver
        return self._solver


def drive_graph(graph_ns: dict, verifiers, *, seen=frozenset(), max_regenerations: int = 1):
    """Compiles the real graph with fakes and runs one cell to a terminal."""
    spec = make_spec_from(graph_ns)
    knobs = {"max_transitions": 9, "calibration_k": 2, "fingerprint_words": 12,
             "max_regenerations": max_regenerations, "domains": ["d"], "skills": ["s"], "difficulties": ["m"]}
    machine = graph_ns["TasksetGraph"](
        FakeHarness(spec), graph_ns["TasksetPolicy"](12, max_regenerations), verifiers, knobs
    ).compile_machine()
    state = graph_ns["GenerationState"](cell=graph_ns["GridCell"]("d", "s", "m"), seen=seen)
    return asyncio.run(machine.arun(state)), knobs


def make_spec_from(graph_ns: dict):
    """Builds a valid EnvSpec using the notebook's own model class."""
    return graph_ns["EnvSpec"](
        env_id="unit-demo-01", domain="unit conversion", skill="exact arithmetic",
        difficulty="medium", prompt="Convert 4.75 cubic metres per minute into litres per second.",
        verifier_kind="numeric", expected="79.1667", reference_solution="79.1667",
    )


def test_graph_paths() -> None:
    """The compiled graph reaches the right terminal on every interesting path."""
    ns = load_graph_namespace(NB_PATH)
    status = ns["MachineStatus"]

    ok, knobs = drive_graph(ns, FakeVerifiers())
    assert ok.status is status.SUCCEEDED and ok.terminal == "accepted", f"{ok.status}/{ok.terminal}"
    assert ok.state.accepted is not None and ok.state.accepted.observed_pass_rate == 1.0
    assert len(ok.transitions) <= knobs["max_transitions"], "happy path must fit the budget"

    bad, knobs = drive_graph(ns, FakeVerifiers(null=True))
    outcomes = [t.outcome for t in bad.transitions]
    assert bad.status is status.FAILED and bad.terminal == "rejected", f"{bad.status}/{bad.terminal}"
    assert "non_discriminating" in outcomes, outcomes
    assert "budget_exhausted" in outcomes, f"the retry guard must close the cycle: {outcomes}"
    assert len(bad.transitions) <= knobs["max_transitions"], f"cycle exceeded budget: {outcomes}"

    inconsistent, _ = drive_graph(ns, FakeVerifiers(reference=False))
    assert inconsistent.terminal == "rejected", inconsistent.terminal

    dup, _ = drive_graph(ns, FakeVerifiers(), seen=frozenset({fingerprint(make_spec_from(ns).prompt, 12)}))
    assert "duplicate" in [t.outcome for t in dup.transitions], [t.outcome for t in dup.transitions]

    strict, _ = drive_graph(ns, FakeVerifiers(null=True), max_regenerations=0)
    strict_outcomes = [t.outcome for t in strict.transitions]
    assert strict.terminal == "rejected", strict.terminal
    assert strict_outcomes.count("non_discriminating") == 1, f"no retry expected: {strict_outcomes}"


def test_raising_validator_is_routed() -> None:
    """A validator that raises terminates cleanly instead of becoming an unroutable outcome."""
    ns = load_graph_namespace(NB_PATH)
    original = ns["TasksetGraph"]._screen_gate

    def explode(self, ctx):
        raise RuntimeError("deliberate validator bug")

    ns["TasksetGraph"]._screen_gate = explode
    try:
        result, _ = drive_graph(ns, FakeVerifiers())
    finally:
        ns["TasksetGraph"]._screen_gate = original
    outcomes = [t.outcome for t in result.transitions]
    assert result.terminal == "rejected", f"{result.terminal} via {outcomes}"
    assert "validation_error" in outcomes, outcomes


def sdk_is_available() -> bool:
    """Reports whether the workflow layer can be imported for the layer-2 checks."""
    try:
        import vidbyte.workflows  # noqa: F401
    except Exception:
        return False
    return True


TESTS = [
    test_grid_expands_to_every_combination,
    test_fingerprint_normalizes_and_bounds_length,
    test_env_spec_rejects_an_unknown_verifier_kind,
    test_every_verifier_kind_is_accepted_by_the_contract,
    test_screen_rejects_missing_and_malformed_candidates,
    test_screen_detects_a_near_duplicate_across_cells,
    test_non_discriminating_verifier_is_rejected_first,
    test_inconsistent_and_unsolvable_are_distinguished,
    test_difficulty_bands_are_monotonic_and_total,
    test_retry_budget_allows_exactly_max_regenerations,
    test_generation_state_is_frozen_and_carries_seen_forward,
]


def main() -> int:
    """Runs the pure tests, then the graph tests when the SDK is importable."""
    tests = list(TESTS)
    if sdk_is_available():
        tests.append(test_graph_paths)
        tests.append(test_raising_validator_is_routed)
    else:
        print("SKIP  test_graph_paths (vidbyte.workflows not importable — install the pinned SDK to cover the graph)")
    failures = 0
    for test in tests:
        try:
            test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
