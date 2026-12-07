import tempfile
import unittest
from pathlib import Path

from weaver import Dep, PlanError, load_plan, parse_plan

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "weaver_plan.toml"


def _plan(*nodes: dict, **header: str) -> dict:
    return {"plan": {"schema": 1, "title": "T", **header}, "node": list(nodes)}


def _errors(data: dict) -> list[str]:
    try:
        parse_plan(data)
    except PlanError as exc:
        return exc.errors
    raise AssertionError("expected PlanError, the plan was accepted")


class TestValidPlans(unittest.TestCase):
    def test_example_plan_loads(self):
        plan = load_plan(EXAMPLE)
        self.assertEqual([n.id for n in plan.nodes], ["A0", "A1", "A2", "A3", "A4", "A5", "M1", "V1", "A6"])

    def test_defaults_apply(self):
        node = parse_plan(_plan({"id": "a", "title": "x"})).node("a")
        self.assertEqual(
            (node.kind, node.status, node.group, node.notes, node.deps, node.scope, node.amount,
             node.complexity, node.verify, node.decisions),
            ("atom", "todo", "", "", (), "", "", "", "", ()))

    def test_seam_type_follows_the_key(self):
        plan = parse_plan(_plan({"id": "a", "title": "x"}, {"id": "b", "title": "y"},
                                {"id": "c", "title": "z", "deps": ["a"], "runtime_deps": ["b"]}))
        self.assertEqual(plan.node("c").deps, (Dep("a", "build"), Dep("b", "runtime")))

    def test_edges_point_from_dependency_to_dependent(self):
        plan = parse_plan(_plan({"id": "a", "title": "x"}, {"id": "b", "title": "y", "deps": ["a"]}))
        (edge,) = plan.edges()
        self.assertEqual((edge.source, edge.target, edge.seam), ("a", "b", "build"))


class TestInvalidPlans(unittest.TestCase):
    def test_each_defect_is_named(self):
        ok = {"id": "a", "title": "x"}
        cases = [
            ("missing [plan]", {"node": [ok]}, "missing [plan] table"),
            ("missing title", {"plan": {"schema": 1}, "node": [ok]}, "[plan]: missing 'title'"),
            ("blank title", _plan(ok, title=" "), "'title' must be a non-empty string"),
            ("no nodes", {"plan": {"schema": 1, "title": "T"}}, "no [[node]] entries"),
            ("unknown top key", {**_plan(ok), "nodes": []}, "unknown top-level key 'nodes'"),
            ("unknown node key", _plan({**ok, "dep": ["b"]}), "unknown key 'dep'"),
            ("bad id", _plan({"id": "a b", "title": "x"}), "'id' must match"),
            ("bad kind", _plan({**ok, "kind": "merger"}), "'kind' must be one of atom, merge"),
            ("bad status", _plan({**ok, "status": "wip"}), "'status' must be one of"),
            ("deps not a list", _plan({**ok, "deps": "b"}), "'deps' must be a list"),
            ("duplicate id", _plan(ok, dict(ok)), "duplicate node id 'a'"),
            ("unknown dep", _plan({**ok, "deps": ["zz"]}), "unknown dependency 'zz'"),
            ("self dep", _plan({**ok, "deps": ["a"]}), "depends on itself"),
            ("both seam types", _plan({"id": "b", "title": "y"},
                                      {**ok, "deps": ["b"], "runtime_deps": ["b"]}),
             "'b' listed more than once"),
        ]
        for name, data, expected in cases:
            with self.subTest(name):
                self.assertTrue(any(expected in e for e in _errors(data)), _errors(data))

    def test_cycle_is_reported_with_its_path(self):
        data = _plan({"id": "a", "title": "x", "deps": ["c"]},
                     {"id": "b", "title": "y", "deps": ["a"]},
                     {"id": "c", "title": "z", "deps": ["b"]})
        (error,) = _errors(data)
        prefix = "dependency cycle: "
        self.assertTrue(error.startswith(prefix), error)
        path = error.removeprefix(prefix).split(" -> ")
        edges = {("c", "a"), ("a", "b"), ("b", "c")}  # dependency -> dependent
        self.assertEqual(path[0], path[-1], "the reported path must close")
        self.assertEqual(set(path), {"a", "b", "c"})
        for step in zip(path, path[1:]):
            self.assertIn(step, edges, f"{step} is not an edge of the plan")

    def test_all_errors_are_reported_at_once(self):
        data = _plan({"id": "a", "title": "x", "kind": "nope"}, {"id": "b", "title": "y", "status": "nope"})
        self.assertEqual(len(_errors(data)), 2)

    def test_invalid_toml_is_a_plan_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.toml"
            path.write_text("[plan\n", encoding="utf-8")
            with self.assertRaises(PlanError) as ctx:
                load_plan(path)
            self.assertIn("not valid TOML", ctx.exception.errors[0])


