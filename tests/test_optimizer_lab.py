from bench.optimizer_lab.packing import optimum
from bench.optimizer_lab.score import summarize
from bench.optimizer_lab.shared_context import render
from carpool.types import Source, Task


def test_packing_oracle_can_skip_adjacent_tasks_to_share_context():
    contexts = ("left", "right", "left", "right")

    def cost(group):
        return 10 + len({contexts[i] for i in group})

    assert optimum(4, 2, cost) == [(0, 2), (1, 3)]


def test_guard_keeps_original_layout_without_overlap_and_preserves_task_scope():
    one, two, three = ("A long left paragraph. " * 70,
                       "A long shared paragraph. " * 70,
                       "A long right paragraph. " * 70)

    def item(key, chunks):
        return Task(key, "What happened?", [Source(key, "\n\n".join(chunks))]), chunks

    disjoint = [item("1", [one]), item("2", [three])]
    assert render("guarded", disjoint) == render("grouped", disjoint)
    overlap = [item("1", [one, two]), item("2", [two, three])]
    prompt = render("guarded", overlap)
    assert prompt.count(two) == 1
    assert "Allowed passages: P1, P2" in prompt
    assert "Allowed passages: P2, P3" in prompt


def test_score_keeps_regression_when_quality_totals_tie_and_flags_missing_pairs():
    def row(arm, block, accepted):
        return dict(arm=arm, block=block, accepted=accepted,
                    input=10, cached=0, output=1, calls=1, seconds=0)

    result = summarize([
        row("grouped", "a-1", ["1"]), row("grouped", "a-2", ["2"]),
        row("guarded", "a-1", ["2"]),
    ], "grouped")["guarded"]
    assert result["accepted"] == result["reference_accepted"] == 1
    assert result["regressions"] == {"a-1": ["1"]}
    assert result["unmatched_blocks"] == ["a-2"]
    assert result["savings_95_pct_interval"] is None


def test_adaptive_ranking_keeps_two_passages_for_ambiguous_evidence():
    from bench.optimizer_lab.shared_context import rank_passages

    blocks = ["the amber label", "the violet label", "the crimson label", "the indigo label"]
    assert rank_passages("violet", blocks, adaptive=True) == [blocks[1]]
    assert rank_passages("amber violet", blocks, adaptive=True) == blocks[:2]
    assert rank_passages("violet", blocks, adaptive=False) == blocks[:2]


def test_shared_coverage_keeps_top_passage_and_bm25_pair_term_coverage():
    from bench.optimizer_lab.shared_context import _terms, rank_passages, shared_coverage

    shared = "availability schedule and contacts"
    items = [
        (Task("1", "orchid opening schedule", []),
         ["orchid opening orchid", shared, "separate schedule for orchids on holidays"]),
        (Task("2", "cedar reservations contacts", []),
         ["cedar reservations site", shared, "cedar address"]),
    ]
    chosen = shared_coverage(items)
    for task, blocks in items:
        expected = rank_passages(task.question, blocks, adaptive=False)
        terms = _terms(task.question)
        assert terms & _terms(" ".join(expected)) <= _terms(" ".join(chosen[task.id]))
        assert len(chosen[task.id]) <= 2


def test_sliced_repair_uses_the_same_full_prompt_for_a_failed_check():
    from types import SimpleNamespace
    from bench.optimizer_lab.coding_repair import OBJECTIVE, run

    class Session:
        index = 5
        repair = SimpleNamespace(path="fixture.py")

        def read(self):
            return "\n".join(f"{line + 1} pass" for line in range(20))

        def edit(self, arguments):
            self.value = arguments["replacement"]
            return True

        def test(self):
            return self.value == "1"

    class Model:
        def __init__(self):
            self.prompts = []

        def call(self, prompt, schema):
            self.prompts.append(prompt)
            keys = schema["required"]
            reply = '{"1": "1", "2": "0"}' if len(keys) == 2 else '{"' + keys[0] + '": "1"}'
            return reply, len(prompt), 0, 1, 0.0

    items = [(Task(key, "Fix it.", [Source(key, "full source")]), ["full source"]) for key in ("1", "2")]
    model = Model()
    result = run(model, "sliced", items, {key: Session() for key in ("1", "2")})
    assert result["accepted"] == ["1", "2"]
    assert result["first_pass_accepted"] == result["retries"] == 1
    assert model.prompts[1] == render("grouped", items[1:], constrained=True, objective=OBJECTIVE)


def test_typed_repair_serializes_a_scalar_without_code_generation():
    from bench.optimizer_lab.coding_repair import _literal, _typed_schema

    assert _typed_schema(["1"], {"1": bool})["properties"]["1"] == {"type": "boolean"}
    assert _literal(False, bool) == "False"
    assert _literal(True, int) is None
    assert _literal(3, float) == "3.0"
    assert _literal(1 << 4096, float) is None
    assert _literal(float("nan"), float) is None
    assert _literal("a'b", str) == repr("a'b")


def test_ranked_warm_prefix_is_shared_and_retains_source_order():
    from bench.optimizer_lab.prefix_cache import rank_shared_prefix

    source = ["orchid bloom", "cedar tree", "amber label", "violet petal"]
    text = "\n\n".join(source)
    items = [
        (Task("1", "violet", [Source("1", text)]), source),
        (Task("2", "orchid", [Source("2", text)]), source),
    ]
    chosen = rank_shared_prefix(items)
    assert [task.sources[0].text for task, _ in chosen] == ["orchid bloom\n\nviolet petal"] * 2
    assert items[0][0].sources[0].text == text


def test_tool_projection_keeps_semantic_constraints_and_defaults():
    from bench.optimizer_lab.tool_schema import render as render_tool, schema_for

    function = {"name": "find", "description": "Find a labeled item", "parameters": {
        "type": "dict", "required": ["label"], "properties": {
            "label": {"type": "string", "description": "Case-sensitive label"},
            "limit": {"type": "integer", "description": "Maximum matches", "default": 4},
        },
    }}
    projected = render_tool("split", function, "Look up a label")
    assert "Case-sensitive label" in projected
    assert 'limit (optional) Maximum matches {"default":4}' in projected
    assert schema_for(function) == {
        "type": "object", "properties": {"label": {"type": "string"}},
        "required": ["label"], "additionalProperties": False,
    }


def test_cache_schedules_preserve_dependencies_and_dispatch_lag():
    from bench.optimizer_lab.cache_schedule import Schedule, Stage

    stages = [
        Stage((0, 0, 1)), Stage((2, 2, 3)),
        Stage((0, 0, 4), (0,)), Stage((2, 2, 5), (1,)),
        Stage((0, 0, 6), (0, 3)),
    ]
    schedule = Schedule(stages, max_lag=2)
    exact = schedule.metrics(schedule.optimum())["prefill"]
    for arm in ("fifo", "prefix", "shortest", "lookahead", "beam"):
        order = schedule.plan(arm)
        assert sorted(order) == list(range(len(stages)))
        assert all(place <= i + 2 for place, i in enumerate(order))
        assert all(order.index(parent) < place for place, i in enumerate(order) for parent in stages[i].parents)
        assert exact <= schedule.metrics(order)["prefill"]


def test_literal_bindings_decline_partial_numbers_and_ambiguous_values():
    from bench.optimizer_lab.field_projection import witnesses

    schema = {"properties": {"seat_count": {"type": "integer"}, "fee": {"type": "number"}}}
    assert witnesses("seat count: 6; fee of 2.5.", schema) == {"seat_count": 6, "fee": 2.5}
    assert witnesses("seat count: 1,000. Fee is 2.5, but fee is now 4.", schema) == {}
    assert witnesses("seat count: 3.5; fee: 2e9.", schema) == {}


def test_revision_references_reconstruct_order_and_duplicate_passages():
    from bench.optimizer_lab.document_revision import patch_view

    before = ["first", "withdrawn", "last"]
    current = ["last", "new", "first", "new", "last"]
    refs, additions = patch_view(before, current)
    stored = {f"P{i}": text for i, text in enumerate(before, 1)}
    assert refs == ["P3", "N1", "P1", "N1", "P3"]
    assert [({**stored, **additions})[key] for key in refs] == current


def test_revision_uses_existing_routes_for_identical_and_unrelated_snapshots():
    from bench.optimizer_lab.document_revision import revisions

    before = ["old", "other"]
    repeated = revisions(before, before, "What changed?")
    unrelated = revisions(before, ["new"], "What changed?")
    assert repeated["overlay"] == repeated["exact-dedup"]
    assert unrelated["overlay"] == unrelated["latest-only"]


def test_repair_mutations_preserve_spec_and_cap_distinct_variants():
    import ast
    from bench.optimizer_lab.repair_probes import mutations

    prefix = 'def threshold(x=2):\n    """Return true above 10."""\n'
    source = prefix + '    return x >= 10\n'
    changes = list(mutations(source, 2, limit=3))
    assert len(changes) == len(set(changes)) == 3
    original = ast.parse(source).body[0]
    for changed in changes:
        candidate = ast.parse(changed).body[0]
        assert ast.dump(candidate.args) == ast.dump(original.args)
        assert ast.get_docstring(candidate) == ast.get_docstring(original)
        assert ast.dump(candidate.body[-1]) != ast.dump(original.body[-1])


def test_repair_query_prefers_splitting_the_largest_remaining_behavior_group():
    from bench.optimizer_lab.repair_probes import probe_partition

    unhelpful = probe_partition(["yes", "yes", "yes", "yes"])
    uneven = probe_partition(["yes", "yes", "yes", "no"])
    balanced = probe_partition(["yes", "no", "yes", "no"])
    assert balanced < uneven < unhelpful


def test_repair_probes_exclude_known_calls_and_generate_inputs_from_examples():
    from bench.optimizer_lab.repair_probes import probe_inputs

    examples = 'assert fn(2, "abc") > fn(3, "abc")\nassert fn(dynamic(), "abc") == 0'
    probes = probe_inputs(examples, "fn")
    assert [2, "abc"] not in probes
    assert [3, "abc"] not in probes
    assert [2, ""] in probes
    assert [0, "abc"] in probes


def test_repair_probes_include_equal_distance_thresholds_with_boundaries_enabled():
    from bench.optimizer_lab.repair_probes import probe_inputs

    examples = 'assert fn([1.0, 3.0], 0.5) is False'
    assert [[1.0, 3.0], 2.0] in probe_inputs(examples, "fn", boundaries=True)
    assert [[1.0, 3.0], 2.0] not in probe_inputs(examples, "fn")


def test_ambiguous_probe_counts_the_fallback_and_keeps_hidden_checks_out_of_prompts():
    from bench.optimizer_lab.repair_probes import compare_choices

    original = "def fn(x):\n    return x\n"
    variants = [f"def fn(x):\n    return {i}\n" for i in range(3)]

    class Judge:
        def observe(self, source, entry_point, inputs):
            assert entry_point == "fn"
            return ["False" if source in variants[:2] else "True"] * len(inputs)

        def run(self, source, check):
            assert check == "HIDDEN_ASSERTION"
            return source == variants[0]

    class Model:
        def call(self, prompt, schema, *, max_tokens):
            assert "HIDDEN_ASSERTION" not in prompt
            tokens = 10 if "expected result" in prompt else 30
            return '{"choice":"1"}', tokens, 0, 2, 0.1

    task = {"entry_point": "fn", "prompt": 'def fn(x):\n    """Describe it."""\n',
            "test": "HIDDEN_ASSERTION"}
    results = compare_choices(Judge(), Model(), task, original, "assert fn(2)",
                              variants, 0.0, boundaries=False)
    assert results["probe"]["fallback"]
    assert results["probe"]["calls"] == 2
    assert results["probe"]["tokens"] == 44
    assert results["probe"]["passed"]


def test_shared_decision_needs_a_common_selector_across_the_whole_group():
    from bench.optimizer_lab.shared_decisions import cover

    rows = [{"first", "last"}, {"last", "earliest"}, {"earliest", "first"}]
    assert all(rows[i] & rows[(i + 1) % 3] for i in range(3))
    assert len(cover(rows)) == 2


def test_seven_bit_correction_accounts_for_noisy_checks_and_multiple_errors():
    from itertools import product
    from collections import Counter
    from bench.optimizer_lab.parity_pilot import correct

    successes = Counter()
    for data in product((False, True), repeat=7):
        for checks in product((False, True), repeat=3):
            if not any(correct(data, checks)):
                successes[sum(data), sum(checks)] += 1
    assert successes == {(0, 0): 1, (1, 0): 7}


def test_common_selector_null_matches_exhaustive_small_case():
    from itertools import combinations
    from bench.optimizer_lab.shared_decisions import null_intersection

    pairs = list(combinations(range(4), 2))
    empty = sum(set(a).isdisjoint(b) for a in pairs for b in pairs)
    assert null_intersection([2, 2], 4)[0] == empty / len(pairs) ** 2
    assert 0 not in null_intersection([3, 4], 6)


def test_conformal_relevance_requires_a_single_plausible_class():
    from bench.optimizer_lab.relevance_cascade import classify, cutoff

    positives = [1] * 10
    negatives = [-1] * 10
    assert classify(2, positives, negatives) is True
    assert classify(-2, positives, negatives) is False
    assert classify(0, positives, negatives) is None
    assert classify(1, positives, positives) is None
    assert cutoff(positives, negatives) == 0


def test_contrastive_source_views_have_the_same_budget_and_preserve_source_order():
    from bench.optimizer_lab.contrastive_code import evidence

    lines = ["def decode(data):", "    parse = decoder(data)", "    read = file.read()",
             "    text = decode_text(read)", "    result = parse(text)", "    return result"]
    for arm in ("lexical", "contrast", "two-sided"):
        chosen = evidence(lines, "decode text", "read file", arm)
        assert chosen[0] == lines[0]
        assert len(chosen) == len(set(chosen)) == 4
        assert chosen == sorted(chosen, key=lines.index)


def test_residual_response_decodes_omitted_rows_and_rejects_unknown_keys():
    from types import SimpleNamespace
    from bench.optimizer_lab.residual_labels import predict

    class Model:
        def __init__(self, reply):
            self.reply = reply

        def call(self, prompt, schema):
            return self.reply, 10, 0, 1, 0.01

    rows = [(SimpleNamespace(text="sample", expected={"intent": "a"}), ["a", "b"], False)]
    assert predict(Model("{}"), rows, ["a", "b"], "residual")["accepted"] == ["0"]
    bad = predict(Model('{"3":"1"}'), rows, ["a", "b"], "residual")
    assert not bad["valid"] and bad["accepted"] == []


def test_cosqa_integer_labels_preserve_both_classes_and_reject_schema_drift():
    import pytest
    from bench.optimizer_lab.contrastive_code import reference_label

    assert reference_label({"label": 1}) is True
    assert reference_label({"label": 0}) is False
    with pytest.raises(ValueError):
        reference_label({"label": "1"})


def test_cascade_replay_charges_only_fallbacks_and_exposes_regressions():
    from bench.optimizer_lab.cascade_report import summarize

    generated = [dict(block=str(i), gold=True, prediction=True, accepted=["1"],
                      input=12, cached=4, output=1, arm="full", calls=1) for i in range(2)]
    scored = [dict(block=str(i), gold=True, encoder=False, selective=decision, encoder_tokens=4)
              for i, decision in enumerate((None, False))]
    result = summarize(generated, scored, "full")
    assert result["correct"] == {"generator": 2, "cascade": 1, "encoder": 0}
    assert result["regressions"] == ["1"]
    assert result["cascade_generator_calls"] == 1
    assert result["cascade_generator_tokens"] == 9
    assert result["cascade_encoder_tokens"] == 8


def test_code_views_keep_the_actual_docstring_out_of_the_body():
    from bench.optimizer_lab.relevance_cascade import source_views

    src = 'def run():\n    """one\ntwo"""\n    return "three"'
    doc, body = source_views(src)
    assert "one" in doc and "three" not in doc
    assert "two" not in body and 'return "three"' in body
    header, full = source_views('def run():\n    return "test"')
    assert header == "def run():" and full.endswith('return "test"')


def test_relevance_interaction_subtracts_both_biases_and_counts_all_three_inputs():
    from bench.optimizer_lab.relevance_interaction import combine

    components = [([5.5], [80], 0), ([2.0], [9], 0), ([1.0], [73], 0)]
    assert combine(components, 1, 1) == ([2.5], [162])
    assert combine(components, 1, 0) == ([3.5], [89])


