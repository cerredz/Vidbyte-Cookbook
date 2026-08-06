"""Deterministic, offline verification of the RLM harness core.

Loads sdk/rlm-harness/rlm_harness.ipynb, execs ONLY the cells marked
`# [rlm-core]` (which import just the stdlib plus pydantic, no vidbyte), and
drives the Answerer/schemas/benchmark logic with fake duck-typed agents.
No network, no model, no API key.

Run:  python scripts/test_rlm_harness.py
Exits non-zero if any test fails.
"""
import asyncio
import json
import sys
import traceback
from pathlib import Path

# --------------------------------------------------------------------------- #
# Load the core out of the notebook (only the `# [rlm-core]` cells)
# --------------------------------------------------------------------------- #
NB_PATH = Path(__file__).resolve().parent.parent / "sdk" / "rlm-harness" / "rlm_harness.ipynb"


def load_core_namespace(nb_path: Path) -> dict:
    """Exec every `# [rlm-core]` code cell from the notebook into a fresh namespace and return it."""
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    ns: dict = {"__name__": "rlm_core"}
    found = 0
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        src = cell["source"]
        src = "".join(src) if isinstance(src, list) else src
        if src.lstrip().startswith("# [rlm-core]"):
            # dont_inherit=True: compile the cell exactly as written, never inheriting
            # this harness's own __future__ flags (which would break Pydantic forward refs).
            exec(compile(src, "<rlm-core>", "exec", dont_inherit=True), ns)
            found += 1
    if found == 0:
        raise RuntimeError("No `# [rlm-core]` cells found in the notebook.")
    return ns


CORE = load_core_namespace(NB_PATH)
Answer = CORE["Answer"]
Verdict = CORE["Verdict"]
Answerer = CORE["Answerer"]
BENCHMARK_CASES = CORE["BENCHMARK_CASES"]
extract_value = CORE["extract_value"]
value_from_text = CORE["value_from_text"]
normalize_value = CORE["normalize_value"]
parse_verdict = CORE["parse_verdict"]
answer_text = CORE["answer_text"]


# --------------------------------------------------------------------------- #
# Fakes — duck-typed replies and agents
# --------------------------------------------------------------------------- #
class Reply:
    """A minimal duck-typed AgentMessage: content text plus optional structured payload."""

    def __init__(self, content="", structured=None):
        self.content = content
        self.metadata = {} if structured is None else {"structured": structured}


class FakeAgent:
    """Records calls and returns a fixed reply; last_result can be set by the test."""

    def __init__(self, reply: Reply):
        self.reply = reply
        self.last_result = None
        self.calls = 0

    def run(self, question):
        self.calls += 1
        return self.reply

    async def arun(self, question):
        return self.run(question)


class FakeReview:
    adversary_name = "verifier"
    content = '{"score": 4, "approved": false, "critique": "Wrong arithmetic."}'
    error = None


class FakeRound:
    round_index = 1
    reviews = (FakeReview(),)
    revised_worker_output = '{"value": "24", "reasoning": "8 paid apples x $3 = $24."}'


class FakeLastResult:
    initial_worker_output = '{"value": "27", "reasoning": "10 apples x $3 = $30."}'
    rounds = (FakeRound(),)
    final_output = '{"value": "24", "reasoning": "8 paid apples x $3 = $24."}'


# --------------------------------------------------------------------------- #
# Tests  (name, fn)  — fn raises AssertionError on failure
# --------------------------------------------------------------------------- #
def t_extract_value_structured_payload():
    assert extract_value(Reply(content="junk", structured=Answer(value="24", reasoning="r"))) == "24"


def t_extract_value_embedded_json():
    assert extract_value(Reply(content='{"value": "24", "reasoning": "r"}')) == "24"


def t_extract_value_prose_fallback():
    assert extract_value(Reply(content="twenty-four dollars")) == "twenty-four dollars"


def t_extract_value_structured_without_value_falls_back():
    assert extract_value(Reply(content='{"value": "5", "reasoning": "r"}', structured={"score": 1})) == "5"


def t_parse_verdict_valid_json():
    verdict = parse_verdict('{"score": 7, "approved": false, "critique": "Units wrong."}')
    assert verdict is not None and verdict.score == 7 and verdict.approved is False