class TestSchemaV1(unittest.TestCase):
    ok = {"id": "a", "title": "x"}

    def test_schema_version_is_required_and_must_be_known(self):
        cases = [
            ("missing", {"plan": {"title": "T"}, "node": [self.ok]},
             "[plan]: missing 'schema' (this version of weaver reads schema = 1, 2 or 3)"),
            ("unknown version", _plan(self.ok, schema=4),
             "[plan]: unsupported schema 4 (this version of weaver reads schema = 1, 2 or 3)"),
            ("zero", _plan(self.ok, schema=0), "[plan]: unsupported schema 0"),
            ("string", _plan(self.ok, schema="1"), "[plan]: 'schema' must be an integer"),
            ("bool", _plan(self.ok, schema=True), "[plan]: 'schema' must be an integer"),
        ]
        for name, data, expected in cases:
            with self.subTest(name):
                errors = _errors(data)
                self.assertTrue(any(expected in e for e in errors), errors)

    def test_plan_header_fields(self):
        plan = parse_plan(_plan(self.ok, goal="Ship it.", caption="c"))
        self.assertEqual((plan.schema, plan.goal, plan.caption), (1, "Ship it.", "c"))
        self.assertTrue(any("'goal' must be a string" in e for e in _errors(_plan(self.ok, goal=3))))

    def test_owner_points_to_its_replacement(self):
        errors = _errors(_plan({**self.ok, "owner": "main"}))
        self.assertIn("node 'a': unknown key 'owner' (renamed to 'group' in schema 1)", errors)

    def test_node_fields(self):
        node = parse_plan(_plan({**self.ok, "group": "sub-1", "verify": "tests/test_a.py",
                                 "decisions": ["D-3", "other:D-22"]})).node("a")
        self.assertEqual((node.group, node.verify, node.decisions),
                         ("sub-1", "tests/test_a.py", ("D-3", "other:D-22")))

    def test_every_dimension_code_is_accepted(self):
        cases = [("scope", "ILPUG?"), ("amount", "1FNBS?"), ("complexity", "TEMHN?")]
        for field, codes in cases:
            for code in codes:
                with self.subTest(field=field, code=code):
                    node = parse_plan(_plan({**self.ok, field: code})).node("a")
                    self.assertEqual(getattr(node, field), code)

    def test_bad_values_are_named(self):
        cases = [
            ("scope code", {"scope": "X"}, "'scope' must be one of I, L, P, U, G, ?"),
            ("amount code", {"amount": 1}, "'amount' must be one of 1, F, N, B, S, ?"),
            ("complexity code", {"complexity": "m"}, "'complexity' must be one of T, E, M, H, N, ?"),
            ("group", {"group": 1}, "'group' must be a string"),
            ("verify", {"verify": ["x"]}, "'verify' must be a string"),
            ("decisions not a list", {"decisions": "D-3"}, "'decisions' must be a list"),
            ("decision handle", {"decisions": ["D3"]}, "'D3' is not a decision handle"),
            ("other handle kind", {"decisions": ["proj:T-1"]}, "'proj:T-1' is not a decision handle"),
        ]
        for name, extra, expected in cases:
            with self.subTest(name):
                errors = _errors(_plan({**self.ok, **extra}))
                self.assertTrue(any(expected in e for e in errors), errors)

    def test_a_merge_or_release_without_verify_is_unguarded(self):
        cases = [("merge", "", True), ("merge", "tests/test_m.py", False), ("atom", "", False),
                 ("release", "", True), ("release", "tests/test_r.py", False)]
        for kind, verify, unguarded in cases:
            with self.subTest(kind=kind, verify=verify):
                node = parse_plan(_plan({**self.ok, "kind": kind, "verify": verify},
                                        schema=2)).node("a")
                self.assertIs(node.unguarded, unguarded)

    def test_groups_in_order_of_first_appearance(self):
        plan = parse_plan(_plan({"id": "a", "title": "x", "group": "two"},
                                {"id": "b", "title": "y"},
                                {"id": "c", "title": "z", "group": "one"},
                                {"id": "d", "title": "w", "group": "two"}))
        self.assertEqual(plan.groups(), ("two", "one"))

    def test_status_label_is_symbol_and_word(self):
        for status, expected in [("todo", "○ todo"), ("doing", "◐ doing"), ("done", "✓ done"),
                                 ("blocked", "✕ blocked")]:
            with self.subTest(status):
                node = parse_plan(_plan({**self.ok, "status": status})).node("a")
                self.assertEqual(node.status_label(), expected)

    def test_dimension_label(self):
        cases = [({}, ""), ({"scope": "L"}, "↕L ↔- ⤓-"),
                 ({"scope": "?", "amount": "F", "complexity": "N"}, "↕? ↔F ⤓N")]
        for extra, expected in cases:
            with self.subTest(extra):
                node = parse_plan(_plan({**self.ok, **extra})).node("a")
                self.assertEqual(node.dimension_label(), expected)

    def test_example_plan_uses_schema_v3(self):
        """R2: the example shows the release kind (schema 2); A3-10: files and an
        acknowledged overlap (schema 3), so it declares schema 3."""
        plan = load_plan(EXAMPLE)
        self.assertEqual(plan.schema, 3)
        self.assertEqual([(a.file, a.nodes) for a in plan.acknowledgements],
                         [("weaver/markdown.py", ("A4", "A6"))])
        self.assertEqual([n.id for n in plan.nodes if n.kind == "release"], ["V1"])
        self.assertTrue(plan.goal)
        for node in plan.nodes:
            with self.subTest(node.id):
                self.assertTrue(node.group and node.verify and node.dimension_label(), node)