def test_return_evidence_includes_producers_and_excludes_nested_function():
    from bench.optimizer_lab.return_slice import views

    src = """def solve(x):
    noise = distract(x)
    def nested():
        return unrelated()
    y = parse(x)
    z = normalize(y)
    return z"""
    result = views(src)
    assert result["returns"] == "z"
    assert result["slice"] == "parse(x) ; normalize(y) ; z"
    assert "distract" in result["prefix"] and "unrelated" not in result["slice"]


def test_paired_leads_exposes_complementarity_and_rejects_mismatched_blocks():
    import pytest
    from bench.optimizer_lab.paired_leads import summary

    row = {"block": "one", "gold": False, "predictions": {"method": False}}
    enc = {"block": "one", "gold": False, "encoder": True}
    gen = {"block": "one", "gold": False, "prediction": True}
    assert summary([row], [enc], [gen])["method"]["joint_recovered"] == ["one"]
    with pytest.raises(ValueError):
        summary([row], [enc], [dict(gen, block="two")])


def _fn(source, name="f"):
    import ast
    from bench.optimizer_lab.check_reuse import functions_in
    return dict(functions_in(ast.parse(source)))[name]


def test_check_reuse_canonical_form_matches_rewrites_and_rejects_behavior_changes():
    from bench.optimizer_lab.check_reuse import canonical_dump

    base = "def f(a, b):\n    total = a + b\n    if a > b:\n        return total\n    return not (a and b)\n"
    renamed = "def f(a, b):\n    s = a + b\n    if a > b:\n        return s\n    return not (a and b)\n"
    flipped = ("def f(a, b):\n    total = a + b\n    if not b < a:\n        return not (a and b)\n"
               "    return total\n")
    swapped = "def f(a, b):\n    total = a + b\n    if b < a:\n        return total\n    return (not a) or (not b)\n"
    commuted = "def f(a, b):\n    total = b + a\n    if a > b:\n        return total\n    return not (a and b)\n"
    mutant = "def f(a, b):\n    total = a - b\n    if a > b:\n        return total\n    return not (a and b)\n"
    key = canonical_dump(_fn(base))
    assert canonical_dump(_fn(renamed)) == key
    assert canonical_dump(_fn(swapped)) == key
    # `if not b<a: X else: Y` is NOT the same as the base branches, so flipped must differ unless bodies swap too.
    assert canonical_dump(_fn(flipped)) != key
    assert canonical_dump(_fn(commuted)) != key  # commuting `+` is only safe for some types
    assert canonical_dump(_fn(mutant)) != key


def test_check_reuse_edit_sites_cover_changed_statements_and_headers_only():
    from bench.optimizer_lab.check_reuse import edit_sites

    old = ("def f(x):\n    y = x + 1\n    if x > 2:\n        y = y * 2\n    else:\n        y = y - 1\n"
           "    return y\n")
    body_change = old.replace("y = y * 2", "y = y * 3")
    header_change = old.replace("if x > 2", "if x > 3")
    comment_only = old.replace("    y = x + 1\n", "    # note\n    y = x + 1\n")
    assert edit_sites(_fn(old), _fn(body_change)) == [4]
    assert edit_sites(_fn(old), _fn(header_change)) == [3]
    assert edit_sites(_fn(old), _fn(comment_only)) == []


def test_check_reuse_splits_are_deterministic_and_probe_agreement_uses_prefix():
    from bench.optimizer_lab.check_reuse import agree, is_dev, is_visible

    assert is_visible("tests/a.py::t") == is_visible("tests/a.py::t")
    assert {is_dev("carpool/replay.py"), is_dev("carpool/audit.py")} <= {True, False}
    old = {"p0|orig": "a", "p1|orig": "b", "p2|orig": "c"}
    assert agree(old, {"p0|orig": "a", "p1|orig": "b", "p2|orig": "x"}, 2)
    assert not agree(old, {"p0|orig": "a", "p1|orig": "b", "p2|orig": "x"}, 3)
    assert not agree(old, None, 1)


SHORT_TB = """FFF                                                                      [100%]
=================================== FAILURES ===================================
____________________________________ test_a ____________________________________
tests/test_m.py:3: in test_a
    def test_a(): assert half(4) == 2
                  ^^^^^^^^^^^^^^^^^^^
E   assert 3 == 2
E    +  where 3 = half(4)
____________________________________ test_b ____________________________________
tests/test_m.py:4: in test_b
    def test_b(): assert half(6) == 3
                  ^^^^^^^^^^^^^^^^^^^
E   assert 4 == 3
E    +  where 4 = half(6)
____________________________________ test_c ____________________________________
tests/test_m.py:5: in test_c
    def test_c(): assert half(1) == 0
                  ^^^^^^^^^^^^^^^^^^^
E   assert 1 == 0
E    +  where 1 = half(1)
=========================== short test summary info ============================
FAILED tests/test_m.py::test_a - assert 3 == 2
3 failed in 0.01s
"""


def test_failure_digest_groups_same_root_cause_and_reports_how_the_edit_is_localized():
    from bench.optimizer_lab.failure_digest import localizes, parse_failures, view_texts

    blocks = parse_failures(SHORT_TB)
    assert [b["name"] for b in blocks] == ["test_a", "test_b", "test_c"]
    views, _ = view_texts(SHORT_TB, head_bytes=200)
    assert len(views["cluster"]) < len(views["full"])
    assert "2 more test(s) fail the same way: test_b, test_c" in views["cluster"]
    assert views["line"].count("\n") == 3 and len(views["head"].encode()) <= 200
    # a wrong return value has no frame inside the function; only its name is visible
    assert localizes(views["cluster"], "carpool/m.py", 1, 2, "half") == "name"
    assert localizes(views["cluster"], "carpool/m.py", 1, 2, "other") == ""
    traced = "carpool/m.py:2: in half\n    return x\nE   TypeError: bad"
    assert localizes(traced, "carpool/m.py", 1, 2) == "frame"


def test_repeat_failure_identity_ignores_echoed_source_and_line_numbers_but_not_messages():
    from bench.optimizer_lab import repeat_failure as rf

    def block(echo, line, message):
        return {"lines": [f"carpool/batch.py:{line}: in parse_single", f"    {echo}", "    ^^^^^^^^", f"E   {message}"]}

    base = block("x = f(a, \"b\")", 111, "ValueError: bad 0.0012s")
    # Reformatted echo, shifted line number, different timing: same failure.
    assert rf.frames_view(base) == rf.frames_view(block("x = (f(a, 'b'))", 118, "ValueError: bad 0.0345s"))
    # A different error message or a different function in the frame is a different failure.
    assert rf.frames_view(base) != rf.frames_view(block("x = f(a, \"b\")", 111, "KeyError: bad"))
    other = {"lines": ["carpool/batch.py:111: in other_function"] + base["lines"][1:]}
    assert rf.frames_view(base) != rf.frames_view(other)


def test_repeat_failure_compose_puts_one_edited_function_into_a_different_version_of_the_file():
    from bench.optimizer_lab import repeat_failure as rf

    base = "def a():\n    return 1\n\n\ndef b():\n    return 2  # buggy\n"
    edited = "def a():\n    return 10\n\n\ndef b():\n    return 3\n"
    composed = rf.compose(base, edited, "a")
    assert "return 10" in composed and "return 2  # buggy" in composed and "return 3" not in composed


def _transcript(tmp_path, calls):
    """Write a minimal transcript: each call is (usage, assistant blocks, user-side blocks that follow)."""
    import json

    lines = []
    for i, (usage, blocks, after) in enumerate(calls):
        lines.append(json.dumps({"type": "assistant", "message": {"id": f"m{i}", "usage": usage, "content": blocks}}))
        if after:
            lines.append(json.dumps({"type": "user", "message": {"role": "user", "content": after}}))
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(lines) + "\n")
    return path


def test_session_tokens_splits_new_content_from_rewrites_and_resets(tmp_path):
    from bench.optimizer_lab import session_tokens as st

    def usage(read, written, out, fresh=0):
        return {"input_tokens": fresh, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out}

    use = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}
    result = {"type": "tool_result", "tool_use_id": "t1", "content": "x" * 400}
    path = _transcript(tmp_path, [
        (usage(0, 10_000, 50), [use], [result]),            # first call: reset
        (usage(10_000, 250, 60), [use], [result]),          # appended 50 output + ~200 of result
        (usage(0, 10_400, 40), [use], []),                  # cache expired: prompt rewritten
        (usage(2_000, 300, 10), [], []),                    # context replaced by a short summary
    ])
    calls = st.load(path)
    rows, interval, _ = st.analyse(calls)
    assert [r["reset"] for r in rows] == [True, False, False, True]
    assert rows[1]["new"] == 250 and rows[1]["rewrite"] == 0
    assert rows[2]["rewrite"] == 10_250 and rows[2]["new"] == 150
    summary = st.summarize(path)
    assert summary["resets"] == 2 and summary["tokens"]["rewrite"] == 10_250
    assert summary["duplicates_and_quotation"]["exact_repeat_bytes"] == 400  # the same result returned twice


def test_session_tokens_thinking_is_the_residual_unless_measured_and_buckets_count_reentry_twice(tmp_path):
    from bench.optimizer_lab import session_tokens as st

    text = {"type": "text", "text": "x" * 360}   # 100 tokens at 3.6 bytes per token
    call = {"usage": {"output_tokens": 1000}, "blocks": [text]}
    thinking, prose, argument, measured = st.call_output_parts(call)
    assert (round(thinking), round(prose), round(argument), measured) == (900, 100, 0, False)
    call["usage"]["output_tokens_details"] = {"thinking_tokens": 700}
    thinking, prose, argument, measured = st.call_output_parts(call)
    assert measured and thinking == 700 and round(prose) == 300  # the rest of the output is the visible text

    def usage(read, written, out):
        return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out}

    path = _transcript(tmp_path, [(usage(0, 5000, 100), [text], []), (usage(5000, 150, 50), [text], [])])
    summary = st.summarize(path, quotation=False)
    buckets = summary["M_buckets"]
    # first call's output re-enters the second prompt (counted twice), the last call's output does not
    assert buckets["assistant_prose"] > 0 and buckets["initial_prompt_and_resets"] == 5000


def test_turn_structure_merges_only_independent_read_only_calls_and_counts_repeats(tmp_path):
    from bench.optimizer_lab import turn_structure as ts

    assert ts.shell_is_read_only("git status && ls src") and ts.shell_is_read_only("grep -rn needle src | head")
    assert not ts.shell_is_read_only("python run.py") and not ts.shell_is_read_only("cat a > b")
    assert ts.shell_is_read_only("ls 2>/dev/null")

    def call(name, tool_input, result):
        use = {"type": "tool_use", "id": "t", "name": name, "input": tool_input}
        return {"blocks": [use], "after": [{"type": "tool_result", "tool_use_id": "t", "content": result}]}

    first = call("Grep", {"pattern": "alpha_token"}, "src/widget_manager.py:12: alpha_token")
    independent = call("Read", {"file_path": "docs/readme.md"}, "plain text")
    dependent = call("Read", {"file_path": "src/widget_manager.py"}, "class WidgetManager")
    edit = call("Edit", {"file_path": "src/widget_manager.py"}, "ok")
    # the second read does not use anything new from the first result; the third reads the file the first found
    merged, groups, read_only = ts.mergeable_calls([first, independent, dependent, edit])
    assert merged == [1] and read_only == [0, 1, 2] and groups == 3
    merged, _, _ = ts.mergeable_calls([first, dependent])
    assert merged == []

    a, b = ts.fit_fixed_overhead([(0, 100), (10, 100), (20, 100), (30, 100)])
    assert round(a) == 100 and abs(b) < 1e-6


def test_cache_breaks_classifies_misses_by_what_preceded_them(tmp_path):
    import json
    from bench.optimizer_lab import cache_breaks as cb, session_tokens as st

    def usage(read, written, out=10, one_hour=False):
        extra = {"cache_creation": {"ephemeral_1h_input_tokens": written}} if one_hour else {}
        return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out, **extra}

    def assistant(i, seconds, u, name="Bash"):
        stamp = f"2026-01-01T00:{seconds // 60:02d}:{seconds % 60:02d}+00:00"
        return {"type": "assistant", "timestamp": stamp, "message": {"id": f"m{i}", "usage": u, "content": [
            {"type": "thinking", "thinking": ""}, {"type": "tool_use", "id": f"t{i}", "name": name, "input": {}}]}}

    user_text = {"type": "user", "message": {"role": "user", "content": "next task"}}
    result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}
    events = [
        assistant(0, 0, usage(0, 20_000)),                          # start (reset)
        result, assistant(1, 10, usage(20_000, 500)),               # hit: reads the whole previous prompt
        user_text, assistant(2, 20, usage(12_000, 9_000)),          # U: new message, cache fell back to the base
        result, assistant(3, 30, usage(21_000, 300), name="Skill"),  # hit
        result, assistant(4, 40, usage(10_000, 11_600)),            # X: previous call was Skill, miss
        result, assistant(5, 50, usage(21_600, 200)),               # hit
        result, assistant(6, 60, usage(15_000, 7_000)),             # O: ordinary call, miss
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    calls = cb.load(path)
    rows, _, _ = st.analyse(calls)
    labels = cb.classify(calls, rows)
    assert [(l[0], l[1]) for l in labels[1:]] == [("O", False), ("U", True), ("O", False), ("X", True), ("O", False), ("O", True)]
    result = cb.pool([cb.session(path)])
    assert result["classes"]["U"]["rewrite_tokens"] == 8_500 and result["classes"]["X"]["misses"] == 1
    assert result["classes"]["O"]["calls"] == 4 and result["rewrite_tokens"] == 8_500 + 11_300 + 6_800
    assert result["miss_rate_after_user_message_by_thinking_in_previous_turn"]["with_thinking"]["misses"] == 1


def test_request_diff_detects_prefix_breaks_and_ignores_cache_markers():
    from bench.optimizer_lab import capture_proxy as cp, request_diff as rd

    base = {"tools": [{"name": "Bash"}], "system": [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": "task"},
                         {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                                                           {"type": "tool_use", "id": "1", "name": "Bash", "input": {}}]},
                         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "out"}]}]}
    grown = json_copy(base)
    grown["system"][0].pop("cache_control")                      # a moved marker is not a change
    grown["messages"] += [{"role": "assistant", "content": [{"type": "text", "text": "done"}]}]
    assert rd.compare(rd.flatten(base), rd.flatten(grown)) is None
    dropped = json_copy(grown)
    del dropped["messages"][1]["content"][0]                     # earlier thinking removed
    difference = rd.compare(rd.flatten(base), rd.flatten(dropped))
    assert difference["region"] == "messages" and difference["kind"] == "removed" and difference["item"] == "assistant:thinking"
    edited = json_copy(grown)
    edited["messages"][2]["content"][0]["content"] = "other"     # earlier tool result rewritten
    assert rd.compare(rd.flatten(base), rd.flatten(edited))["kind"] == "changed"
    tools = json_copy(grown)
    tools["tools"].insert(0, {"name": "Read"})                   # tool list changed: first block differs
    assert rd.compare(rd.flatten(base), rd.flatten(tools))["region"] == "tools"
    # the scripted upstream walks through a turn from the shape of the request alone
    assert cp.scripted_turn(base) == (1, 1)
    assert cp.scripted_turn({"messages": base["messages"] + [{"role": "assistant", "content": []},
                                                              {"role": "user", "content": "next"}]}) == (2, 0)


def json_copy(value):
    import json
    return json.loads(json.dumps(value))


