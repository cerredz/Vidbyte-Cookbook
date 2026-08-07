"""Deterministic, offline verification of the graph-engineering harness.

Two layers, neither of which needs a provider key or the network:

1. Always runs — execs the cells marked `# [graph-core]` (stdlib + pydantic, no
   vidbyte) and drives `CodeRunner` and `extract_code` against real candidate code,
   including a deliberately infinite loop.
2. Runs when `vidbyte.workflows` is importable — execs the notebook's real graph cell,
   compiles the StateGraph, and drives the solved / repaired / gave-up paths with fake
   agents. This is what catches a mis-declared route or an unbounded repair cycle.

Run:  python scripts/test_graph_engineering.py
Exits non-zero if any test fails. Layer 2 prints SKIP when the SDK is absent.
"""
import asyncio
import json
import sys
import traceback
from pathlib import Path

NB_PATH = Path(__file__).resolve().parent.parent / "sdk" / "graph-engineering" / "graph_engineering.ipynb"
SENTINEL = "# [graph-core]"


def notebook_sources(nb_path: Path) -> list:
    """Returns the source of every code cell in the notebook, in order."""
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def load_core_namespace(nb_path: Path, sentinel: str) -> dict:
    """Exec every sentinel-marked code cell from the notebook into a fresh namespace."""
    ns: dict = {}
    found = 0
    for src in notebook_sources(nb_path):
        if src.lstrip().startswith(sentinel):
            exec(compile(src, "<graph-core>", "exec", dont_inherit=True), ns)
            found += 1
    if found == 0:
        raise RuntimeError(f"No `{sentinel}` cells found in {nb_path.name}.")
    return ns


CORE = load_core_namespace(NB_PATH, SENTINEL)
CodeRunner = CORE["CodeRunner"]
CodeState = CORE["CodeState"]
TestCase = CORE["TestCase"]
TestSuite = CORE["TestSuite"]
extract_code = CORE["extract_code"]
HIDDEN_TESTS = CORE["HIDDEN_TESTS"]
PROBLEM = CORE["PROBLEM"]
VISIBLE_EXAMPLE = CORE["VISIBLE_EXAMPLE"]

CORRECT_CODE = """
def rle_decode(encoded: str) -> str:
    out = []
    i = 0
    while i < len(encoded):
        start = i
        while i < len(encoded) and encoded[i].isdigit():
            i += 1
        count = int(encoded[start:i]) if i > start else 1
        out.append(encoded[i] * count)
        i += 1
    return "".join(out)
"""

NAIVE_CODE = """
def rle_decode(encoded: str) -> str:
    out = []
    for i in range(0, len(encoded), 2):
        out.append(encoded[i + 1] * int(encoded[i]))
    return "".join(out)
"""

LOOPING_CODE = """
def rle_decode(encoded: str) -> str:
    while True:
        pass
"""

RUNNER = CodeRunner(3.0)


# --------------------------------------------------------------------------- #
# Layer 1 — the pure runner and helpers
# --------------------------------------------------------------------------- #
def test_hidden_tests_are_a_real_suite() -> None:
    """The hidden suite covers the boundaries the problem statement promises."""
    inputs = [case["encoded"] for case in HIDDEN_TESTS]
    assert "" in inputs, "the empty-string boundary must be covered"
    assert any(len(i) > 3 and i[:2].isdigit() for i in inputs), "a multi-digit run must be covered"
    assert any(i.startswith("0") for i in inputs), "a zero-count run must be covered"
    assert "hidden" not in PROBLEM.lower(), "the problem statement must not leak the hidden suite"


def test_correct_code_passes_every_hidden_test() -> None:
    """The reference implementation is genuinely correct, so a 1.0 reward is reachable."""
    failures = RUNNER.failures(CORRECT_CODE, list(HIDDEN_TESTS))
    assert failures == (), f"reference implementation should pass everything, got {failures}"


def test_naive_code_fails_the_multi_digit_boundary() -> None:
    """The obvious two-characters-at-a-time solution fails, so the baseline is a real baseline."""
    failures = RUNNER.failures(NAIVE_CODE, list(HIDDEN_TESTS))
    assert failures, "the naive implementation must fail at least one hidden test"
    assert any("12x" in failure for failure in failures), f"expected a multi-digit failure, got {failures}"