class TestSchemaV2(unittest.TestCase):
    """D-15: kind = "release" is new in schema 2; schema 1 plans keep working."""
    release = {"id": "r", "title": "v1", "kind": "release", "verify": "tag pushed"}

    def test_both_known_versions_load(self):
        for version in (1, 2):
            with self.subTest(schema=version):
                plan = parse_plan(_plan({"id": "a", "title": "x"}, schema=version))
                self.assertEqual(plan.schema, version)

    def test_release_loads_in_schema_2(self):
        self.assertEqual(parse_plan(_plan(self.release, schema=2)).node("r").kind, "release")

    def test_release_in_schema_1_names_the_version_it_needs(self):
        errors = _errors(_plan(self.release, schema=1))
        self.assertIn("node 'r': kind 'release' needs schema = 2", errors)

    def test_unknown_kind_lists_all_three(self):
        errors = _errors(_plan({"id": "a", "title": "x", "kind": "merger"}, schema=2))
        self.assertTrue(any("'kind' must be one of atom, merge, release" in e for e in errors), errors)


class TestFiles(unittest.TestCase):
    """A3-1: `files` per node is new in schema 3."""
    base = {"id": "a", "title": "x"}

    def _files(self, files, schema=3):
        return parse_plan(_plan({**self.base, "files": files}, schema=schema)).node("a").files

    def test_parses(self):
        self.assertEqual(self._files(["weaver/html.py", "tests/test_html.py"]),
                         ("weaver/html.py", "tests/test_html.py"))

    def test_defaults_to_empty(self):
        for schema in (1, 2, 3):
            with self.subTest(schema=schema):
                self.assertEqual(parse_plan(_plan(self.base, schema=schema)).node("a").files, ())

    def test_schema_gate(self):
        for schema in (1, 2):
            with self.subTest(schema=schema):
                errors = _errors(_plan({**self.base, "files": ["a.py"]}, schema=schema))
                self.assertIn("node 'a': field 'files' needs schema = 3", errors)
        self.assertEqual(self._files(["a.py"], schema=3), ("a.py",))

    def test_bad_types_rejected(self):
        for name, value in [("string", "a.py"), ("number", 3), ("list of numbers", [1]),
                            ("empty string", [""]), ("blank string", ["  "]),
                            ("mixed", ["a.py", 2]), ("empty after normalising", ["./"]),
                            ("root only", ["/"])]:
            with self.subTest(name):
                errors = _errors(_plan({**self.base, "files": value}, schema=3))
                self.assertIn("node 'a': 'files' must be a list of non-empty strings", errors)

    def test_paths_are_normalised(self):
        self.assertEqual(self._files(["./a/b.py", "a/", "./c/"]), ("a/b.py", "a", "c"))

    def test_duplicates_in_one_node_count_once(self):
        self.assertEqual(self._files(["a.py", "./a.py", "b.py", "a.py"]), ("a.py", "b.py"))