def test_sizing_charges_rewrites_to_the_content_in_the_rewritten_tail_and_conserves_the_total(tmp_path):
    from bench.optimizer_lab import sizing

    assert dict(sizing._take_tail([("base_prompt", 100), ("tool_results:Bash", 50), ("thinking", 30)], 60)) == {
        "thinking": 30, "tool_results:Bash": 30}
    assert dict(sizing._take_tail([("base_prompt", 10), ("thinking", 30)], 60))["base_prompt"] == 30

    def usage(read, written, out):
        return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out}

    use = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "python run.py"}}
    result = {"type": "tool_result", "tool_use_id": "t1", "content": "y" * 4000}
    path = _transcript(tmp_path, [
        (usage(0, 10_000, 200), [use], [result]),
        (usage(10_000, 1_300, 150), [use], [result]),      # hit: writes only the new content
        (usage(5_000, 6_600, 100), [use], [result]),       # miss: the cache read only 5,000 of the 11,300-token prompt
    ])
    session = sizing.session(path)
    assert session["rewrite_tokens"] == 6_300 and session["uncached"] == 10_000 + 1_300 + 6_600 + 450
    pooled = sizing.pool([session])
    assert abs(pooled["attribution_check_total_over_uncached"] - 1.0) < 0.02
    rewritten = sum(parts.get("rewrite", 0) for parts in session["charge"].values())
    assert abs(rewritten - 6_300) < 1
    assert session["charge"]["tool_results:Bash"]["rewrite"] > 0  # the tail of the prompt is mostly tool results


def test_copy_share_counts_copied_lines_and_lossless_removals_without_storing_text(tmp_path):
    from bench.optimizer_lab import copy_share as cs

    source = "def compute_total(items):\n    return sum(item.price for item in items)\n"
    read_use = {"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": "a.py"}}
    numbered = "     1→def compute_total(items):\n     2→    return sum(item.price for item in items)\n"
    edit_use = {"type": "tool_use", "id": "e1", "name": "Edit",
                "input": {"file_path": "a.py", "old_string": "def compute_total(items):",
                          "new_string": "def compute_total(items, tax):\n    # brand new explanatory comment here"}}
    noisy = "\x1b[31mred\x1b[0m\nprogress 10%\rprogress 100%\n" + "same line repeated here\n" * 4 + "tail   \n"
    bash_use = {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "make"}}
    usage = {"input_tokens": 0, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 0, "output_tokens": 10}
    path = _transcript(tmp_path, [
        (usage, [read_use], [{"type": "tool_result", "tool_use_id": "r1", "content": numbered}]),
        (usage, [edit_use], [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]),
        (usage, [bash_use], [{"type": "tool_result", "tool_use_id": "b1", "content": noisy}]),
    ])
    report = cs.pool([cs.session(path)])
    edit = report["arguments_by_tool"]["Edit"]
    # only the old string (25 bytes + newline) is a verbatim line of the Read; the modified first line of the
    # new string is not, so a whole-line measure undercounts near-copies
    assert 0.2 < edit["copied_share"] < 0.35
    assert report["edit_old_strings"]["found_verbatim_in_earlier_result_share_of_bytes"] == 1.0
    assert report["edit_old_strings"]["shorter_than_40_bytes"] == 1.0
    assert report["read_line_number_prefix_share_of_read_bytes"] > 0.1
    by_tool = report["results_by_tool"]
    assert by_tool["Bash"]["lossless_removable_share"] > 0.3
    stages = report["lossless_removable_by_stage_share"]
    assert stages["ansi"] > 0 and stages["progress_redraws"] > 0 and stages["identical_runs"] > 0
    assert "compute_total" not in str(report)
    assert edit["near_copy_share_secondary"] > edit["copied_share"]  # the edited first line is a near copy


def test_copy_share_finds_a_multiline_old_string_in_numbered_read_output(tmp_path):
    from bench.optimizer_lab import copy_share as cs

    body = "first line of the function body\nsecond line of the function body"
    read_use = {"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": "a.py"}}
    numbered = "     1\u2192first line of the function body\n     2\u2192second line of the function body\n"
    edit_use = {"type": "tool_use", "id": "e1", "name": "Edit",
                "input": {"file_path": "a.py", "old_string": body, "new_string": "x"}}
    usage = {"input_tokens": 0, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 0, "output_tokens": 10}
    path = _transcript(tmp_path, [
        (usage, [read_use], [{"type": "tool_result", "tool_use_id": "r1", "content": numbered}]),
        (usage, [edit_use], [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]),
    ])
    report = cs.pool([cs.session(path)])
    assert report["edit_old_strings"]["found_share_of_count"] == 1.0


def test_speculate_counts_pure_repeats_of_the_last_check_as_hits_and_charges_misses(tmp_path):
    from bench.optimizer_lab import speculate as sp

    assert sp.core("cd /w && python -m pytest -q 2>&1 | tail -5") == "python -m pytest -q"

    def usage(out):
        return {"input_tokens": 0, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 0, "output_tokens": out}

    def bash(i, command):
        return {"type": "tool_use", "id": f"b{i}", "name": "Bash", "input": {"command": command}}

    def edit(i):
        return {"type": "tool_use", "id": f"e{i}", "name": "Edit", "input": {"file_path": "a.py", "old_string": "x", "new_string": "y"}}

    def result(ident, size, error=False):
        return {"type": "tool_result", "tool_use_id": ident, "content": "r" * size, "is_error": error}

    path = _transcript(tmp_path, [
        (usage(100), [bash(1, "pytest -q 2>&1 | tail -3")], [result("b1", 3500)]),          # the check, 1000 result tokens
        (usage(100), [edit(1)], [result("e1", 20)]),                                         # fires; next call repeats it
        (usage(300), [bash(2, "pytest -q")], [result("b2", 3500)]),                          # hit: saves 2 x 300
        (usage(100), [edit(2)], [result("e2", 20)]),                                         # fires; next call is a read
        (usage(50), [{"type": "tool_use", "id": "r1", "name": "Read", "input": {}}], [result("r1", 10)]),  # miss
        (usage(100), [edit(3)], [result("e3", 20, error=True)]),                             # failed edit: no firing
        (usage(10), [], []),
    ])
    report = sp.pool([sp.session(path)])
    assert report["firings"] == 2 and report["hits"] == 1
    assert report["saved_tokens"] == 600
    assert report["wasted_tokens"] == 2 * sp.HEADER_TOKENS + 1000     # one miss writes the 1,000-token check output
    assert report["next_call_after_successful_edit"]["repeat_check"]["calls"] == 1
    assert report["next_call_after_successful_edit"]["read"]["calls"] == 1


def _carry_transcript(tmp_path, strip, name):
    """Five calls in one tool loop where each new prompt grows by previous output + 0.25 x user-side bytes, then a user
    message; the next prompt either drops the loop's thinking (strip) or carries it."""
    outs, sizes = [1000, 1200, 800, 1500, 900], [400, 800, 1600, 2000]
    totals = [10_000]
    for i in range(1, 5):
        totals.append(totals[-1] + outs[i - 1] + int(0.25 * sizes[i - 1]))
    calls = []
    for i in range(5):
        read = 0 if i == 0 else totals[i - 1]
        use = {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": "ls"}} if i < 4 else None
        after = [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "x" * sizes[i]}] if i < 4 else [
            {"type": "text", "text": "next please"}]
        usage = {"input_tokens": 0, "cache_creation_input_tokens": totals[i] - read, "cache_read_input_tokens": read,
                 "output_tokens": outs[i]}
        calls.append((usage, [use] if use else [], after))
    grown = totals[4] + outs[4] + 2
    total = grown - (sum(outs) if strip else 0)
    read = 10_000 if strip else totals[4]
    calls.append(({"input_tokens": 0, "cache_creation_input_tokens": total - read, "cache_read_input_tokens": read,
                   "output_tokens": 300}, [], []))
    path = _transcript(tmp_path, calls)
    final = tmp_path / name
    path.rename(final)
    return final


def test_thinking_carry_recovers_reentry_and_the_drop_at_a_user_message(tmp_path):
    from bench.optimizer_lab import thinking_carry as tc

    stripped = tc.pool([tc.collect(_carry_transcript(tmp_path, True, "a.jsonl"))])
    assert abs(stripped["alpha_previous_output"] - 1.0) < 0.02 and abs(stripped["beta_tokens_per_user_side_byte"] - 0.25) < 0.02
    assert stripped["t2_events"] == 1 and 0.9 < stripped["rho_last_loop"] < 1.1

    carried = tc.pool([tc.collect(_carry_transcript(tmp_path, False, "b.jsonl"))])
    assert abs(carried["rho_last_loop"]) < 0.05


def _timed_transcript(tmp_path, calls, name="timed.jsonl"):
    """Like _transcript, with a timestamp (seconds from a fixed start) on each assistant event."""
    import datetime
    import json

    start = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    lines = []
    for i, (seconds, usage, blocks, after) in enumerate(calls):
        stamp = (start + datetime.timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")
        lines.append(json.dumps({"type": "assistant", "timestamp": stamp,
                                 "message": {"id": f"m{i}", "usage": usage, "content": blocks}}))
        if after:
            lines.append(json.dumps({"type": "user", "message": {"role": "user", "content": after}}))
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n")
    return path


def _hour_usage(read, written, out=100):
    return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
            "output_tokens": out, "cache_creation": {"ephemeral_1h_input_tokens": written}}


def test_keepalive_avoids_misses_whose_gap_fits_the_ping_budget(tmp_path):
    from bench.optimizer_lab import keepalive as ka

    use = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "ls"}}
    path = _timed_transcript(tmp_path, [
        (0, _hour_usage(0, 50_000), [use], [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]),
        (1800, _hour_usage(50_000, 1_000), [], [{"type": "text", "text": "next"}]),     # 30 min: warm
        (1800 + 3 * 3600, _hour_usage(10_000, 42_000), [], [{"type": "text", "text": "back"}]),  # 3 h: miss of 41,000
        (1800 + 33 * 3600, _hour_usage(10_000, 43_000), [], []),                         # 30 h: miss of 42,000
    ])
    report = ka.pool([ka.session(path)])
    assert report["gaps_over_lifetime"] == 2 and report["misses_after_such_gaps"] == 2
    generic = report["by_read_multiplier"]["generic_0.1"]
    assert generic["avoided_events"] == 1 and generic["avoided_rewrite_tokens"] == 41_000   # 3 pings fit in K = 20
    assert generic["pings"] == 3 + 20                                                      # 30 h needs 30, capped at 20
    cheap = report["by_read_multiplier"]["opus_sonnet_5.5_0.05"]
    assert cheap["avoided_events"] == 2                                                     # K = 40 covers 30 h


def test_lookback_counts_positions_with_runs_collapsed_and_bins_misses(tmp_path):
    from bench.optimizer_lab import lookback as lb

    uses = [{"type": "tool_use", "id": f"t{k}", "name": "Read", "input": {}} for k in range(3)]
    results = [{"type": "tool_result", "tool_use_id": f"t{k}", "content": "r"} for k in range(3)]
    many = [{"type": "text", "text": f"note {k}"} for k in range(25)]
    path = _timed_transcript(tmp_path, [
        (0, _hour_usage(0, 20_000), [{"type": "thinking", "thinking": ""}] + uses, results),   # 1 + 1 + 1 = 3 positions
        (10, _hour_usage(20_000, 500), [{"type": "text", "text": "ok"}], many),                  # 1 + 25 = 26 positions
        (20, _hour_usage(1_000, 20_000), [], []),                                                # miss of 19,500
    ])
    call = lb.st.load(path)[0]
    assert lb.positions(call) == 3
    report = lb.pool([lb.session(path)])
    assert report["with_attachments"]["bins"]["21-30"]["misses"] == 1
    assert report["with_attachments"]["share_of_miss_rewrite_tokens_over_window"] == 1.0