def t_parse_verdict_embedded_json_in_prose():
    verdict = parse_verdict('Here is my review:\n{"score": 9, "approved": true, "critique": "Solid."}\nDone.')
    assert verdict is not None and verdict.score == 9 and verdict.approved is True


def t_parse_verdict_garbage_and_empty():
    assert parse_verdict("not json at all") is None
    assert parse_verdict("") is None
    assert parse_verdict(None) is None


def t_value_from_text():
    assert value_from_text('{"value": "24", "reasoning": "r"}') == "24"
    assert value_from_text("plain prose") is None


def t_normalize_value():
    assert normalize_value("24") == normalize_value("24.0") == "24"
    assert normalize_value("1/6") == "1/6"
    assert normalize_value("Wednesday") == "wednesday"
    assert normalize_value(None) is None


def t_answer_text_json_and_prose():
    rendered = answer_text('{"value": "48", "reasoning": "harmonic mean"}')
    assert "48" in rendered and "Reasoning" in rendered
    assert answer_text("plain prose") == "plain prose"


def t_answerer_run_returns_extracted_value_and_transcript():
    agent = FakeAgent(Reply(content='{"value": "42", "reasoning": "r"}'))
    a = Answerer(agent, name="t")
    value = a.run("q")
    assert value == "42" and agent.calls == 1
    assert a.last_transcript["kind"] == "single_shot"
    assert "42" in a.last_transcript["output"]


def t_answerer_arun_async_path():
    agent = FakeAgent(Reply(content='{"value": "8", "reasoning": "r"}'))
    a = Answerer(agent, name="t")
    value = asyncio.run(a.arun("q"))
    assert value == "8"


def t_answerer_run_raises_inside_event_loop():
    a = Answerer(FakeAgent(Reply("x")), name="t")

    async def probe():
        try:
            a.run("q")
        except RuntimeError:
            return True
        return False

    assert asyncio.run(probe()), "Answerer.run() must refuse to run inside an event loop"


def t_transcript_renders_adversarial_rounds():
    agent = FakeAgent(Reply("whatever"))
    agent.last_result = FakeLastResult()
    a = Answerer(agent, name="t")
    a.last_transcript = None
    transcript = a._transcript(agent.reply)
    assert transcript["kind"] == "adversarial"
    assert "27" in transcript["initial"] and "24" in transcript["final"]
    assert transcript["initial_value"] == "27" and transcript["final_value"] == "24"
    assert len(transcript["rounds"]) == 1
    review = transcript["rounds"][0]["reviews"][0]
    assert review["verdict"] is not None and review["verdict"].score == 4
    assert "24" in transcript["rounds"][0]["revision"]


def t_answerer_case_log_appends_one_entry_per_run():
    agent = FakeAgent(Reply('{"value": "8", "reasoning": "r"}'))
    a = Answerer(agent, name="t")
    a.run("q1")
    a.run("q2")
    assert len(a.case_log) == 2
    assert a.case_log[0]["kind"] == "single_shot" and a.case_log[1]["kind"] == "single_shot"


def t_model_name_defaults_to_wrapper_name():
    a = Answerer(FakeAgent(Reply("x")), name="baseline")
    assert a.model_name == "baseline"


def t_benchmark_shapes():
    assert len(BENCHMARK_CASES) == 12
    kinds = {c["kind"] for c in BENCHMARK_CASES}
    assert kinds == {"verifiable", "open"}
    verifiable = [c for c in BENCHMARK_CASES if c["kind"] == "verifiable"]
    open_cases = [c for c in BENCHMARK_CASES if c["kind"] == "open"]
    assert len(verifiable) == 8 and len(open_cases) == 4
    assert all(c["expected"] is not None for c in verifiable)
    assert all(c["expected"] is None and c["rubric"] for c in open_cases)


def t_benchmark_expected_answers_are_exact():
    pairs = [(c["expected"], c["prompt"]) for c in BENCHMARK_CASES if c["expected"] is not None]
    by_expected = {}
    for expected, prompt in pairs:
        by_expected.setdefault(expected, []).append(prompt)
    # The expected-answer set is pinned so the math cannot silently change.
    assert set(by_expected) == {"24", "750", "562", "7", "12", "Wednesday", "25", "19"}
    assert any(p.startswith("A store sells apples") for p in by_expected["24"])
    assert any(p.startswith("You invest $1,000") for p in by_expected["750"])
    assert any(p.startswith("You deposit $500 at 4%") for p in by_expected["562"])
    assert any(p.startswith("A tank loses 10%") for p in by_expected["7"])
    assert any(p.startswith("How many distinct ways") for p in by_expected["12"])
    assert any(p.startswith("If today is Monday") for p in by_expected["Wednesday"])
    assert any(p.startswith("A machine produces 15 widgets") for p in by_expected["25"])
    assert any(p.startswith("How many integers between 1 and 100") for p in by_expected["19"])


