"""Deterministic, offline verification of the RLM REPL environment.

Loads sdk/rlm/rlm.ipynb, execs ONLY the cells marked `# [rlm-core]` (which import
just the standard library, no vidbyte), and drives `ReplEnvironment` with a fake
leaf runner. No network, no model, no API key.

Run:  python scripts/test_rlm.py
Exits non-zero if any test fails.
"""
import asyncio
import json
import sys
import traceback
from pathlib import Path

NB_PATH = Path(__file__).resolve().parent.parent / "sdk" / "rlm" / "rlm.ipynb"
SENTINEL = "# [rlm-core]"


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
            # dont_inherit=True: compile the cell exactly as written, never inheriting
            # this script's own __future__ flags.
            exec(compile(src, "<rlm-core>", "exec", dont_inherit=True), ns)
            found += 1
    if found == 0:
        raise RuntimeError(f"No `{sentinel}` cells found in {nb_path.name}.")
    return ns


CORE = load_core_namespace(NB_PATH, SENTINEL)
ReplEnvironment = CORE["ReplEnvironment"]
ReplBudget = CORE["ReplBudget"]
build_corpus = CORE["build_corpus"]
BUDGET_EXHAUSTED = CORE["BUDGET_EXHAUSTED"]
NEEDLE_FACT = CORE["NEEDLE_FACT"]


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #
class FakeLeaf:
    """Records every excerpt it is asked about and answers without any model."""

    def __init__(self, answer: str = "NOT FOUND") -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    async def __call__(self, prompt: str, text: str) -> str:
        self.calls.append((prompt, text))
        return NEEDLE_FACT if NEEDLE_FACT in text else self.answer


def build_environment(corpus: str, leaf: FakeLeaf, *, max_depth: int = 2, max_sub_calls: int = 16, max_stdout: int = 200, chunk_chars: int = 500):
    """Constructs a ReplEnvironment wired to a fake leaf runner with explicit budgets."""
    budget = ReplBudget(max_depth=max_depth, max_sub_calls=max_sub_calls)
    env = ReplEnvironment(corpus, budget, leaf, max_stdout=max_stdout, chunk_chars=chunk_chars)
    return env, budget


def run(env, code: str) -> str:
    """Executes one REPL snippet on a private event loop and returns its output."""
    return asyncio.run(env.execute(code))


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #
def test_corpus_plants_needle_at_depth() -> None:
    """The corpus contains the needle exactly once, near the requested depth."""
    corpus = build_corpus(20_000, NEEDLE_FACT, 0.78, 7)
    assert corpus.count(NEEDLE_FACT) == 1, "needle must appear exactly once"
    ratio = corpus.index(NEEDLE_FACT) / len(corpus)
    assert 0.70 <= ratio <= 0.86, f"needle depth {ratio:.2f} outside expected band"
    assert build_corpus(20_000, NEEDLE_FACT, 0.78, 7) == corpus, "corpus must be deterministic"


def test_trailing_expression_is_echoed() -> None:
    """A bare trailing expression is echoed like a real REPL, without an explicit print."""
    env, _ = build_environment("abcdef", FakeLeaf())
    assert "6" in run(env, "len(ctx)")


def test_namespace_persists_between_calls() -> None:
    """Variables defined in one snippet survive into the next."""
    env, _ = build_environment("abcdef", FakeLeaf())
    run(env, "marker = 41")
    assert "42" in run(env, "marker + 1")


def test_stdout_is_truncated_with_a_marker() -> None:
    """A large print is capped at max_stdout and says so, instead of flooding the window."""
    env, _ = build_environment("x" * 5_000, FakeLeaf(), max_stdout=200)
    out = run(env, "print(ctx)")
    assert len(out) < 400, f"expected truncation, got {len(out)} chars"
    assert "truncated" in out, "truncation must be announced to the model"
    reported = int(out.rsplit("of ", 1)[1].split(" ")[0])
    assert reported >= 5_000, f"truncation marker should report the withheld size, said {reported}"


REBIND_ATTACKS = (
    'ctx = "wiped"',                                    # plain assignment
    "del ctx",                                          # deletion
    "llm = None",                                       # a different reserved name
    "def rlm(a, b): return 1",                          # function shadowing
    "class ctx: pass",                                  # class shadowing
    "for ctx in [1]: pass",                             # loop target
    'ctx, spare = "wiped", 1',                          # tuple unpacking
    '[ctx] = ["wiped"]',                                # list unpacking
    "*ctx, tail = [1, 2, 3]",                           # starred target
    '(ctx := "wiped")',                                 # walrus
    "import json as ctx",                               # import alias
    "try:\n    1/0\nexcept Exception as ctx:\n    pass",  # except-as, which also DELETES ctx
    "ctx += 'x'",                                       # augmented assignment
)