def test_loaders_drop_sidechain_and_synthetic_calls_and_mark_model_switches(tmp_path):
    import json
    from bench.optimizer_lab import cache_breaks as cb, session_tokens as st, split_threads

    def usage(read, written, out=10):
        return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read, "output_tokens": out}

    def assistant(i, u, model="model-a", **extra):
        return {"type": "assistant", "timestamp": f"2026-01-01T00:00:{i:02d}+00:00", **extra,
                "message": {"id": f"m{i}", "model": model, "usage": u, "content": [{"type": "text", "text": "ok"}]}}

    user = {"type": "user", "message": {"role": "user", "content": "go"}}
    events = [
        assistant(0, usage(0, 20_000)),
        user, assistant(1, usage(0, 3_000), isSidechain=True, agentId="a1"),  # subagent: other conversation
        user, assistant(2, usage(20_000, 500)),                               # main thread hit
        user, assistant(3, usage(0, 0, 0), model="<synthetic>"),              # no model call
        user, assistant(4, usage(20_500, 400)),                               # hit, not a reset after the synthetic
        user, assistant(5, usage(0, 21_000), model="model-b"),                # switch: written for model-b's cache
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    calls = st.load(path)
    assert [c["id"] for c in calls] == ["m0", "m2", "m4", "m5"]
    rows, _, _ = st.analyse(calls)
    assert [r["rewrite"] for r in rows] == [0, 0, 0, 0] and rows[3]["switch"] and rows[3]["switch_write"] == 20_900
    labels = cb.classify(cb.load(path), rows)
    assert labels[3][0] == "S"
    threads = split_threads.split(path)
    assert set(threads) == {"main", "agent-a1"} and not any(e.get("isSidechain") for e in threads["agent-a1"])


def test_miss_anatomy_uses_the_cached_part_and_finds_switches_back_to_a_live_model(tmp_path):
    import json
    from bench.optimizer_lab import miss_anatomy as ma

    def usage(read, written, fresh=2, out=50):
        return {"input_tokens": fresh, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out, "cache_creation": {"ephemeral_1h_input_tokens": written}}

    def assistant(i, seconds, u, model="model-a"):
        return {"type": "assistant", "timestamp": f"2026-01-01T00:{seconds // 60:02d}:{seconds % 60:02d}Z",
                "message": {"id": f"m{i}", "model": model, "usage": u, "content": [{"type": "text", "text": "ok"}]}}

    result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}
    events = [
        assistant(0, 0, usage(0, 20_000)),
        result, assistant(1, 10, usage(20_000, 3_000)),                # hit: reads 0 + 20,000 (cached part of m0)
        result, assistant(2, 20, usage(23_000, 3_000)),                # hit
        result, assistant(3, 30, usage(20_000, 9_000)),                # miss reading m0's cached part: 2 calls back
        result, assistant(4, 40, usage(0, 30_000), model="model-b"),   # switch to a new model
        result, assistant(5, 50, usage(0, 31_000)),                    # back to model-a, its entry 20 s old: read 0
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    s = ma.session(path)
    assert s["hits"] == 2 and s["hits_reading_exactly_previous_prompt"] == 2
    miss, first_switch, back = s["misses"]
    assert miss["calls_back"] == 2 and miss["cause"] == "mid_history_divergence"
    assert first_switch["switch"]["to_used_earlier"] is False
    assert back["switch"]["to_used_earlier"] and back["switch"]["alive_without_pings"] and back["cause"] == "model_switch_or_refusal_fallback"


def test_stack_credits_keepalive_tail_and_effort_without_double_counting(tmp_path):
    import json
    from bench.optimizer_lab import stack

    def usage(read, written, fresh=0, out=100):
        return {"input_tokens": fresh, "cache_creation_input_tokens": written, "cache_read_input_tokens": read,
                "output_tokens": out, "cache_creation": {"ephemeral_1h_input_tokens": written}}

    def assistant(i, seconds, u):
        stamp = f"2026-01-01T{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}Z"
        return {"type": "assistant", "timestamp": stamp, "message": {"id": f"m{i}", "model": "m", "usage": u,
                                                                    "content": [{"type": "text", "text": "ok"}]}}

    text = {"type": "user", "message": {"role": "user", "content": "go"}}
    effort = {"type": "attachment", "attachment": {"type": "ultra_effort_enter"}}
    events = [
        assistant(0, 0, usage(0, 50_000, fresh=5_000)),          # 5,000-token uncached tail
        text, assistant(1, 60, usage(50_000, 6_000)),             # hit on the cached part: tail of 5,000 re-paid
        text, assistant(2, 60 + 3 * 3600, usage(0, 57_000)),      # 3 h idle: miss of 56,100 (prev total 56,000 + ...)
        text, effort, assistant(3, 60 + 3 * 3600 + 30, usage(10_000, 48_000)),  # effort change: miss of 47,000
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    s = stack.session(path)["by_read"]["generic_0.1"]
    assert s["tail"] == 5_000 and s["keepalive_events"] == 1 and s["keepalive"] == 56_000
    assert s["effort_events"] == 1 and s["effort"] == 47_000


def test_thinking_drop_capped_rule_drops_only_when_misses_are_seen(tmp_path):
    import json
    from bench.optimizer_lab import thinking_drop as td

    def usage(read, written, out=500):
        return {"input_tokens": 0, "cache_creation_input_tokens": written, "cache_read_input_tokens": read, "output_tokens": out}

    def step(i, u):
        return {"type": "assistant", "message": {"id": f"m{i}", "model": "m", "usage": u, "content": [
            {"type": "thinking", "thinking": "t" * 4000}, {"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"c": "x"}}]}}

    result = lambda i: {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "ok"}]}}

    def write(name, miss_every):
        events, total = [], 10_000
        events.append(step(0, usage(0, total)))
        for i in range(1, 30):
            events.append(result(i - 1))
            if miss_every and i % miss_every == 0:
                events.append(step(i, usage(2_000, total - 2_000 + 1_100)))   # miss: everything after 2,000 rewritten
            else:
                events.append(step(i, usage(total, 1_100)))
            total += 1_100
        path = tmp_path / name
        path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
        return path

    quiet = td.session(write("quiet.jsonl", 0))
    noisy = td.session(write("noisy.jsonl", 3))
    assert quiet["miss_aware_capped"]["drops"] < quiet["always"]["drops"]
    assert quiet["miss_aware_capped"]["saved"] == 0 and quiet["always"]["saved"] == 0
    assert noisy["miss_aware_capped"]["drops"] > quiet["miss_aware_capped"]["drops"]
    assert noisy["miss_aware_capped"]["saved"] > noisy["miss_aware_capped"]["cost"]


def test_local_paired_render_drops_only_older_thinking_and_simulated_cache_reads_entries():
    from bench.optimizer_lab import local_paired as lp

    messages = [{"role": "user", "content": "fix it"},
                {"role": "assistant", "reasoning": "r1", "content": "<tool_call>{}</tool_call>"},
                {"role": "tool", "content": "one"},
                {"role": "assistant", "reasoning": "r2", "content": "<tool_call>{}</tool_call>"},
                {"role": "tool", "content": "two"}]
    carried, _ = lp.render(messages, drop_old_thinking=False)
    dropped, (start, end) = lp.render(messages, drop_old_thinking=True)
    assert "<think>\nr1\n</think>" in carried and "<think>\nr2\n</think>" in carried
    assert "r1" not in dropped and "<think>\nr2\n</think>" in dropped
    assert dropped[start:end].startswith("<|im_start|>assistant\n<think>\nr2") and dropped.endswith("<|im_start|>assistant\n")
    assert carried.count("<|im_start|>user") == 3          # task, then one user turn per tool-response group
    rows = lp.simulate([[1, 2, 3], [1, 2, 3, 4, 5], [1, 2, 9, 9]], [(None, None), (3, 4), (None, None)], [7, 7, 7], sys_len=2)
    assert [(r["read"], r["written"]) for r in rows] == [(0, 3), (3, 2), (2, 2)]


def test_tail_marker_moves_only_the_marker_to_the_last_block():
    from bench.optimizer_lab import tail_marker as tm

    body = {"system": [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": "go"},
                         {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {},
                                                            "cache_control": {"type": "ephemeral"}}]},
                         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok",
                                                       "cache_control": {"type": "ephemeral"}},
                                                      {"type": "text", "text": "<system-reminder>file changed</system-reminder>"}]}]}
    new, moved = tm.move_tail_marker(body)
    assert moved and "cache_control" not in new["messages"][-1]["content"][0]
    assert new["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert tm.strip_markers(new) == tm.strip_markers(body) and tm.count_markers(new) == tm.count_markers(body) == 3
    again, moved_again = tm.move_tail_marker(new)
    assert not moved_again and again is new


def test_gpu_paired_control_arm_shares_steps_one_and_two_and_forced_close_mirrors_the_cpu_sampler():
    import sys
    import types

    from bench.optimizer_lab import gpu_paired as gp
    from bench.optimizer_lab.local_paired import MAX_NEW, THINK_BUDGET

    assert gp.arm_seed("t", 0, 2, "C") == gp.arm_seed("t", 0, 2, "A") == gp.arm_seed("t", 0, 2, "B")
    assert gp.arm_seed("t", 0, 3, "C") != gp.arm_seed("t", 0, 3, "A") == gp.arm_seed("t", 0, 3, "B")

    seen = []

    class Out:
        def __init__(self, ids, reason):
            self.outputs = [types.SimpleNamespace(token_ids=ids, finish_reason=reason, stop_reason=None)]

    class LLM:
        def generate(self, prompts, params, use_tqdm=False):
            seen.append([(len(p["prompt_token_ids"]), sp.max_tokens) for p, sp in zip(prompts, params)])
            return [Out([5] * sp.max_tokens, "length") if p["prompt_token_ids"][0] == 1 else Out([5, 9], "stop")
                    for p, sp in zip(prompts, params)]

    fake = types.ModuleType("vllm")
    fake.SamplingParams = lambda **kw: types.SimpleNamespace(**kw)
    inputs = types.ModuleType("vllm.inputs")
    inputs.TokensPrompt = lambda prompt_token_ids: {"prompt_token_ids": prompt_token_ids}
    saved = {k: sys.modules.get(k) for k in ("vllm", "vllm.inputs")}
    sys.modules["vllm"], sys.modules["vllm.inputs"] = fake, inputs
    try:
        out = gp.sample_batch(LLM(), None, [([1, 2], 11), ([2, 2], 12)], stop_ids={9}, think_close=7, force_ids=[7, 8])
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    long, short = out
    assert short == ([5, 9], False)                                  # stopped early: no second phase
    assert long[1] is True and len(long[0]) == MAX_NEW               # budget hit inside thinking: forced close, capped
    assert long[0][THINK_BUDGET:THINK_BUDGET + 2] == [7, 8]
    assert seen[1] == [(2 + THINK_BUDGET + 2, MAX_NEW - THINK_BUDGET - 2)]


def test_paired_report_sign_test():
    from bench.optimizer_lab.local_paired_report import sign_test

    assert sign_test(0, 0) == 1.0 and sign_test(1, 1) == 0.75 and sign_test(5, 0) == 0.0312


def test_gpu_arms_stub_replaces_only_long_write_contents_and_budget_halves_for_effort_arm():
    import json

    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.local_paired import THINK_BUDGET

    long_write = json.dumps({"name": "write_file", "arguments": {"path": "solution.py", "content": "x = 1\n" * 40}})
    short_write = json.dumps({"name": "write_file", "arguments": {"path": "a.py", "content": "y = 2\n"}})
    run = '{"name": "run_tests", "arguments": {}}'
    content = f"fixing\n<tool_call>\n{long_write}\n</tool_call>\n<tool_call>\n{short_write}\n</tool_call>\n<tool_call>\n{run}\n</tool_call>"
    out = ga.stub_writes(content)
    assert "<40 lines written; read the file to see them>" in out and "x = 1" not in out
    assert short_write in out and run in out and out.startswith("fixing\n<tool_call>\n")
    assert ga.stub_writes("<tool_call>\nnot json\n</tool_call>") == "<tool_call>\nnot json\n</tool_call>"
    assert ga.arm_budget("E") == THINK_BUDGET // 2 and ga.arm_budget("S") == ga.arm_budget("A") == THINK_BUDGET
    messages = [{"role": "user", "content": "fix"}, {"role": "assistant", "reasoning": "r", "content": content},
                {"role": "tool", "content": "ok"}]
    text_s, _ = ga.render_arm(messages, "S")
    text_a, _ = ga.render_arm(messages, "A")
    assert "x = 1" in text_a and "x = 1" not in text_s and "<think>\nr\n</think>" in text_s
    edit = json.dumps({"name": "edit_file", "arguments": {"path": "solution.py", "old_string": "z", "new_string": "y = 2\n" * 30}})
    stubbed = json.loads(ga.stub_writes(f"<tool_call>\n{edit}\n</tool_call>").split("\n")[1])["arguments"]
    assert stubbed == {"path": "solution.py", "old_string": "z", "new_string": "<30 lines written; read the file to see them>"}
    text_bs, _ = ga.render_arm(messages + [{"role": "assistant", "reasoning": "q", "content": "done"}], "BS")
    assert "x = 1" not in text_bs and "<think>\nr\n</think>" not in text_bs and "<think>\nq\n</think>" in text_bs
    assert ga.arm_budget("BSER") == THINK_BUDGET // 2 and ga.ingest("y\n" * 3000, "SR") != "y\n" * 3000


def test_large_tools_cap_keeps_head_and_tail_at_line_boundaries_and_tools_behave(tmp_path):
    import json

    from bench.optimizer_lab import large_tools as lt

    text = "".join(f"line {k:03d} " + "x" * 40 + "\n" for k in range(200))
    capped = lt.cap_result(text)
    assert len(capped) < lt.CAP + 200 and capped.startswith("line 000") and capped.rstrip().endswith("x" * 40)
    assert "lines (" in capped and "omitted from this output" in capped and "line 100" not in capped
    assert lt.cap_result("short\n") == "short\n"
    (tmp_path / "solution.py").write_text("def f():\n    return 1\n\n\ndef g():\n    return 1\n")
    (tmp_path / "test_solution.py").write_text("def test_x():\n    assert True\n")
    counters = {"test_runs": 0, "last_test_passed": None}
    call = lambda name, **args: lt.run_tool(json.dumps({"name": name, "arguments": args}), tmp_path, None, counters)[1]
    assert call("read_file", path="solution.py", start_line=5, end_line=6) == "   5\tdef g():\n   6\t    return 1"
    assert call("search", pattern="def (f|g)") == "solution.py:1: def f():\nsolution.py:5: def g():"
    assert "occurs 2 times" in call("edit_file", path="solution.py", old_string="    return 1", new_string="    return 2")
    assert call("edit_file", path="solution.py", old_string="def g():\n    return 1", new_string="def g():\n    return 2") \
        == "Edited solution.py: replaced lines 5-6."
    assert "read-only" in call("edit_file", path="test_solution.py", old_string="True", new_string="False")
    assert "not valid JSON" in lt.run_tool("{oops", tmp_path, None, counters)[1]


def test_gpu_arms_dry_run_with_scripted_agent_caps_only_arm_r_and_both_arms_fix_the_large_task(tmp_path):
    import argparse
    import json
    import re
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    buggy = "    ordered = sorted(values)\n    return ordered[len(ordered) // 2]\n"
    fixed = ("    ordered = sorted(values)\n    mid = len(ordered) // 2\n    if len(ordered) % 2:\n        return ordered[mid]\n"
             "    return (ordered[mid - 1] + ordered[mid]) / 2\n")

    def policy(prompt, seed):
        last = prompt.rsplit("<tool_response>\n", 1)[-1].split("\n</tool_response>", 1)[0] if "<tool_response>" in prompt else ""
        call = lambda name, **args: "<think>\nok\n</think>\n\n<tool_call>\n" + json.dumps({"name": name, "arguments": args}) + "\n</tool_call>"
        if prompt.count("<|im_start|>assistant") == 1:
            return call("read_file", path="solution.py")
        if "omitted from this output" in last and "\tdef " in last:
            return call("search", pattern="def median")
        if last.startswith("solution.py:"):
            n = int(re.match(r"solution.py:(\d+):", last).group(1))
            return call("read_file", path="solution.py", start_line=n, end_line=n + 30)
        if "\tdef median" in last:
            return call("edit_file", path="solution.py", old_string=buggy, new_string=fixed)
        if " failed" not in last and " passed" in last:
            return "<think>\nok\n</think>\n\nFixed median."
        return call("run_tests")

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"), seeds=[0],
                              arms=["A", "C", "R"], only=["median_large"], work=tmp_path, toolset="large", null_from=2,
                              deadline_s=None, stop_hook=0, max_steps=None)
    ga.run(args)
    res = {arm: json.loads((tmp_path / f"median_large-s0-{arm}" / "result.json").read_text()) for arm in "ACR"}
    assert all(r["accepted"] for r in res.values()), {a: r["stop_reason"] for a, r in res.items()}
    assert res["A"]["capped_chars"] == 0 and res["R"]["capped_chars"] > 3000
    assert res["R"]["steps"] == res["A"]["steps"] + 2 and res["C"]["steps"] == res["A"]["steps"]
    assert res["R"]["retrieval_tokens"] < res["A"]["retrieval_tokens"]
    assert [c["tools"] for c in res["R"]["calls"]][:3] == [["read_file"], ["search"], ["read_file"]]


def test_gpu_arms_deadline_writes_unfinished_episodes_as_incomplete_and_the_report_leaves_them_out(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    fake_vllm.POLICY = lambda prompt, seed: '<think>\nok\n</think>\n\n<tool_call>\n{"name": "run_tests", "arguments": {}}\n</tool_call>'
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.local_paired_report import load

    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"), seeds=[0],
                              arms=["A", "R"], only=["gcd_large"], work=tmp_path, toolset="large", null_from=2, deadline_s=1e-9,
                              stop_hook=0, max_steps=None)
    ga.run(args)
    results = [json.loads(p.read_text()) for p in tmp_path.glob("*/result.json")]
    assert len(results) == 2 and all(r["incomplete"] and r["stop_reason"] == "deadline" for r in results)
    assert load(tmp_path) == {} and json.loads((tmp_path / "run_log.json").read_text())["incomplete"] == 2


def test_gpu_arms_stop_hook_tells_an_agent_that_stops_with_failing_tests_to_continue(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):
        call = lambda name, **args: "<think>\nok\n</think>\n\n<tool_call>\n" + json.dumps({"name": name, "arguments": args}) + "\n</tool_call>"
        if ga.STOP_HOOK_TEXT not in prompt:
            return "<think>\nok\n</think>\n\nDone."  # stops at once without fixing anything
        if "Edited solution.py" not in prompt:
            from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT
            body = Path("bench/optimizer_lab/fixtures/bugfix/gcd/solution.py").read_text().split("\n", 1)[1]
            return call("edit_file", path="solution.py", old_string=body, new_string=CORRECT["gcd"].split("\n", 1)[1])
        return "<think>\nok\n</think>\n\nFixed."

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"), seeds=[0],
                              arms=["A"], only=["gcd_large"], work=tmp_path, toolset="large", null_from=2, deadline_s=None,
                              stop_hook=2, max_steps=None)
    ga.run(args)
    r = json.loads((tmp_path / "gcd_large-s0-A" / "result.json").read_text())
    assert r["accepted"] and r["stop_hook_nudges"] == 1 and r["steps"] == 3 and r["stop_reason"] == "no_tool_call"
    args.stop_hook, args.work = 0, tmp_path / "off"
    ga.run(args)
    off = json.loads((tmp_path / "off" / "gcd_large-s0-A" / "result.json").read_text())
    assert not off["accepted"] and off["steps"] == 1 and off["stop_hook_nudges"] == 0


def test_gpu_arms_h_nudges_only_its_own_arm_and_restores_the_full_budget_and_p_changes_only_its_system_prompt(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    seen = []

    def policy(prompt, seed):
        seen.append(prompt)
        think = "<think>\n" + "x" * 600 + "\n</think>\n\n"  # longer than the T budget (256), shorter than the full one
        if ga.STOP_HOOK_TEXT not in prompt:
            return think + "Done."  # stops at once without fixing anything
        if "Edited solution.py" not in prompt:
            from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT
            body = Path("bench/optimizer_lab/fixtures/bugfix/gcd/solution.py").read_text().split("\n", 1)[1]
            call = {"name": "edit_file", "arguments": {"path": "solution.py", "old_string": body,
                                                         "new_string": CORRECT["gcd"].split("\n", 1)[1]}}
            return think + "<tool_call>\n" + json.dumps(call) + "\n</tool_call>"
        return think + "Fixed."

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"), seeds=[0],
                              arms=["A", "TH", "PT"], only=["gcd_large"], work=tmp_path, toolset="large", null_from=1,
                              deadline_s=None, stop_hook=0, max_steps=None)
    ga.run(args)
    r = {a: json.loads((tmp_path / f"gcd_large-s0-{a}" / "result.json").read_text()) for a in ("A", "TH", "PT")}
    assert not r["A"]["accepted"] and r["A"]["stop_hook_nudges"] == 0 and not r["A"]["escalated"]
    assert not r["PT"]["accepted"] and r["PT"]["stop_hook_nudges"] == 0
    th = r["TH"]
    assert th["accepted"] and th["stop_hook_nudges"] == 1 and th["escalated"]
    assert [c["forced_think_close"] for c in th["calls"]] == [True, False, False]  # budget 256, then 768 after the nudge
    assert [c["thinking_tokens"] for c in th["calls"]][1:] == [603, 603]  # not cut
    # only PT's requests carry the sentence: its first generation and the continuation after the forced close
    assert sum(ga.PROMPT_P in p for p in seen) == 2 and all(p.count(ga.PROMPT_P) <= 1 for p in seen)
    assert ga.arm_system("a\n\n# Tools\nb", "A") == "a\n\n# Tools\nb"
    assert ga.arm_system("a\n\n# Tools\nb", "PER") == "a " + ga.PROMPT_P + "\n\n# Tools\nb"