class TestAcknowledgements(unittest.TestCase):
    """A3-3: a plan-level [[overlap]] acknowledges an overlap; it names the file and the
    nodes, and must say why (the only source: no node-level field)."""
    NODES = [{"id": "a", "title": "a", "group": "g", "files": ["f.py"]},
             {"id": "b", "title": "b", "group": "h", "files": ["f.py", "x.py"]},
             {"id": "c", "title": "c", "files": ["x.py"]}]

    def _data(self, *acks, schema=3) -> dict:
        return {**_plan(*self.NODES, schema=schema), "overlap": list(acks)}

    def test_entry_loads_with_a_normalised_file(self):
        plan = parse_plan(self._data({"file": "./f.py", "nodes": ["a", "b"], "reason": "r"}))
        (ack,) = plan.acknowledgements
        self.assertEqual((ack.file, ack.nodes, ack.reason), ("f.py", ("a", "b"), "r"))

    def test_no_entries_means_none(self):
        self.assertEqual(parse_plan(_plan(*self.NODES, schema=3)).acknowledgements, ())

    def test_entry_needs_schema_3(self):
        for schema in (1, 2):
            with self.subTest(schema=schema):
                errors = _errors(self._data({"file": "f.py", "nodes": ["a", "b"], "reason": "r"},
                                            schema=schema))
                self.assertIn("[[overlap]] needs schema = 3", errors)

    def test_reason_is_required(self):
        """Silencing costs a sentence."""
        for reason in (None, "", "   ", 3):
            with self.subTest(reason=reason):
                ack = {"file": "f.py", "nodes": ["a", "b"]}
                if reason is not None:
                    ack["reason"] = reason
                self.assertIn("overlap #1: 'reason' is required: say why the overlap is safe",
                              _errors(self._data(ack)))

    def test_nodes_name_at_least_two_different_nodes(self):
        for nodes in (None, [], ["a"], ["a", "a"], "a,b", ["a", 1]):
            with self.subTest(nodes=nodes):
                ack = {"file": "f.py", "reason": "r"}
                if nodes is not None:
                    ack["nodes"] = nodes
                self.assertIn("overlap #1: 'nodes' must list at least two different node ids",
                              _errors(self._data(ack)))

    def test_file_is_a_non_empty_path(self):
        for file in (None, "", "./", 7):
            with self.subTest(file=file):
                ack = {"nodes": ["a", "b"], "reason": "r"}
                if file is not None:
                    ack["file"] = file
                self.assertIn("overlap #1: 'file' must be a non-empty string", _errors(self._data(ack)))

    def test_unknown_node_is_an_error(self):
        errors = _errors(self._data({"file": "f.py", "nodes": ["a", "zz"], "reason": "r"}))
        self.assertIn("overlap #1: unknown node 'zz'", errors)

    def test_every_named_node_must_list_the_file(self):
        """A typo in the file cannot acknowledge nothing in silence."""
        errors = _errors(self._data({"file": "f.py", "nodes": ["a", "c"], "reason": "r"},
                                    {"file": "F.py", "nodes": ["a", "b"], "reason": "r"}))
        self.assertIn("overlap #1: node 'c' does not list 'f.py' in its files", errors)
        self.assertIn("overlap #2: node 'a' does not list 'F.py' in its files", errors)

    def test_unknown_key_is_an_error(self):
        errors = _errors(self._data({"file": "f.py", "nodes": ["a", "b"], "reason": "r", "why": "x"}))
        self.assertIn("overlap #1: unknown key 'why'", errors)

    def test_overlap_must_be_tables(self):
        data = {**_plan(*self.NODES, schema=3), "overlap": "f.py"}
        self.assertIn("'overlap' must be a list of [[overlap]] tables", _errors(data))


if __name__ == "__main__":
    unittest.main()