ALLOWED_SNIPPETS = (
    "ctx_slice = ctx[:3]\nctx_slice",                   # a merely similar name
    "len(ctx)",                                         # plain read
    "def helper(ctx_arg): return len(ctx_arg)\nhelper(ctx)",  # a local parameter is harmless
)


def test_reserved_names_cannot_be_rebound() -> None:
    """Every Python binding form that could clobber ctx/llm/rlm is refused, and ctx survives."""
    for snippet in REBIND_ATTACKS:
        env, _ = build_environment("ORIGINAL", FakeLeaf(), max_stdout=400)
        out = run(env, snippet)
        assert out.startswith("Refused:"), f"{snippet!r} should be refused, got {out!r}"
        survived = run(env, "print(ctx)")
        assert "ORIGINAL" in survived, f"{snippet!r} clobbered ctx despite refusal: {survived!r}"


def test_legitimate_snippets_are_not_over_refused() -> None:
    """The guard must not block ordinary code that merely mentions a reserved name."""
    for snippet in ALLOWED_SNIPPETS:
        env, _ = build_environment("ORIGINAL", FakeLeaf(), max_stdout=400)
        out = run(env, snippet)
        assert not out.startswith("Refused:"), f"{snippet!r} should be allowed, got {out!r}"


def test_syntax_and_runtime_errors_are_returned_as_text() -> None:
    """A broken snippet returns an error string rather than raising out of the tool."""
    env, _ = build_environment("abcdef", FakeLeaf(), max_stdout=4_000)
    assert run(env, "def broken(:").startswith("SyntaxError:")
    assert "ZeroDivisionError" in run(env, "1 / 0")
    assert "NameError" in run(env, "undefined_name_here"), "runtime errors survive the echo path too"


def test_leaf_call_consumes_budget_then_degrades() -> None:
    """llm() spends the sub-call budget and returns the exhaustion marker past the ceiling."""
    leaf = FakeLeaf()
    env, budget = build_environment("abcdef", leaf, max_sub_calls=2, max_stdout=4_000)
    run(env, 'print(llm("q", "a"))')
    run(env, 'print(llm("q", "b"))')
    out = run(env, 'print(llm("q", "c"))')
    assert budget.sub_calls_used == 2, f"budget should stop at 2, saw {budget.sub_calls_used}"
    assert BUDGET_EXHAUSTED in out
    assert len(leaf.calls) == 2, "no model call may happen past the ceiling"


def test_recursive_descent_chunks_then_aggregates() -> None:
    """rlm() splits oversized text, recurses to max_depth, and aggregates one level up."""
    leaf = FakeLeaf()
    corpus = build_corpus(4_000, NEEDLE_FACT, 0.5, 3)
    env, budget = build_environment(corpus, leaf, max_depth=1, max_sub_calls=32, max_stdout=4_000, chunk_chars=500)
    out = run(env, 'print(rlm("where is the relay note?", ctx))')
    chunk_calls = [text for _, text in leaf.calls if len(text) <= 500]
    assert len(chunk_calls) >= 4, f"expected several chunk calls, saw {len(chunk_calls)}"
    assert budget.sub_calls_used == len(leaf.calls), "every leaf call must consume budget"
    assert "14 March 2031" in out, "the aggregate must carry the found fact upward"


def test_depth_zero_degrades_to_a_single_leaf_call() -> None:
    """With max_depth=0 the recursion collapses to one leaf call over the whole text."""
    leaf = FakeLeaf()
    env, budget = build_environment("y" * 5_000, leaf, max_depth=0, max_sub_calls=8, max_stdout=4_000, chunk_chars=500)
    run(env, 'print(rlm("q", ctx))')
    assert budget.sub_calls_used == 1, f"expected exactly one leaf call, saw {budget.sub_calls_used}"
    assert len(leaf.calls[0][1]) == 5_000, "the single call should see the whole text"


TESTS = [
    test_corpus_plants_needle_at_depth,
    test_trailing_expression_is_echoed,
    test_namespace_persists_between_calls,
    test_stdout_is_truncated_with_a_marker,
    test_reserved_names_cannot_be_rebound,
    test_legitimate_snippets_are_not_over_refused,
    test_syntax_and_runtime_errors_are_returned_as_text,
    test_leaf_call_consumes_budget_then_degrades,
    test_recursive_descent_chunks_then_aggregates,
    test_depth_zero_degrades_to_a_single_leaf_call,
]


def main() -> int:
    """Runs every test, printing one line each, and returns a non-zero exit code on failure."""
    failures = 0
    for test in TESTS:
        try:
            test()
            print(f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            print(f"FAIL  {test.__name__}")
            traceback.print_exc()
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