def test_gpu_arms_max_active_runs_episodes_in_order_and_gives_the_same_results(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):
        call = lambda name, **args: "<think>\nok\n</think>\n\n<tool_call>\n" + json.dumps({"name": name, "arguments": args}) + "\n</tool_call>"
        if "<tool_response>" not in prompt:
            return call("run_tests")
        return "<think>\nok\n</think>\n\nDone."

    fake_vllm.POLICY = policy
    out = {}
    for cap, kv in ((None, None), (2, None), (None, 4000)):  # 4000: room for about one episode at a time
        work = tmp_path / f"{cap}-{kv}"
        args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0, 1],
                                  arms=["A", "C"], only=["gcd", "prime"], work=work, toolset="large", null_from=1,
                                  deadline_s=None, stop_hook=0, max_steps=None, max_active=cap, max_model_len=20480, gpu_mem=0.9,
                                  kv_tokens=kv)
        ga.run(args)
        out[(cap, kv)] = {d.name: json.loads((d / "result.json").read_text()) for d in work.iterdir()
                          if (d / "result.json").exists()}
    assert all(len(v) == 8 for v in out.values())
    strip = lambda r: {k: v for k, v in r.items() if k != "seconds"}
    base = out[(None, None)]
    assert all(strip(base[k]) == strip(v[k]) for v in out.values() for k in base)
    summary = ga.summarize(tmp_path / "None-None")
    assert set(summary) == {"A", "C"} and summary["A"]["episodes"] == 4 and summary["C"]["pairs"] == 4


def test_goal_check_credits_only_mechanisms_whose_paired_rule_passed():
    from bench.optimizer_lab.goal_check import check

    def rep(arm, reg, imp, null_reg, extra=None):
        pair = lambda r, i: {"regressions": ["x"] * r, "improvements": ["y"] * i, "sign_test_p_harm": 0.5, "pairs": 120}
        out = {f"paired_{arm}_vs_A": pair(reg, imp), "paired_C_null_vs_A": pair(null_reg, null_reg),
               "A": {"thinking_tokens": 1000, "episodes": 10}, arm: {"thinking_tokens": 600, "episodes": 10}}
        return out | (extra or {})

    replay = {"sets": [{"set": "s", "thinking_share_p0": 0.4,
                        "components": {"byte_identical": 0.05, "thinking_drops": 0.1, "stubs_first_write": 0.1, "caps_first_write": 0.1}}]}
    arms = rep("S", 2, 2, 2) | {"paired_E_vs_A": {"regressions": [], "improvements": [], "sign_test_p_harm": 1.0},
                                 "E": {"thinking_tokens": 600, "episodes": 10}}
    drops = [rep("B", 9, 1, 2)]  # 9 regressions against the null's 2: more than C + 5, so harm
    cap = [rep("R", 1, 1, 1, {"R_saving_vs_A": {"cap_realisation_accepted_in_both": {"pct": 40.0}}})]
    out = check(replay, drops, arms, cap)
    credit = out["sets"][0]["credited"]
    assert credit["thinking_drops"] == 0 and credit["stubs_first_write"] == 0.1 and credit["caps_first_write"] == 0.04
    assert credit["thinking_cut"] == 0.16 and out["gates"]["R"]["weak"] and out["sets"][0]["total"] == 0.35


def test_gpu_arms_implement_task_with_whole_file_write_is_stubbed_only_in_arm_s(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT

    fixture = Path("bench/optimizer_lab/fixtures/implement")
    task = sorted(json.loads((fixture / "tasks.json").read_text()))[0]
    members = json.loads((fixture / "tasks.json").read_text())[task]["members"]
    # a compact whole-file answer (fake tokens are characters, so it must fit the per-step limit): reference bodies only
    text = 'VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}\nimport re\n\n\n'
    text += "\n\n".join(CORRECT[t] for t in members)

    def policy(prompt, seed):
        call = lambda name, **args: "<think>\nok\n</think>\n\n<tool_call>\n" + json.dumps({"name": name, "arguments": args}) + "\n</tool_call>"
        steps = prompt.count("<|im_start|>assistant") - 1
        return [call("write_file", path="solution.py", content=text), call("run_tests"), "<think>\nok\n</think>\n\nDone."][min(steps, 2)]

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=fixture, seeds=[0], arms=["A", "S"], only=[task], work=tmp_path,
                              toolset="large", null_from=2, deadline_s=None, stop_hook=2, max_steps=None)
    ga.run(args)
    res = {a: json.loads((tmp_path / f"{task}-s0-{a}" / "result.json").read_text()) for a in "AS"}
    assert res["A"]["accepted"] and res["S"]["accepted"] and res["A"]["steps"] == res["S"]["steps"] == 3
    assert res["S"]["u_p0"] < res["A"]["u_p0"] - len(text) // 2  # the long write is not re-sent in S


def test_stack_gate_needs_acceptance_saving_and_zero_regressions_in_every_family():
    from bench.optimizer_lab.stack_gate import family_gate

    def arm(acc, think=100):
        return {"acceptance": acc, "accepted": round(acc * 60), "episodes": 60, "u_p0_per_accepted": 1000,
                "thinking_tokens": think * 60, "stop_hook_nudges": 0, "capped_chars": 0}

    def rep(saving, regs, acc=1.0, a_acc=1.0):
        paired = lambda r: {"regressions": ["t-s0"] * r, "improvements": [], "sign_test_p_harm": 1.0}
        sav = lambda p: {"u_p0_per_accepted": {"pct": p, "interval_90": [p - 3, p + 3]},
                         "u_p0_accepted_in_both": {"pct": p, "interval_90": [p - 3, p + 3]}}
        return {"arms": ["A", "C", "X"], "A": arm(a_acc), "C": arm(1.0), "X": arm(acc, 60),
                "paired_C_null_vs_A": paired(1), "C_null_saving_vs_A": sav(0.5),
                "paired_X_vs_A": paired(regs), "X_saving_vs_A": sav(saving)}

    assert family_gate(rep(26.0, 0))["arms"]["X"]["meets_goal"]
    assert not family_gate(rep(24.9, 0))["arms"]["X"]["meets_goal"]
    assert not family_gate(rep(30.0, 1))["arms"]["X"]["meets_goal"]
    assert not family_gate(rep(30.0, 0, acc=0.88))["arms"]["X"]["meets_goal"]
    g = family_gate(rep(30.0, 0, a_acc=0.85))
    assert g["baseline_below_90"] and "meets_goal" not in g["arms"]["C"]


def test_gpu_arms_w_offers_replace_lines_and_applies_one_replys_edits_bottom_up(tmp_path):
    import argparse
    import json
    import re
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab import large_tools
    from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT

    tasks = Path("bench/optimizer_lab/fixtures/implement")
    task = "impl00_bsearch_factorial"
    members = json.loads((tasks / "tasks.json").read_text())[task]["members"]
    source = (tasks / task / "solution.py").read_text().splitlines()
    stubs = [n for n, line in enumerate(source, 1) if line.strip() == "raise NotImplementedError"]
    assert len(stubs) == 5
    seen = []

    def policy(prompt, seed):
        seen.append(prompt)
        call = lambda name, **a: "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        steps = prompt.count("<|im_start|>assistant")
        if "replace_lines" not in prompt.split("<|im_end|>", 1)[0]:
            return "<think>\nok\n</think>\n\nNo edit tool."
        if steps == 1:
            # top-down order on purpose: the harness must apply them bottom-up for the shared numbering to hold
            edits = [call("replace_lines", path="solution.py", start_line=n, end_line=n,
                          new_text=CORRECT[t].split("\n", 1)[1].rstrip("\n")) for n, t in zip(stubs, members)]
            return "<think>\nok\n</think>\n\n" + "\n".join(edits)
        if steps == 2:
            return "<think>\nok\n</think>\n\n" + call("run_tests")
        return "<think>\nok\n</think>\n\nDone."

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=tasks, seeds=[0], arms=["A", "W"], only=[task],
                              work=tmp_path, toolset="large", null_from=1, deadline_s=None, stop_hook=0, max_steps=None)
    ga.run(args)
    w = json.loads((tmp_path / f"{task}-s0-W" / "result.json").read_text())
    a = json.loads((tmp_path / f"{task}-s0-A" / "result.json").read_text())
    assert w["accepted"] and w["calls"][0]["tools"] == ["replace_lines"] * 5
    assert not a["accepted"] and a["steps"] == 1
    assert large_tools.SYSTEM_W in large_tools.system_text(edit_lines=True)
    assert "replace_lines" not in large_tools.system_text()
    msgs = json.loads((tmp_path / f"{task}-s0-W" / "messages.json").read_text())
    reported = [m["content"] for m in msgs if m["role"] == "tool"][:5]
    assert [int(re.search(r"lines (\d+)-", r).group(1)) for r in reported] == stubs  # results in call order


def test_gpu_arms_f_restores_the_budget_after_two_failed_test_runs_and_charges_a_messages_cache_break(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT
    from bench.optimizer_lab.local_paired import simulate

    body = Path("bench/optimizer_lab/fixtures/bugfix/gcd/solution.py").read_text().split("\n", 1)[1]
    fixed = CORRECT["gcd"].split("\n", 1)[1]

    def policy(prompt, seed):
        think = "<think>\n" + "x" * 600 + "\n</think>\n\n"  # cut by the T budget (256), not by the full one
        call = lambda name, **a: think + "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        runs, edited = prompt.count("test session starts"), "Edited solution.py" in prompt
        if edited and runs >= 3:  # the run after the fix passes
            return think + "Fixed."
        if runs >= 2 and not edited:  # the fix comes only after two failed runs
            return call("edit_file", path="solution.py", old_string=body, new_string=fixed)
        return call("run_tests")

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"),
                              seeds=[0], arms=["T", "TF"], only=["gcd_large"], work=tmp_path, toolset="large", null_from=1,
                              deadline_s=None, stop_hook=0, max_steps=None)
    ga.run(args)
    r = {a: json.loads((tmp_path / f"gcd_large-s0-{a}" / "result.json").read_text()) for a in ("T", "TF")}
    t, tf = r["T"], r["TF"]
    assert [c["tools"] for c in t["calls"][:2]] == [c["tools"] for c in tf["calls"][:2]] == [["run_tests"]] * 2
    assert not t["escalated"] and t["cache_breaks"] == [] and all(c["forced_think_close"] for c in t["calls"])
    assert tf["escalated"] and tf["failed_test_runs"] >= 2 and tf["cache_breaks"] == [2]
    assert tf["accepted"] and [c["forced_think_close"] for c in tf["calls"]] == [True, True, False, False, False]
    assert tf["cache"][2]["read"] < tf["cache"][1]["prompt"]  # the break: earlier messages are written again
    # simulate(): a break resets cached entries to the system prefix only
    rows = simulate([[1, 2, 3], [1, 2, 3, 4], [1, 2, 3, 4, 5]], [(None, None)] * 3, [1, 1, 1], 2, breaks={2})
    assert [x["read"] for x in rows] == [0, 3, 2] and rows[2]["written"] == 3


def test_gpu_arms_v_runs_the_tests_after_a_change_and_saves_the_separate_test_step(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT

    seen = []

    def policy(prompt, seed):
        seen.append(prompt)
        think = "<think>\nok\n</think>\n\n"
        call = lambda name, **a: think + "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        steps = prompt.count("<|im_start|>assistant")
        if steps == 1:
            return call("read_file", path="solution.py")
        if steps == 2:
            return call("write_file", path="solution.py", content=CORRECT["gcd"])
        if "0 failed" in prompt.rsplit("<|im_start|>assistant", 1)[0].rsplit("<|im_end|>", 2)[-2]:
            return think + "Fixed."  # the last tool result shows passing tests
        return call("run_tests")

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0],
                              arms=["A", "V"], only=["gcd"], work=tmp_path, toolset="small", null_from=3, deadline_s=None,
                              stop_hook=0, max_steps=None)
    ga.run(args)
    r = {a: json.loads((tmp_path / f"gcd-s0-{a}" / "result.json").read_text()) for a in ("A", "V")}
    assert r["A"]["accepted"] and r["V"]["accepted"]
    assert [c["tools"] for c in r["A"]["calls"]] == [["read_file"], ["write_file"], ["run_tests"], []]
    assert [c["tools"] for c in r["V"]["calls"]] == [["read_file"], ["write_file"], []]  # no separate test step
    assert r["V"]["auto_test_runs"] == 1 and r["V"]["test_runs"] == 0 and r["V"]["auto_test_tokens"] > 0
    assert r["A"]["auto_test_runs"] == 0 and r["A"]["test_runs"] == 1
    msgs = json.loads((tmp_path / "gcd-s0-V" / "messages.json").read_text())
    write_result = [m["content"] for m in msgs if m["role"] == "tool"][1]
    assert write_result.startswith("Wrote solution.py") and ga.AUTO_TEST_HEADER in write_result
    assert write_result.endswith(" passed, 0 failed")
    assert sum(ga.SYSTEM_V in p for p in seen) == 3 and r["V"]["u_p0"] < r["A"]["u_p0"]
    verbose = "== session ==\ncollected 3 items\n\nt.py::test_a PASSED   [ 33%]\nt.py::test_b FAILED   [ 66%]\n" \
              "t.py::test_c PASSED   [100%]\nE   AssertionError: b\n== 1 failed, 2 passed =="
    assert ga.compact_report(verbose) == ("== session ==\ncollected 3 items\n\nt.py::test_b FAILED   [ 66%]\n"
                                          "E   AssertionError: b\n== 1 failed, 2 passed ==")


def test_gpu_arms_k_attaches_the_named_files_so_the_first_step_can_write(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.fixtures.make_bugfix_large import CORRECT

    def policy(prompt, seed):
        think = "<think>\nok\n</think>\n\n"
        call = lambda name, **a: think + "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        steps = prompt.count("<|im_start|>assistant")
        seen_code = "Attached files:" in prompt or steps >= 2
        if not seen_code:
            return call("read_file", path="solution.py")
        if "Wrote solution.py" not in prompt:
            return call("write_file", path="solution.py", content=CORRECT["gcd"])
        if "run_tests" not in prompt.split("# Tools", 1)[1].split("<|im_start|>user", 1)[1]:
            return call("run_tests")
        return think + "Fixed."

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0],
                              arms=["A", "K"], only=["gcd"], work=tmp_path, toolset="small", null_from=3, deadline_s=None,
                              stop_hook=0, max_steps=None)
    ga.run(args)
    r = {a: json.loads((tmp_path / f"gcd-s0-{a}" / "result.json").read_text()) for a in ("A", "K")}
    assert r["A"]["accepted"] and r["K"]["accepted"]
    assert [c["tools"] for c in r["A"]["calls"]] == [["read_file"], ["write_file"], ["run_tests"], []]
    assert [c["tools"] for c in r["K"]["calls"]] == [["write_file"], ["run_tests"], []]
    first = json.loads((tmp_path / "gcd-s0-K" / "messages.json").read_text())[0]["content"]
    assert '<file path="solution.py">' in first and '<file path="test_solution.py">' in first
    a_first = json.loads((tmp_path / "gcd-s0-A" / "messages.json").read_text())[0]["content"]
    assert "Attached files" not in a_first
    big = ga.attach_named("Fix solution.py; see test_solution.py.", Path("bench/optimizer_lab/fixtures/bugfix_large/gcd_large"), True)
    assert big.count("<file path=") == 1 and "   1\t" in big  # the second file would pass ATTACH_CHARS