class TestReworks(unittest.TestCase):
    """A3-11: a later node names the done nodes it fixes. Nodes are only ever added, so a
    fix is a new node with `reworks`, never an edit to the old one. New in schema 3."""
    old = {"id": "old", "title": "x", "status": "done"}

    def _reworks(self, reworks, schema=3):
        node = {"id": "fix", "title": "y", "reworks": reworks}
        return parse_plan(_plan(self.old, {"id": "o2", "title": "z"}, node, schema=schema)).node("fix").reworks

    def test_parses_as_an_array(self):
        self.assertEqual(self._reworks(["old", "o2"]), ("old", "o2"))

    def test_absent_means_none(self):
        self.assertEqual(parse_plan(_plan(self.old, schema=3)).node("old").reworks, ())

    def test_any_status_may_be_reworked(self):
        for status in ("todo", "doing", "done", "blocked"):
            with self.subTest(status):
                plan = _plan({**self.old, "status": status}, {"id": "fix", "title": "y", "reworks": ["old"]},
                             schema=3)
                self.assertEqual(parse_plan(plan).node("fix").reworks, ("old",))

    def test_schema_3_only(self):
        for schema in (1, 2):
            with self.subTest(schema):
                errors = _errors(_plan(self.old, {"id": "fix", "title": "y", "reworks": ["old"]}, schema=schema))
                self.assertIn("node 'fix': field 'reworks' needs schema = 3", errors)

    def test_invalid_references(self):
        cases = [
            (["nope"], "node 'fix': reworks unknown node 'nope'"),
            (["fix"], "node 'fix': reworks itself"),
            (["old", "old"], "node 'fix': reworks 'old' more than once"),
            ("old", "node 'fix': 'reworks' must be a list of node ids"),
            ([3], "node 'fix': 'reworks' must be a list of node ids"),
        ]
        for reworks, message in cases:
            with self.subTest(reworks):
                errors = _errors(_plan(self.old, {"id": "fix", "title": "y", "reworks": reworks}, schema=3))
                self.assertIn(message, errors)

    def test_a_rework_cannot_come_before_what_it_fixes(self):
        """`old` depends (through `mid`) on `fix`, so `fix` would fix something not yet built."""
        plan = _plan({"id": "fix", "title": "y", "reworks": ["old"]},
                     {"id": "mid", "title": "m", "deps": ["fix"]},
                     {**self.old, "deps": ["mid"]}, schema=3)
        self.assertIn("node 'fix': reworks 'old', which depends on it (a rework comes after "
                      "what it fixes)", _errors(plan))


class TestARefusedNodeKeepsItsId(unittest.TestCase):
    """A node refused for one of its own fields still exists: whoever refers to it must not
    be told it is unknown, or one fault reads as two."""

    bad = {"id": "bad", "title": "x", "status": "wip", "files": ["f"]}
    its_own_error = "node 'bad': 'status' must be one of"

    def _only_its_own_error(self, *others: dict, **top: list) -> None:
        errors = _errors({**_plan(self.bad, *others, schema=3), **top})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(self.its_own_error, errors[0])

    def test_whoever_refers_to_it_reports_nothing(self):
        cases = [
            ("build seam", {"deps": ["bad"]}),
            ("runtime seam", {"runtime_deps": ["bad"]}),
            ("rework", {"reworks": ["bad"]}),
        ]
        for name, reference in cases:
            with self.subTest(name):
                self._only_its_own_error({"id": "other", "title": "y", **reference})

    def test_an_acknowledgement_naming_it_reports_nothing(self):
        other = {"id": "other", "title": "y", "files": ["f"]}
        self._only_its_own_error(
            other, overlap=[{"file": "f", "nodes": ["bad", "other"], "reason": "r"}])

    def test_a_truly_unknown_id_is_still_reported(self):
        other = {"id": "other", "title": "y", "files": ["f"],
                 "deps": ["bad", "zz"], "reworks": ["yy"]}
        errors = _errors({**_plan(self.bad, other, schema=3),
                          "overlap": [{"file": "f", "nodes": ["other", "xx"], "reason": "r"}]})
        self.assertIn("node 'other': unknown dependency 'zz'", errors)
        self.assertIn("node 'other': reworks unknown node 'yy'", errors)
        self.assertIn("overlap #1: unknown node 'xx'", errors)
        self.assertEqual([e for e in errors if "'bad'" in e and "unknown" in e], [])

    def test_a_node_without_a_usable_id_is_still_unknown(self):
        """Refused because its id is malformed: there is no id to keep."""
        errors = _errors(_plan({"id": "a b", "title": "x"},
                               {"id": "other", "title": "y", "deps": ["a b"]}))
        self.assertIn("node 'other': unknown dependency 'a b'", errors)