def test_infinite_loop_is_bounded_not_hung() -> None:
    """A looping candidate is killed and reported as a timeout, not left to hang the run."""
    failures = CodeRunner(1.0).failures(LOOPING_CODE, [{"encoded": "3a", "expected": "aaa"}])
    assert len(failures) == 1 and "exceeded" in failures[0], f"expected a timeout report, got {failures}"


def test_broken_and_empty_candidates_are_ordinary_failures() -> None:
    """Syntax errors, a missing function, and empty output all come back as strings."""
    assert RUNNER.failures("", [])[0] == "no code was produced"
    assert RUNNER.failures("def (:", [{"encoded": "", "expected": ""}]), "a syntax error must be reported"
    missing = RUNNER.failures("def other(): pass", [{"encoded": "", "expected": ""}])
    assert any("rle_decode" in failure for failure in missing), missing


def test_runner_accepts_models_and_dicts() -> None:
    """The runner takes TestCase models from the graph and plain dicts from score()."""
    cases = [TestCase(encoded="3a", expected="aaa")]
    assert RUNNER.failures(CORRECT_CODE, cases) == ()
    assert RUNNER.failures(CORRECT_CODE, [{"encoded": "3a", "expected": "aaa"}]) == ()


def test_extract_code_handles_fenced_and_bare_replies() -> None:
    """Code extraction survives fenced blocks, language tags, and bare code."""
    assert extract_code("```python\nx = 1\n```") == "x = 1"
    assert extract_code("prose\n```\ny = 2\n```\nmore") == "y = 2"
    assert extract_code("z = 3") == "z = 3"


def test_code_state_is_frozen() -> None:
    """State is immutable so the workflow's clone-and-replace contract holds."""
    state = CodeState(problem=PROBLEM, visible_example=VISIBLE_EXAMPLE)
    try:
        state.code = "x"
    except Exception:
        assert state.repairs == 0 and state.cases == ()
        return
    raise AssertionError("CodeState must be frozen")


# --------------------------------------------------------------------------- #
# Layer 2 — the real compiled graph, driven with fakes
# --------------------------------------------------------------------------- #
def load_graph_namespace(nb_path: Path) -> dict:
    """Execs the core cells plus the graph cell, seeding what earlier notebook cells bind."""
    sources = notebook_sources(nb_path)
    graph_src = next((s for s in sources if "class FlowGraph" in s), None)
    if graph_src is None:
        raise RuntimeError("graph cell not found in the notebook")
    ns: dict = {}
    for src in (s for s in sources if s.lstrip().startswith(SENTINEL)):
        exec(compile(src, "<graph-core>", "exec", dont_inherit=True), ns)
    ns.update(REFLECT_PROMPT="r", TEST_DESIGN_PROMPT="t", CODE_PROMPT="c", REPAIR_PROMPT="p",
              PROVIDER="openai", MODEL="gpt-4.1", agent_middleware=lambda **kwargs: [])
    exec(compile(graph_src, "<graph-cell>", "exec", dont_inherit=True), ns)
    return ns


class FakeAgent:
    """Returns one canned reply, standing in for a captured BaseAgent."""

    def __init__(self, content: str, structured) -> None:
        # Mirrors just enough of AgentMessage for the stages under test.
        self.content = content
        self.metadata = {"structured": structured} if structured is not None else {}

    async def arun(self, prompt: str, **kwargs):
        return self


class ScriptedHarness:
    """Feeds each stage a scripted reply so the graph can be driven with no provider."""

    def __init__(self, suite, code_sequence: list) -> None:
        # Holds the test suite the designer returns and the codes the coder/repairer emit.
        self._suite = suite
        self._codes = list(code_sequence)
        self.code_calls = 0

    def captured_agent(self, name: str, prompt: str, schema, *, temperature: float):
        """Returns a fake agent whose reply depends on which stage asked for it."""
        if schema is not None:
            return FakeAgent("suite", self._suite)
        if name in ("coder", "repairer"):
            code = self._codes[min(self.code_calls, len(self._codes) - 1)]
            self.code_calls += 1
            return FakeAgent(f"```python\n{code}\n```", None)
        return FakeAgent("requirement list", None)