def test_step_transfer_counts_post_change_test_steps_and_reads_of_named_files(tmp_path):
    import json

    from bench.optimizer_lab import step_transfer

    def call(n, uses, out):
        return {"type": "assistant", "message": {"id": f"m{n}", "model": "m", "usage": {"input_tokens": 10,
                "cache_creation_input_tokens": 90, "output_tokens": out},
                "content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": inp} for name, inp in uses]}}

    def result(n):
        return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": "ok"}]}}

    events = [{"type": "user", "message": {"content": "please fix src/app.py"}},
              call(1, [("Read", {"file_path": "/x/src/app.py"})], 50), result(1),
              call(2, [("Edit", {"file_path": "/x/src/app.py", "old_string": "a", "new_string": "b"})], 30), result(2),
              call(3, [("Bash", {"command": "cd /x && python -m pytest -q"})], 20), result(3),
              call(4, [("Bash", {"command": "ls"})], 5)]
    path = tmp_path / "s.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    s = step_transfer.session(path)
    assert s["calls"] == 4 and s["uncached"] == 4 * 100 + 105
    assert s["n_k_named_reads"] == 1 and s["k_named_reads"] == 100
    assert s["n_v_test_cmd"] == 1 and s["v_test_cmd"] == 40 and s["n_v_upper"] == 1  # call 4 follows a Bash, not a change


def test_gpu_arms_budget_letters():
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab.local_paired import THINK_BUDGET

    assert [ga.arm_budget(a) for a in ("A", "E", "TRH", "QRHF")] == [THINK_BUDGET, THINK_BUDGET // 2, THINK_BUDGET // 3,
                                                                    THINK_BUDGET // 6]
    assert ga.arm_budget("QRHF", escalated=True) == THINK_BUDGET


def test_goal_check_credits_a_stack_arm_only_with_zero_regressions_everywhere_and_uses_the_smallest_cut():
    from bench.optimizer_lab import goal_check as gc

    def report(x_thinking, regressions):
        arm = lambda t, acc: {"thinking_tokens": t, "episodes": 10, "acceptance": acc}
        return {"A": arm(1000, 1.0), "TRHFV": arm(x_thinking, 1.0),
                "paired_TRHFV_vs_A": {"regressions": regressions, "improvements": [], "sign_test_p_harm": 1.0, "pairs": 10}}

    replay = {"sets": [{"set": "set1", "thinking_share_p0": 0.5,
                        "components": {"byte_identical": 0.03, "thinking_drops": 0.2, "stubs_first_write": 0.0,
                                       "caps_first_write": 0.0}}]}
    transfer = {"sets": [{"set": "set1", "v_upper_share_pct": 1.0, "k_named_reads_share_pct": 0.5}]}
    good = {"small": report(600, []), "implement": report(700, [])}
    r = gc.check(replay, [], None, [], stacks=good, stack_arm="TRHFV", transfer=transfer)
    assert r["gates"]["stack"]["pass"] and abs(r["gates"]["stack"]["thinking_cut"] - 0.3) < 1e-9
    row = r["sets"][0]["credited"]
    assert abs(row["thinking_cut"] - 0.15) < 1e-9 and abs(row["steps_v_k"] - 0.01) < 1e-9  # V only: K not in the arm
    assert row["thinking_drops"] == 0.0  # B's gate was not given here
    bad = {"small": report(600, []), "implement": report(700, ["x-s0"])}
    r = gc.check(replay, [], None, [], stacks=bad, stack_arm="TRHFV", transfer=transfer)
    assert not r["gates"]["stack"]["pass"] and r["sets"][0]["credited"]["thinking_cut"] == 0.0
    assert "steps_v_k" not in r["sets"][0]["credited"]


def test_goal_check_escalation_stack_credits_thinking_before_the_second_signal_with_step_and_break_penalties():
    from bench.optimizer_lab import goal_check as gc

    def report(arm, pre_thinking, pre_steps, steps, escalated, position):
        a = {"thinking_tokens": 1000, "steps": 100, "episodes": 10, "acceptance": 1.0}
        x = {"thinking_tokens": 500, "steps": steps, "episodes": 10, "acceptance": 1.0, "escalated": escalated,
             "thinking_before_escalation": pre_thinking, "steps_before_escalation": pre_steps,
             "escalation_position_median": position}
        return {"A": a, arm: x, f"paired_{arm}_vs_A": {"regressions": [], "improvements": [], "sign_test_p_harm": 1.0,
                                                       "pairs": 10}}

    replay = {"sets": [{"set": "set1", "thinking_share_p0": 0.5, "thinking_share_real": 0.4,
                        "components": {"byte_identical": 0.03, "thinking_drops": 0.2, "stubs_first_write": 0.0,
                                       "caps_first_write": 0.0}}]}
    phase = {"sets": [{"set": "set1", "before_2_share_of_thinking_real_pct": 70.0}]}
    cost = {"sets": [{"set": "set1", "share_if_all_pct_at_0.25": 40.0, "share_if_all_pct_at_0.5": 50.0,
                      "share_if_all_pct_at_0.75": 60.0}]}
    # NHY: no thinking before escalation (c = 1) in one family, 2 tokens per step in the other (c = 0.8); 10% more steps
    stacks = {"small": report("NHY", 0, 80, 110, 3, 0.6), "large": report("NHY", 160, 80, 105, 4, 0.7)}
    r = gc.check(replay, [], None, [], stacks=stacks, stack_arm="NHY", phase=phase, escalation_cost=cost)
    esc = r["gates"]["stack"]["escalation"]
    assert abs(esc["c"] - 0.8) < 1e-9 and abs(esc["steps_ratio"] - 1.1) < 1e-9 and abs(esc["escalation_rate"] - 0.4) < 1e-9
    row = r["sets"][0]["credited"]
    assert abs(row["thinking_cut"] - 0.4 * 0.7 * 0.8) < 1e-4 and abs(row["step_inflation"] + 0.6 * 0.1) < 1e-4
    assert "escalation_breaks" not in row  # Y escalates at a user turn: no break
    stacks = {"small": report("NHX", 0, 80, 110, 3, 0.6), "large": report("NHX", 160, 80, 105, 4, 0.7)}
    r = gc.check(replay, [], None, [], stacks=stacks, stack_arm="NHX", phase=phase, escalation_cost=cost)
    row = r["sets"][0]["credited"]  # median position 0.7 -> nearest measured 0.75: 0.4 x 60%
    assert abs(row["escalation_breaks"] + 0.4 * 0.6) < 1e-4 and r["sets"][0]["total"] < 0


def test_step_anatomy_splits_u_by_step_kind_and_adds_up():
    from bench.optimizer_lab import step_anatomy as sa

    def call(tools, auto=0):
        return {"tools": tools, "auto_test_tokens": auto}

    r = {"arm": "TRHFVK", "u_p0": 0, "test_runs": 1,
         "calls": [call(["read_file"]), call(["write_file"], auto=30), call(["run_tests"]), call([])],
         "cache": [{"written": 100, "out": 10}, {"written": 40, "out": 20}, {"written": 60, "out": 5}, {"written": 15, "out": 3}]}
    r["u_p0"] = sum(x["written"] + x["out"] for x in r["cache"])
    a = sa.anatomy([r])["TRHFVK"]
    assert a["check_sum_pct"] == 100.0
    assert a["share_pct"] == {"change": round(100 * 80 / 253, 1), "final": round(100 * 3 / 253, 1),
                              "opening": round(100 * 100 / 253, 1), "read": round(100 * 50 / 253, 1),
                              "test": round(100 * 20 / 253, 1)}
    assert a["auto_reports"] == 1 and a["test_after_auto_report"] == 1 and a["k_rereads"] == 1
    assert a["whole_file_write_share_pct"] == round(100 * 80 / 253, 1)


def test_large_tools_v2_repairs_unescaped_json_and_keeps_v1_strict():
    from bench.optimizer_lab import large_tools as lt

    raw = '{"name": "edit_file", "arguments": {"path": "solution.py", "old_string": "def f():\n    """Doc."""", "new_string": "x"}}'
    spec, repaired = lt.loads_call(raw)
    assert repaired and spec["arguments"]["old_string"] == 'def f():\n    """Doc."""'
    assert lt.loads_call('{"name": "run_tests", "arguments": {}}') == ({"name": "run_tests", "arguments": {}}, False)
    import pytest
    with pytest.raises(ValueError):
        lt.loads_call(raw, lenient=False)


def test_large_tools_v2_tolerant_edit_reindents_and_strips_copied_line_numbers(tmp_path):
    import json
    from bench.optimizer_lab import large_tools as lt

    text = "def dedupe(items):\n    return list(set(items))\n"
    out, line = lt.tolerant_replace(text, "def dedupe(items):\n        return list(set(items))",
                                    "def dedupe(items):\n        seen = []\n        for x in items:\n            seen.append(x)\n"
                                    "        return seen")
    assert line == 1 and out == "def dedupe(items):\n    seen = []\n    for x in items:\n        seen.append(x)\n    return seen\n"
    out, _ = lt.tolerant_replace(text, "   1\tdef dedupe(items):\n   2\t    return list(set(items))",
                                 "   1\tdef dedupe(items):\n   2\t    return sorted(set(items))")
    assert out == "def dedupe(items):\n    return sorted(set(items))\n"
    assert lt.tolerant_replace("a\n  x\nb\n  x\n", "x", "y") is None  # not unique: no tolerant match
    (tmp_path / "solution.py").write_text(text)
    counters = {"test_runs": 0}
    call = lambda old, new: '{"name": "edit_file", "arguments": ' + json.dumps({"path": "solution.py", "old_string": old,
                                                                                "new_string": new}) + "}"
    name, res = lt.run_tool(call("      return list(set(items))", "      return sorted(set(items))"), tmp_path, tmp_path, counters)
    assert res.startswith("Edited solution.py") and counters["tolerant_edits"] == 1
    assert (tmp_path / "solution.py").read_text() == "def dedupe(items):\n    return sorted(set(items))\n"
    name, res = lt.run_tool(call("return sorted(set(itemz))", "x"), tmp_path, tmp_path, counters)
    assert "closest line is line 2" in res
    (tmp_path / "solution.py").write_text("def a():\n    raise NotImplementedError\n\n\ndef b():\n    raise NotImplementedError\n")
    name, res = lt.run_tool(call("raise NotImplementedError", "return 1"), tmp_path, tmp_path, counters)
    assert "occurs 2 times" in res and "(lines 2, 6)" in res
    name, res = lt.run_tool(call("    raise NotImplementedError()", "return 1"), tmp_path, tmp_path, counters, lenient=False)
    assert res == "Error: old_string was not found in solution.py."


def test_gpu_arms_no_thinking_arm_escalates_after_two_failure_signals_and_charges_a_cache_break(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):
        no_think = prompt.endswith(ga.EMPTY_THINK)
        head = "" if no_think else "<think>\nhmm\n</think>\n\n"
        call = lambda name, **a: head + "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        steps = prompt.count("<|im_start|>assistant") - 1
        if no_think:  # without thinking this scripted agent makes two bad edits
            return call("edit_file", path="solution.py", old_string="no such text", new_string="x")
        if steps < 3:
            return call("read_file", path="solution.py")
        return head + "done"

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix_large"), seeds=[0],
                              arms=["A", "NX", "N"], only=["gcd_large"], work=tmp_path, toolset="large", null_from=2,
                              deadline_s=None, stop_hook=0, max_steps=6, harness="v2")
    ga.run(args)
    res = {arm: json.loads((tmp_path / f"gcd_large-s0-{arm}" / "result.json").read_text()) for arm in ("A", "NX", "N")}
    nx = res["NX"]
    assert [c["no_think"] for c in nx["calls"]][:3] == [True, True, False]
    assert nx["calls"][0]["thinking_tokens"] == 0 and nx["no_think_steps"] == 2 and nx["failure_signals"] >= 2
    assert nx["escalated"] and nx["cache_breaks"] == [2] and nx["escalated_at_step"] == 2 and nx["harness"] == "v2"
    assert res["N"]["no_think_steps"] == res["N"]["steps"] and not res["N"]["escalated"]
    # the empty thinking block stays in the history, so each request reads the previous prompt from the cache
    rows = res["N"]["cache"]
    assert all(rows[i]["read"] >= rows[i - 1]["prompt"] for i in range(1, len(rows)))
    assert res["NX"]["cache"][2]["read"] < res["NX"]["cache"][1]["prompt"]  # the break: only the system prefix is read


def test_gpu_arms_x_escalates_when_few_steps_remain_without_a_passing_test(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):  # reads forever: no failure signal, so only the step rule can escalate
        head = "" if prompt.endswith(ga.EMPTY_THINK) else "<think>\nhmm\n</think>\n\n"
        return head + '<tool_call>\n{"name": "read_file", "arguments": {"path": "solution.py"}}\n</tool_call>'

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0],
                              arms=["NX"], only=["median"], work=tmp_path, toolset="large", null_from=2,
                              deadline_s=None, stop_hook=0, max_steps=7, harness="v2")
    ga.run(args)  # small files: seven reads fit the character-level fake's context
    r = json.loads((tmp_path / "median-s0-NX" / "result.json").read_text())
    assert r["failure_signals"] == 0 and r["escalated_at_step"] == 3 and r["cache_breaks"] == [3]
    assert [c["no_think"] for c in r["calls"]] == [True, True, True, False, False, False, False]


def test_gpu_arms_y_escalates_at_a_new_user_turn_after_a_pause_without_a_cache_break(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):
        no_think = prompt.endswith(ga.EMPTY_THINK)
        head = "" if no_think else "<think>\nhmm\n</think>\n\n"
        last_user = prompt.rsplit("<|im_start|>user\n", 1)[-1]
        if last_user.startswith(ga.PAUSE_TEXT):
            return head + "I will read the function again."
        call = lambda name, **a: head + "<tool_call>\n" + json.dumps({"name": name, "arguments": a}) + "\n</tool_call>"
        if no_think:
            return call("edit_file", path="solution.py", old_string="no such text", new_string="x")
        return head + "done"

    fake_vllm.POLICY = policy
    args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0],
                              arms=["NY"], only=["median"], work=tmp_path, toolset="large", null_from=2,
                              deadline_s=None, stop_hook=0, max_steps=8, harness="v2")
    ga.run(args)
    r = json.loads((tmp_path / "median-s0-NY" / "result.json").read_text())
    assert r["cache_breaks"] == [] and r["escalated"] and r["pause_requests"] == 1
    assert [c["no_think"] for c in r["calls"]] == [True, True, True, False]  # two bad edits, the pause reply, then thinking
    assert r["calls"][1].get("pause_request") and r["calls"][2].get("pause_answered") and r["escalated_at_step"] == 3
    msgs = json.loads((tmp_path / "median-s0-NY" / "messages.json").read_text())
    assert [m["content"] for m in msgs if m["role"] == "user"][1:] == [ga.PAUSE_TEXT, ga.CONTINUE_TEXT]
    rows = r["cache"]  # no break: every request reads the previous prompt
    assert all(rows[i]["read"] >= rows[i - 1]["prompt"] for i in range(1, len(rows)))


def test_gpu_arms_y_on_the_small_toolset_and_late_steps_override(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga

    def policy(prompt, seed):
        no_think = prompt.endswith(ga.EMPTY_THINK)
        head = "" if no_think else "<think>\nhmm\n</think>\n\n"
        if prompt.rsplit("<|im_start|>user\n", 1)[-1].startswith(ga.PAUSE_TEXT):
            return head + "I will read the function again."
        if no_think:  # failing test runs: one failure signal each
            return head + '<tool_call>\n{"name": "run_tests", "arguments": {}}\n</tool_call>'
        return head + "done"

    fake_vllm.POLICY = policy
    base = dict(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0], only=["median"],
                toolset="small", null_from=2, deadline_s=None, stop_hook=0, max_steps=8, harness="v2")
    ga.run(argparse.Namespace(arms=["NY"], work=tmp_path / "a", **base))
    r = json.loads((tmp_path / "a" / "median-s0-NY" / "result.json").read_text())
    assert [c["no_think"] for c in r["calls"]] == [True, True, True, False] and r["cache_breaks"] == []
    assert r["calls"][1].get("pause_request") and r["escalated_at_step"] == 3
    # one failure signal, then the late rule: with --late-steps 6 a step at or past 2 without a passing run is late
    fake_vllm.POLICY = lambda prompt, seed: policy(prompt, seed) if prompt.count("<|im_start|>assistant") < 2 or \
        not prompt.endswith(ga.EMPTY_THINK) else '<tool_call>\n{"name": "read_file", "arguments": {"path": "solution.py"}}\n</tool_call>'
    ga.run(argparse.Namespace(arms=["NY"], work=tmp_path / "b", late_steps=6, **base))
    r = json.loads((tmp_path / "b" / "median-s0-NY" / "result.json").read_text())
    assert r["calls"][1].get("pause_request") and r["failure_signals"] == 1