def t_answerer_logs_failed_cases_without_shifting():
    class BoomAgent(FakeAgent):
        def run(self, question):
            raise RuntimeError("boom")

    a = Answerer(BoomAgent(Reply("x")), name="t")
    try:
        a.run("q")
    except RuntimeError:
        pass
    assert len(a.case_log) == 1
    assert a.case_log[0]["kind"] == "error" and "boom" in a.case_log[0]["error"]


def t_core_cells_do_not_import_vidbyte():
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        src = cell["source"]
        src = "".join(src) if isinstance(src, list) else src
        if src.lstrip().startswith("# [rlm-core]"):
            assert "vidbyte" not in src, "core cells must not import vidbyte"


def t_answerer_clears_history_before_each_case():
    class HistoryAgent(FakeAgent):
        def __init__(self, reply):
            super().__init__(reply)
            self.history = ["stale-message"]

    agent = HistoryAgent(Reply(content="x"))
    a = Answerer(agent, name="t")
    a.run("q1")
    assert agent.history == [], "history must be cleared so one question never leaks into the next"
    a.run("q2")
    assert agent.history == []


TESTS = [
    ("extract_value: structured payload wins [happy]", t_extract_value_structured_payload),
    ("extract_value: embedded Answer JSON [fallback]", t_extract_value_embedded_json),
    ("extract_value: prose fallback [Hidden Failure]", t_extract_value_prose_fallback),
    ("extract_value: structured without value falls back [Edge Case]", t_extract_value_structured_without_value_falls_back),
    ("parse_verdict: valid JSON [happy]", t_parse_verdict_valid_json),
    ("parse_verdict: JSON embedded in prose (grader's own trick) [Hidden Failure]", t_parse_verdict_embedded_json_in_prose),
    ("parse_verdict: garbage and empty -> None [Silent Failure]", t_parse_verdict_garbage_and_empty),
    ("value_from_text: Answer JSON -> value; prose -> None [Edge Case]", t_value_from_text),
    ("normalize_value: formatting-only differences compare equal [Hidden Failure]", t_normalize_value),
    ("answer_text: JSON renders value+reasoning; prose passes through [Edge Case]", t_answer_text_json_and_prose),
    ("Answerer.run: extracted value + transcript [happy]", t_answerer_run_returns_extracted_value_and_transcript),
    ("Answerer.arun: async path (EvalRunner contract) [integration]", t_answerer_arun_async_path),
    ("Answerer.run: refuses inside an event loop [Hidden Failure]", t_answerer_run_raises_inside_event_loop),
    ("transcript: adversarial rounds render verdicts and revisions [integration]", t_transcript_renders_adversarial_rounds),
    ("Answerer: case log appends one transcript per run (flip stats) [integration]", t_answerer_case_log_appends_one_entry_per_run),
    ("Answerer: failed runs log kind=error, never shift alignment [Hidden Failure]", t_answerer_logs_failed_cases_without_shifting),
    ("Answerer: model_name defaults to wrapper name (registry keys) [Hidden Assumption]", t_model_name_defaults_to_wrapper_name),
    ("Answerer: clears history per case (no cross-case contamination) [Hidden Failure]", t_answerer_clears_history_before_each_case),
    ("benchmark: 12 cases, 8 verifiable + 4 open, exact expected [data]", t_benchmark_shapes),
    ("benchmark: expected answers map to the right prompts [data]", t_benchmark_expected_answers_are_exact),
    ("core cells: no vidbyte import at definition time [contract]", t_core_cells_do_not_import_vidbyte),
]


def main() -> int:
    """Run every test, print PASS/FAIL per case, and return a process exit code."""
    passed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"PASS  {name}")
            passed += 1
        except Exception:
            print(f"FAIL  {name}")
            traceback.print_exc()
    total = len(TESTS)
    print(f"\n{passed}/{total} tests passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