def drive_flow(ns: dict, suite, code_sequence: list, *, min_tests: int = 4, max_repairs: int = 3):
    """Compiles the real flow graph with fakes and runs it to a terminal."""
    knobs = {"min_tests": min_tests, "max_repairs": max_repairs, "max_test_rounds": 2, "max_transitions": 15,
             "exec_timeout_seconds": 3.0, "stage_timeout_seconds": 60.0}
    harness = ScriptedHarness(suite, code_sequence)
    machine = ns["FlowGraph"](harness, ns["CodeRunner"](3.0), knobs).compile_machine()
    state = ns["CodeState"](problem=ns["PROBLEM"], visible_example=ns["VISIBLE_EXAMPLE"])
    return asyncio.run(machine.arun(state)), harness, knobs


def full_suite(ns: dict):
    """Builds a suite large enough to clear the min_tests gate, using the hidden boundaries."""
    return ns["TestSuite"](cases=[ns["TestCase"](encoded=c["encoded"], expected=c["expected"]) for c in ns["HIDDEN_TESTS"]])


def thin_suite(ns: dict):
    """Builds a one-case suite that must be rejected by the min_tests gate."""
    return ns["TestSuite"](cases=[ns["TestCase"](encoded="3a", expected="aaa")])


def test_graph_paths() -> None:
    """The compiled graph reaches the right terminal on every interesting path."""
    ns = load_graph_namespace(NB_PATH)
    status = ns["MachineStatus"]

    solved, _, knobs = drive_flow(ns, full_suite(ns), [CORRECT_CODE])
    assert solved.status is status.SUCCEEDED and solved.terminal == "solved", f"{solved.status}/{solved.terminal}"
    assert solved.state.failures == (), solved.state.failures
    assert len(solved.transitions) <= knobs["max_transitions"]

    repaired, harness, _ = drive_flow(ns, full_suite(ns), [NAIVE_CODE, CORRECT_CODE])
    outcomes = [t.outcome for t in repaired.transitions]
    assert repaired.terminal == "solved", f"{repaired.terminal} via {outcomes}"
    assert "tests_failed" in outcomes, outcomes
    assert repaired.state.repairs == 1, f"expected exactly one repair, got {repaired.state.repairs}"

    gave_up, _, _ = drive_flow(ns, full_suite(ns), [NAIVE_CODE], max_repairs=1)
    outcomes = [t.outcome for t in gave_up.transitions]
    assert gave_up.status is status.FAILED and gave_up.terminal == "gave_up", f"{gave_up.status}/{gave_up.terminal}"
    assert "budget_exhausted" in outcomes, f"the repair guard must close the cycle: {outcomes}"
    assert outcomes.count("tests_failed") <= 2, f"repair cycle ran away: {outcomes}"

    thin, _, _ = drive_flow(ns, thin_suite(ns), [CORRECT_CODE], min_tests=4)
    thin_outcomes = [t.outcome for t in thin.transitions]
    assert "needs_more_tests" in thin_outcomes, thin_outcomes


def test_raising_validator_is_routed() -> None:
    """A validator that raises terminates cleanly instead of becoming an unroutable outcome."""
    ns = load_graph_namespace(NB_PATH)
    original = ns["FlowGraph"]._all_green

    def explode(self, ctx):
        raise RuntimeError("deliberate validator bug")

    ns["FlowGraph"]._all_green = explode
    try:
        result, _, _ = drive_flow(ns, full_suite(ns), [CORRECT_CODE])
    finally:
        ns["FlowGraph"]._all_green = original
    outcomes = [t.outcome for t in result.transitions]
    assert result.terminal == "gave_up", f"{result.terminal} via {outcomes}"
    assert "validation_error" in outcomes, outcomes


def sdk_is_available() -> bool:
    """Reports whether the workflow layer can be imported for the layer-2 checks."""
    try:
        import vidbyte.workflows  # noqa: F401
    except Exception:
        return False
    return True


TESTS = [
    test_hidden_tests_are_a_real_suite,
    test_correct_code_passes_every_hidden_test,
    test_naive_code_fails_the_multi_digit_boundary,
    test_infinite_loop_is_bounded_not_hung,
    test_broken_and_empty_candidates_are_ordinary_failures,
    test_runner_accepts_models_and_dicts,
    test_extract_code_handles_fenced_and_bare_replies,
    test_code_state_is_frozen,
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