def test_report_noise_floor_is_zero_when_a_and_c_never_fail_and_grows_with_flaky_tasks():
    from bench.optimizer_lab.local_paired_report import noise_floor

    assert noise_floor({"t1": {"A": 5, "C": 5}, "t2": {"A": 5, "C": 5}}, 5) == {"expected_neutral_regressions": 0.0,
                                                                                "p_zero_regressions": 1.0}
    f = noise_floor({"t1": {"A": 5, "C": 5}, "t2": {"A": 3, "C": 2}}, 5)  # p = 0.5 over 10 runs: q = 0.25 x 10/9
    assert abs(f["expected_neutral_regressions"] - round(5 * 0.25 * 10 / 9, 2)) < 1e-9
    assert abs(f["p_zero_regressions"] - round((1 - 0.25 * 10 / 9) ** 5, 4)) < 1e-9
    assert noise_floor({"t1": {"A": 5}}, 5) is None


def test_escalation_cost_tasks_split_at_typed_user_messages():
    from bench.optimizer_lab.escalation_cost import tasks

    calls = [{"after": [{"type": "tool_result"}]}, {"after": [{"type": "text", "text": "next task"}]},
             {"after": [{"type": "tool_result"}, {"type": "text", "text": "hook note"}]}, {"after": []}]
    assert tasks(calls) == [(0, 2), (2, 4)]


def test_gpu_arms_guarded_stub_is_refused_when_copied_into_a_write(tmp_path):
    import json
    from bench.optimizer_lab import gpu_arms as ga

    body = "def f(x):\n" + "    x = x + 1\n" * 20 + "    return x\n"
    content = '<tool_call>\n' + json.dumps({"name": "write_file", "arguments": {"path": "solution.py", "content": body}}) + '\n</tool_call>'
    stubbed = ga.stub_writes(content, guarded=True)
    note = json.loads(stubbed.split("<tool_call>\n", 1)[1].split("\n</tool_call>")[0])["arguments"]["content"]
    assert note.startswith(ga.GUARD_MARK) and "22 lines" in note
    assert ga.stub_writes(content) != stubbed and ga.stub_writes(content).count("lines written") == 1
    copied = '{"name": "write_file", "arguments": ' + json.dumps({"path": "solution.py", "content": note}) + "}"
    name, msg = ga.guard_refusal(copied)
    assert name == "write_file" and msg.startswith("Error: content contains the history note")
    assert ga.guard_refusal('{"name": "write_file", "arguments": {"path": "solution.py", "content": "x = 1"}}') is None
    msgs = [{"role": "user", "content": "task"}, {"role": "assistant", "reasoning": "", "content": content}]
    text_g, _ = ga.render_arm(msgs, "NG")
    assert ga.GUARD_MARK in text_g and body not in text_g


def test_harness_v3_shows_non_thinking_turns_without_the_empty_block_and_keeps_the_cache(tmp_path):
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import fake_vllm

    fake_vllm.install()
    from bench.optimizer_lab import gpu_arms as ga
    from bench.optimizer_lab import large_tools as lt
    from bench.optimizer_lab.local_paired import render

    seen = []

    def policy(prompt, seed):
        seen.append(prompt)
        no_think = prompt.endswith(ga.EMPTY_THINK)
        head = "" if no_think else "<think>\nhmm\n</think>\n\n"
        steps = prompt.count("<|im_start|>assistant") - 1
        if steps == 0:
            return head + '<tool_call>\n{"name": "read_file", "arguments": {"path": "solution.py"}}\n</tool_call>'
        return head + "done"  # stops while the tests fail: the stop hook restores the full budget

    fake_vllm.POLICY = policy
    try:
        args = argparse.Namespace(model="fake", tp=1, label="fake", tasks=Path("bench/optimizer_lab/fixtures/bugfix"), seeds=[0],
                                  arms=["NH"], only=["median"], work=tmp_path, toolset="small", null_from=2,
                                  deadline_s=None, stop_hook=0, max_steps=6, harness="v3")
        ga.run(args)
        r = json.loads((tmp_path / "median-s0-NH" / "result.json").read_text())
        assert r["harness"] == "v3" and r["stop_hook_nudges"] >= 1 and r["escalated"]
        # earlier non-thinking turns carry no empty block; only a non-thinking request's own ending has one
        for prompt in seen:
            body = prompt[:-len(ga.EMPTY_THINK)] if prompt.endswith(ga.EMPTY_THINK) else prompt
            assert "<think>\n\n</think>" not in body
        assert any(not p.endswith(ga.EMPTY_THINK) for p in seen)  # the escalated request thinks
        # each request reads everything up to the previous request's input turn from the cache
        rows = r["cache"]
        assert all(rows[i]["read"] >= rows[i - 1]["prompt"] - 8 for i in range(1, len(rows)))
        # a thinking arm renders the same under v2 and v3
        msgs = [{"role": "user", "content": "fix it"}, {"role": "assistant", "reasoning": "r", "content": "x"},
                {"role": "tool", "content": "ok"}, {"role": "assistant", "reasoning": "", "content": "y"}]
        lt.HARNESS = "v2"
        v2 = render(msgs, drop_old_thinking=False)
        lt.HARNESS = "v3"
        assert render(msgs, drop_old_thinking=False) == v2
    finally:
        lt.HARNESS = "v2"


def test_live_pilot_setup_check_and_usage(tmp_path):
    import json
    from bench.optimizer_lab import live_pilot as lp

    root = tmp_path / "ws"
    runs = lp.setup(root, ["default", "low"])
    assert len(runs) == 48 and runs["median-low"]["task"] == "median"
    low, default = runs["median-low"], runs["median-default"]
    assert low["dir"] in low["prompt"] and "low" not in low["prompt"] and "default" not in default["prompt"]
    assert low["prompt"] == default["prompt"].replace(default["dir"], low["dir"]) and low["dir"] != default["dir"]
    assert lp.check(root, "median", "low")[0] is False  # the fixture's bug is still there
    # a transcript: one call written as two lines (same id), one more call; sidechain events are counted
    def line(mid, out, think):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {"id": mid, "model": "m", "content": [],
                           "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 50,
                                     "output_tokens": out, "output_tokens_details": {"thinking_tokens": think}}}})
    t = tmp_path / "agent.jsonl"
    t.write_text("\n".join([line("a", 10, 5), line("a", 40, 30), line("b", 20, 0)]) + "\n")
    u = lp.usage(t)
    assert u["calls"] == 2 and u["output"] == 60 and u["thinking"] == 30 and u["cache_write"] == 200
    assert u["U"] == 6 + 200 + 60
    rep = lp.report([{"task": "median", "arm": "default", "transcript": t}, {"task": "median", "arm": "low", "transcript": t}], root)
    assert rep["low_vs_default"]["pairs"] == 1 and rep["per_arm"]["low"]["accepted"] == 0


def test_live_pilot_segments_split_one_subagent_by_task_prompt(tmp_path):
    import json
    from bench.optimizer_lab import live_pilot as lp

    def call(mid, write, out, think):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {"id": mid, "model": "m", "content": [],
                           "usage": {"input_tokens": 1, "cache_creation_input_tokens": write, "cache_read_input_tokens": 9,
                                     "output_tokens": out, "output_tokens_details": {"thinking_tokens": think}}}})

    def user(text):
        return json.dumps({"type": "user", "isSidechain": True, "message": {"role": "user", "content": text}})

    t = tmp_path / "agent.jsonl"
    t.write_text("\n".join([user("task one in /w/one-aaa"), call("a", 60000, 50, 20), call("b", 300, 40, 0),
                            user("task two in /w/two-bbb"), call("c", 500, 70, 30), call("c", 500, 90, 30)]) + "\n")
    seg = lp.segments(t, [("one", "/w/one-aaa"), ("two", "/w/two-bbb")])
    assert seg["first_call_cache_write"] == 60000
    one, two = seg["tasks"]["one"], seg["tasks"]["two"]
    assert one["calls"] == 2 and one["cache_write"] == 300 and one["output"] == 90 and one["thinking"] == 20
    assert two["calls"] == 1 and two["output"] == 90 and two["U"] == 1 + 500 + 90


def test_live_pilot_seq_report_pairs_arms_by_task_and_keeps_the_fixed_write_apart(tmp_path):
    import json
    from bench.optimizer_lab import live_pilot as lp

    root = tmp_path / "ws"
    lp.setup(root, ["default", "low"], only=["median", "gcd"])

    def call(mid, write, out, think):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {"id": mid, "model": "m", "content": [],
                           "usage": {"input_tokens": 0, "cache_creation_input_tokens": write, "cache_read_input_tokens": 9,
                                     "output_tokens": out, "output_tokens_details": {"thinking_tokens": think}}}})

    def user(text):
        return json.dumps({"type": "user", "isSidechain": True, "message": {"role": "user", "content": text}})

    runs = {}
    for arm, think in (("default", 100), ("low", 0)):
        t = tmp_path / f"{arm}.jsonl"
        t.write_text("\n".join([user(str(root / lp.folder("median", arm))), call(arm + "a", 60000, 200 + think, think),
                                user(str(root / lp.folder("gcd", arm))), call(arm + "b", 1000, 200 + think, think)]) + "\n")
        runs[arm] = {"transcript": str(t)}
    rep = lp.seq_report(runs, root, ["median", "gcd"])
    d, lo, cmp = rep["per_arm"]["default"], rep["per_arm"]["low"], rep["low_vs_default"]
    assert d["fixed_write"] == 60000 and d["U_per_task"] == (300 + 1300) / 2 and d["accepted"] == 0
    assert cmp["thinking_cut"] == 1.0 and cmp["pairs"] == 2 and cmp["regressions"] == []  # both fail: the bugs are still there
    assert cmp["task_U_saving"] == round(1 - lo["U_per_task"] / d["U_per_task"], 4) and cmp["tasks_with_lower_U"] == 2


def test_baseline_scope_verdict_counts_incomplete_episodes_both_ways(tmp_path):
    import json
    from bench.optimizer_lab import baseline_scope as bs

    def ep(name, accepted, incomplete=False):
        d = tmp_path / name
        d.mkdir()
        (d / "result.json").write_text(json.dumps({"task": name.split("-")[0], "seed": 0, "arm": "A", "accepted": accepted,
                                                   "incomplete": incomplete, "stop_reason": "deadline" if incomplete else "done",
                                                   "steps": 4, "u_p0": 100}))
    for k in range(9):
        ep(f"t{k}-s0-A", True)
    ep("t9-s0-A", False, incomplete=True)
    f = bs.family(tmp_path)
    assert f["acceptance_incomplete_left_out"] == 1.0 and f["acceptance_incomplete_as_failures"] == 0.9
    assert f["verdict"] == "reaches" and f["incomplete"] == 1
    ep("t10-s0-A", False, incomplete=True)
    assert bs.family(tmp_path)["verdict"] == "undecided"   # 9/11 strict, 9/9 left out
    ep("t11-s0-A", False)
    ep("t12-s0-A", False)
    assert bs.family(tmp_path)["verdict"] == "below"       # 9/11 left out


def test_live_pilot_implement_prompt_is_worded_as_a_task_and_carries_no_arm_name(tmp_path):
    from bench.optimizer_lab import live_pilot as lp

    fx = lp.FIXTURE.parent / "implement"
    runs = lp.setup(tmp_path, ["default", "repeat", "low"], fixture=fx, only=["impl00_bsearch_factorial"])
    texts = [r["prompt"] for r in runs.values()]
    assert len(texts) == 3 and all(t.startswith("Task: Implement the 5 functions") for t in texts)
    assert all("Complete solution.py so that the tests pass" in t for t in texts)
    import re
    assert not any(re.search(rf"\b{arm}\b", t) for t in texts for arm in ("default", "repeat", "low"))  # "Follow" is fine
    assert lp.check(tmp_path, "impl00_bsearch_factorial", "low", fx)[0] is False


def test_setup_write_finds_the_per_agent_record_and_estimates_the_cache_stable_write(tmp_path):
    import json

    from bench.optimizer_lab.setup_write import analyse, with_launch_write

    def transcript(name, prompt, read, write):
        rows = [{"type": "user", "message": {"content": prompt}},
                {"type": "attachment", "attachment": {"type": "skill_listing", "content": "x" * 900}},
                {"type": "user", "message": {"content": "same reminder"}},
                {"type": "assistant", "message": {"usage": {"cache_read_input_tokens": read, "cache_creation_input_tokens": write}}}]
        p = tmp_path / name
        p.write_text("\n".join(json.dumps(r) for r in rows))
        return p

    out = analyse([transcript("a", "task in folder a" * 5, 0, 5000), transcript("b", "task in folder bb" * 5, 400, 300)])
    assert out["per_agent_positions"] == [0] and out["invariant_records"] == 2
    assert out["cold_writes"] == [5000] and out["warm_launches"] == 1
    assert 0 < out["f_prime_mean"] < out["warm_write_mean"] and out["invariant_share_of_warm_write"] > 0.8
    assert with_launch_write(1000, 700, 6, 0) == 0.3 and with_launch_write(1000, 700, 6, 6000) == 0.15


def test_live_pilot_seq_report_counts_a_launch_turn_apart_from_the_first_task(tmp_path):
    import json
    from bench.optimizer_lab import live_pilot as lp

    root = tmp_path / "ws"
    lp.setup(root, ["default"], only=["median", "gcd"])

    def call(mid, write, out):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {"id": mid, "model": "m", "content": [],
                           "usage": {"input_tokens": 1, "cache_creation_input_tokens": write, "cache_read_input_tokens": 9,
                                     "output_tokens": out}}})

    def user(text):
        return json.dumps({"type": "user", "isSidechain": True, "message": {"role": "user", "content": text}})

    t = tmp_path / "d.jsonl"
    t.write_text("\n".join([user("Reply READY."), call("a", 300, 5), call("b", 20, 7),
                            user(str(root / lp.folder("median", "default"))), call("c", 1000, 200),
                            user(str(root / lp.folder("gcd", "default"))), call("d", 500, 100)]) + "\n")
    rep = lp.seq_report({"default": {"transcript": str(t)}}, root, ["median", "gcd"], launch=True)
    d = rep["per_arm"]["default"]
    assert d["fixed_write"] == 300 and d["launch_U"] == (1 + 5) + (1 + 20 + 7)
    assert d["U_per_task"] == ((1 + 1000 + 200) + (1 + 500 + 100)) / 2
    assert d["U_total"] == 300 + 34 + 1201 + 601
    old = lp.seq_report({"default": {"transcript": str(t)}}, root, ["median", "gcd"])["per_arm"]["default"]
    assert old["U_total"] == d["U_total"] and "launch_U" not in old   # without launch, the launch calls fall into task 1


def test_session_power_estimates_the_session_effect_and_separates_designs():
    from bench.optimizer_lab.session_power import estimate, one_task_design, simulate

    def result(shift, noise):   # two sessions on the same 6 tasks; session b costs exp(shift) more, with per-task noise
        rows = []
        for k in range(6):
            rows += [{"task": f"t{k}", "arm": "a", "U": 1000 * (k + 1)},
                     {"task": f"t{k}", "arm": "b", "U": 1000 * (k + 1) * 2.718281828 ** (shift + noise[k])}]
        return {"per_task": rows}

    sd_s, sd_t, _ = estimate([(result(0.3, [0.0] * 6), "a", "b"), (result(-0.3, [0.0] * 6), "a", "b")])
    assert abs(sd_s - 0.3 / 2 ** 0.5) < 1e-6 and sd_t < 1e-6           # pure session shifts, no task noise
    assert simulate(0.30, 3, 4, 0.0, 0.0, 0.3, draws=200)["pass_both"] == 1.0   # no noise: a 30% saving always passes
    d = one_task_design(6, 4, 0.12, 0.16, 0.37)
    assert 0.25 < d["threshold"] < 0.35 and d["power_0.35"] > d["power_0.30"]


def test_live_pilot_session_report_pools_one_task_sessions_and_bounds_the_saving(tmp_path):
    import json
    from bench.optimizer_lab import live_pilot as lp

    root = tmp_path / "ws"
    labels = ["d1", "d2", "l1", "l2"]
    lp.setup(root, labels, only=["median", "gcd"])

    def call(mid, write, out):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {"id": mid, "model": "m", "content": [],
                           "usage": {"input_tokens": 0, "cache_creation_input_tokens": write, "cache_read_input_tokens": 9,
                                     "output_tokens": out}}})

    def user(text):
        return json.dumps({"type": "user", "isSidechain": True, "message": {"role": "user", "content": text}})

    runs = []
    for task in ("median", "gcd"):
        for label, cost in (("d1", 1000), ("d2", 1200), ("l1", 600), ("l2", 700)):
            t = tmp_path / f"{task}-{label}.jsonl"
            t.write_text("\n".join([user("Reply READY."), call(task + label + "a", 0, 10),
                                    user(str(root / lp.folder(task, label))), call(task + label + "b", cost, 100)]) + "\n")
            # median: fix the bug in d1 and l1 only, so the arms accept the same number of runs on each task
            runs.append({"task": task, "arm": "default" if label[0] == "d" else "low", "session": label, "transcript": str(t)})
    rep = lp.session_report(runs, root, boot=500)
    d, lo, cmp = rep["per_arm"]["default"], rep["per_arm"]["low"], rep["low_vs_default"]
    assert d["runs"] == 4 and d["accepted"] == 0 and d["U_per_accepted"] is None   # nothing fixed: the bugs remain
    assert d["U_per_run"] == (10 + 1100 + 10 + 1300) / 2 and lo["launch_U_per_run"] == 10
    assert cmp["saving"] is None and cmp["regressions"] == [] and cmp["tasks_with_lower_mean_U"] == 2
    import sys
    sys.path.insert(0, str(lp.FIXTURE.parent))
    from make_bugfix_large import CORRECT
    for task in ("median", "gcd"):
        for label in labels:
            (root / lp.folder(task, label) / "solution.py").write_text(CORRECT[task])
    rep = lp.session_report(runs, root, boot=500)
    cmp = rep["low_vs_default"]
    assert rep["per_arm"]["low"]["accepted"] == 4 and cmp["regressions"] == []
    assert cmp["saving"] == round(1 - (4 * 10 + 2 * 700 + 2 * 800) / (4 * 10 + 2 * 1100 + 2 * 1300), 4)   # 4 launch turns per arm
    assert cmp["saving_lower_90"] <= cmp["saving"] and cmp["bootstrap_draws"] == 500


def test_session_clues_attributes_injected_attachments(tmp_path):
    import json
    import random
    from bench.optimizer_lab import live_pilot as lp
    from bench.optimizer_lab import session_clues as sc

    def call(ident, write, out, *blocks):
        return json.dumps({"type": "assistant", "message": {"id": ident, "model": "m", "content": list(blocks), "usage": {
            "input_tokens": 1, "cache_creation_input_tokens": write, "cache_read_input_tokens": 5, "output_tokens": out}}})

    def user(content):
        return json.dumps({"type": "user", "message": {"role": "user", "content": content}})

    def result(text):
        return user([{"type": "tool_result", "content": [{"type": "text", "text": text}]}])

    tool = lambda name: {"type": "tool_use", "name": name, "input": {}}
    marker = str(tmp_path / lp.folder("t", "d1"))
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join([
        user("Reply READY."), call("m1", 0, 10, tool("SubagentHandback")), result("ok"),
        user(f"Fix the bug in {marker}"), call("m2", 100, 20, tool("Grep")), result("x" * 300),
        json.dumps({"type": "attachment", "attachment": {"type": "mcp_instructions_delta"}, "rendered": [{"content": "y" * 1000}]}),
        json.dumps({"type": "attachment", "attachment": {"type": "prompt_snapshot"}}),   # not rendered, so not sent
        call("m3", 500, 5, {"type": "thinking", "thinking": ""}), call("m3", 500, 30, tool("Edit")), result("z" * 50),
        call("m4", 80, 15, tool("SubagentHandback"))]) + "\n")
    cs = sc.calls(path)
    assert len(cs) == 4 and cs[2]["tools"] == ["Edit"] and cs[2]["usage"]["output_tokens"] == 30
    assert cs[2]["before"]["result"] == 300 and dict(cs[2]["before"]["attach"]) == {"mcp_instructions_delta": 1000}
    rows = sc.task_calls(cs, marker)
    assert len(rows) == 3 and rows[0]["tools"] == ["Grep"] and rows[0]["prev_output"] == 10
    assert rows[1] == {"write": 501, "output": 30, "tools": ["Edit"], "prev_output": 20, "result": 300, "user": 0,
                       "attach": 1000, "attach_by_kind": {"mcp_instructions_delta": 1000}}
    assert sc.task_calls(cs, "no such folder") == []
    # the fit recovers known tokens per character
    rng = random.Random(0)
    synth = []
    for _ in range(40):
        r = {p: rng.randint(0, 3000) for p in sc.PARTS}
        r["write"] = 0.8 * r["prev_output"] + 0.5 * r["result"] + 0.4 * r["user"] + 0.3 * r["attach"] + 10
        synth.append(r)
    f = sc.fit(synth)
    assert abs(f["attach"] - 0.3) < 1e-6 and abs(f["prev_output"] - 0.8) < 1e-6 and abs(f["const"] - 10) < 0.1 and f["r2"] > 0.999
    clues = {"per_arm": {"default": {"injected_U_per_run": 2000}, "low": {"injected_U_per_run": 2000}}}
    report = {"per_arm": {"default": {"U_per_run": 7000}, "low": {"U_per_run": 4500}}}
    est = sc.combined(clues, report)
    assert est["saving_injection_only"] == round(2000 / 7000, 4) and est["saving_low_and_no_injection"] == round(1 - 2500 / 7000, 4)


def test_multi_session_report_counts_sessions_as_units(tmp_path):
    import json
    import sys
    from bench.optimizer_lab import live_pilot as lp

    root = tmp_path / "ws"
    lp.setup(root, ["s1", "s2", "s3", "s4"], only=["median", "gcd"])
    sys.path.insert(0, str(lp.FIXTURE.parent))
    from make_bugfix_large import CORRECT

    def call(ident, write, out):
        return json.dumps({"type": "assistant", "isSidechain": True, "message": {
            "id": ident, "model": "m", "content": [],
            "usage": {"input_tokens": 0, "cache_creation_input_tokens": write, "cache_read_input_tokens": 9, "output_tokens": out}}})

    def user(text):
        return json.dumps({"type": "user", "isSidechain": True, "message": {"role": "user", "content": text}})

    runs = []
    for label, arm, first, later in (("s1", "default", 1000, 500), ("s2", "default", 1200, 600),
                                     ("s3", "low", 600, 200), ("s4", "low", 700, 300)):
        order = ["median", "gcd"] if label in ("s1", "s3") else ["gcd", "median"]
        t = tmp_path / f"{label}.jsonl"
        lines = [user("Reply READY."), call(label + "a", 0, 10)]
        for k, task in enumerate(order):
            lines += [user(str(root / lp.folder(task, label))), call(f"{label}{k}", first if k == 0 else later, 100)]
        t.write_text("\n".join(lines) + "\n")
        for task in order:
            (root / lp.folder(task, label) / "solution.py").write_text(CORRECT[task])
        runs.append({"arm": arm, "session": label, "transcript": str(t), "tasks": order})
    baseline = {"per_run": [{"task": "median", "arm": "default", "U": 2000, "accepted": True},
                            {"task": "gcd", "arm": "default", "U": 2200, "accepted": True}]}
    rep = lp.multi_session_report(runs, root, baseline=baseline, boot=300)
    d, lo = rep["per_arm"]["default"], rep["per_arm"]["low"]
    assert d["sessions"] == 2 and d["task_runs"] == 4 and d["accepted"] == 4
    assert d["first_task_U"] == (1100 + 1300) / 2 and lo["later_task_U"] == (300 + 400) / 2
    assert d["U_per_accepted"] == (10 + 1100 + 600 + 10 + 1300 + 700) / 4
    cmp = rep["low_vs_default"]
    assert cmp["saving"] == round(1 - ((10 + 700 + 300 + 10 + 800 + 400) / 4) / d["U_per_accepted"], 4)
    assert cmp["regressions"] == [] and cmp["saving_lower_90"] <= cmp["saving"] + 1e-9
    one = rep["low_vs_one_task_default"]
    assert one["saving"] == round(1 - ((10 + 700 + 300 + 10 + 800 + 400) / 4) / 2100, 4)
    (root / lp.folder("gcd", "s4") / "solution.py").write_text("def gcd(a, b):\n    return 0\n")
    rep = lp.multi_session_report(runs, root, baseline=baseline, boot=300)
    assert rep["per_arm"]["low"]["accepted"] == 3 and rep["low_vs_default"]["regressions"] == ["gcd"]


def test_price_weighted_counts_cache_reads_and_can_reverse_a_U_saving():
    from bench.optimizer_lab import price_weighted as pw

    row = {"input": 10, "cache_write": 100, "cache_read": 1000, "output": 20, "U": 130}
    assert pw.cost(row) == 10 + 125 + 100 + 100
    # one-task rows keep no input/cache-write split: U minus output is priced as cache write
    assert pw.cost({"U": 120, "output": 20, "cache_read": 1000}) == 125 + 100 + 100

    def res(rows):
        return {"per_run": [{"task": t, "arm": a, "accepted": True, "U": u, "output": 0, "cache_read": r}
                            for t, a, u, r in rows]}
    # low has 40% less U but reads twice the cache: the U saving is positive, the weighted saving is negative
    r = res([("x", "default", 1000, 10000), ("y", "default", 1000, 10000),
             ("x", "low", 600, 20000), ("y", "low", 600, 20000)])
    rep = pw.report({"r": r})["one_task"]["r"]["base"]
    assert rep["saving"] == round(1 - (600 * 1.25 + 2000) / (1000 * 1.25 + 1000), 4) and rep["saving"] < 0
    # with cache reads priced at zero the same rows show U's saving
    zero = pw.report({"r": r}, weights={"z": pw.WEIGHTS | {"cache_read": 0.0}})["one_task"]["r"]["z"]
    assert zero["saving"] == 0.4


def test_batch_growth_recovers_a_planted_growing_bill_and_finds_none_when_flat():
    import math

    from bench.optimizer_lab import batch_growth as bg

    def sessions(F, r, b, n=3, k=6):
        # reads per call grow by 1000 per position; output is set so that the weighted bill is exactly the planted one
        out = []
        for s in range(n):
            rows = []
            for p in range(k):
                bill = r + b * p + (F if p == 0 else 0) + s  # s: small session effect
                reads = 3000 * (p + 1)
                rows.append({"position": p, "input": 0, "cache_write": 0, "cache_read": reads, "calls": 3,
                             "output": (bill - 0.1 * reads) / 5})
            out.append(rows)
        return out

    f = bg.fit(sessions(F=8000, r=30000, b=500))
    assert abs(f["b"] - 500) < 1e-6 and abs(f["F"] - 8000) < 1e-6 and abs(f["a"] - 250) < 1e-6
    assert abs(f["k_star"] - math.sqrt(8000 / 250)) < 1e-9 and abs(f["reads_per_call_slope"] - 1000) < 1e-9
    # control: a flat bill gives no growth term and no finite best batch size
    flat = bg.fit(sessions(F=8000, r=30000, b=0))
    assert abs(flat["a"]) < 1e-9 and flat["k_star"] is None
    # the averaged per-task cost has its minimum at k*
    c = [bg.per_task(8000, 30000, 250, k) for k in range(1, 20)]
    assert c.index(min(c)) + 1 == round(math.sqrt(8000 / 250))


def test_claude_code_scorecard_prices_cache_reads_and_reproduces_the_recorded_savings():
    import json
    from pathlib import Path

    from bench.optimizer_lab import claude_code_scorecard as cs

    def rows(arm, out, read):
        return [{"task": t, "arm": arm, "accepted": True, "input": 100, "cache_write": 0, "cache_read": read,
                 "output": out, "U": 100 + out} for t in ("x", "y")]
    res = {"per_arm": {"default": {"fixed_write": 400}, "low": {"fixed_write": 400}},
           "per_task": rows("default", 100, 1000) + rows("low", 50, 1000)}
    c = cs.single_session("t", res)["low_vs_default"]
    assert c["U_saving_per_task"] == 0.25                          # 150 against 200 per task
    assert c["U_saving_with_launch"] == round(1 - 350 / 400, 4)   # the 400-token launch write spread over 2 tasks
    assert c["bill_saving_per_task"] == round(1 - 400 / 650, 4)   # 100 + 5*50 + 0.05*1000 against 100 + 5*100 + 0.05*1000
    # failure control: more cache reads on the low arm leave the U saving alone and turn the bill saving negative
    res["per_task"] = rows("default", 100, 1000) + rows("low", 50, 8000)
    c = cs.single_session("t", res)["low_vs_default"]
    assert c["U_saving_per_task"] == 0.25 and c["bill_saving_per_task"] < 0

    card = {t["test"]: t for t in cs.scorecard()["tests"]}
    assert card["live-effort-seq"]["low_vs_default"]["U_saving_per_task"] == 0.4486
    assert card["live-effort-confirm-implement"]["low_vs_default"]["U_saving_with_launch"] == 0.3201
    assert card["live-effort-confirm-bugfix_large"]["low_vs_default"]["U_saving_with_launch"] == 0.1678
    assert card["seq-sessions-implement"]["low_vs_one_task_default"]["bill_saving"] == 0.357   # Opus 5.5: reads at 0.05x
    # failure control: pricing reads at the generic 0.1x gives the smaller figure reported before the correction
    from bench.optimizer_lab.price_weighted import WEIGHTS
    generic = {t["test"]: t for t in cs.scorecard(w=WEIGHTS, key="base")["tests"]}
    assert generic["seq-sessions-implement"]["low_vs_one_task_default"]["bill_saving"] == 0.2858
    # failure control: charging the default arm its cold launch write instead of the warm one inflates the saving
    raw = json.loads((cs.RESULTS / "live-effort-confirm-bugfix_large.json").read_text())
    assert cs.single_session("no-warm-swap", raw)["low_vs_default"]["U_saving_with_launch"] > 0.1678
    # the committed scorecard is what the code computes from the committed results (version pins aside)
    saved = json.loads(Path(cs.RESULTS / "claude-code-scorecard.json").read_text())
    for t in saved["tests"]:
        t.pop("claude_code_versions", None)
        t.pop("models", None)
    assert saved == json.loads(json.dumps(cs.scorecard()))


def test_swebench_select_takes_the_lowest_easy_ids_of_each_version_and_refuses_a_short_pool():
    import json

    import pytest

    from bench.optimizer_lab import swebench_select as ss

    def row(i, repo="r/x", version="1.0", difficulty=ss.EASY):
        return {"repo": repo, "version": version, "difficulty": difficulty, "instance_id": f"x-{i:03d}",
                "base_commit": "b", "environment_setup_commit": "e", "FAIL_TO_PASS": json.dumps([f"t{i}"]),
                "PASS_TO_PASS": "[]"}
    rows = [row(i) for i in (9, 3, 7, 1, 5)] + [row(0, difficulty="15 min - 1 hour"), row(2, version="2.0")]
    got = ss.select(rows, rule=[("r/x", "1.0")], size=3)["batches"][0]["tasks"]
    assert [t["instance_id"] for t in got] == ["x-001", "x-003", "x-005"] and got[0]["FAIL_TO_PASS"] == ["t1"]
    # failure control: a pool smaller than the batch is refused rather than padded from another version or difficulty
    with pytest.raises(ValueError):
        ss.select(rows, rule=[("r/x", "1.0")], size=6)
    # held-out batches: skip the first ones by ID, and replace an excluded one with the next
    later = ss.select(rows, rule=[("r/x", "1.0", 1)], size=3, exclude={"x-005"})
    assert [t["instance_id"] for t in later["batches"][0]["tasks"]] == ["x-003", "x-007", "x-009"]
    assert later["rule"]["excluded"] == ["x-005"]
    with pytest.raises(ValueError):
        ss.select(rows, rule=[("r/x", "1.0", 2)], size=3, exclude={"x-005"})
    assert ss.HELDOUT == [("django/django", "3.0", 6), ("django/django", "3.1", 0)]
