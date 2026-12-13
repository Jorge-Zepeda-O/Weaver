"""A5-8: stats over the plan, node counts by status, kind, dimension and group."""
import unittest
from pathlib import Path

from weaver import load_plan, parse_plan
from weaver.model import DIMENSIONS, KINDS, STATUSES, UNASSESSED, Node, Plan

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "weaver_plan.toml"


def _stats(plan: Plan):
    # Imported here, so a missing module fails each test on its own (red until wired).
    from weaver.stats import plan_stats
    return plan_stats(plan)


def _node(node_id: str, **fields) -> dict:
    return {"id": node_id, "title": node_id, **fields}


def _plan(*nodes: dict) -> Plan:
    return parse_plan({"plan": {"schema": 3, "title": "T"}, "node": list(nodes)})


def _empty() -> Plan:
    return Plan(title="T", nodes=())


class TestShape(unittest.TestCase):
    """Every vocabulary key is present, in vocabulary order, so two plans' stats line up."""

    def test_empty_plan_counts_nothing(self):
        stats = _stats(_empty())
        self.assertEqual(stats.total, 0)
        self.assertEqual(stats.group, {})

    def test_status_keys_are_the_vocabulary_in_order(self):
        self.assertEqual(list(_stats(_empty()).status), list(STATUSES))

    def test_kind_keys_are_the_vocabulary_in_order(self):
        self.assertEqual(list(_stats(_empty()).kind), list(KINDS))

    def test_dimension_keys_are_the_codes_in_order_then_unassessed(self):
        stats = _stats(_empty())
        self.assertEqual(list(stats.dimensions), list(DIMENSIONS))
        for name, codes in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(list(stats.dimensions[name]), [*codes, UNASSESSED])

    def test_empty_plan_has_every_key_at_zero(self):
        stats = _stats(_empty())
        for label, counts in [("status", stats.status), ("kind", stats.kind),
                              *((f"dimension {n}", c) for n, c in stats.dimensions.items())]:
            with self.subTest(table=label):
                self.assertEqual(set(counts.values()), {0})


class TestCounts(unittest.TestCase):
    def test_status(self):
        stats = _stats(_plan(_node("a", status="done"), _node("b", status="done"),
                             _node("c", status="blocked"), _node("d")))
        self.assertEqual(stats.status, {"todo": 1, "doing": 0, "done": 2, "blocked": 1})

    def test_kind(self):
        stats = _stats(_plan(_node("a"), _node("b"), _node("m", kind="merge", deps=["a", "b"]),
                             _node("v", kind="release", deps=["m"])))
        self.assertEqual(stats.kind, {"atom": 2, "merge": 1, "release": 1})

    def test_total_is_the_node_count(self):
        self.assertEqual(_stats(_plan(_node("a"), _node("b"), _node("c"))).total, 3)

    def test_dimensions_truth_table(self):
        plan = _plan(_node("a", scope="L", amount="F", complexity="E"),
                     _node("b", scope="L", amount="?", complexity="H"),
                     _node("c", scope="?"),
                     _node("d"))
        dims = _stats(plan).dimensions
        cases = [
            ("a code counts", "scope", "L", 2),
            ("an unused code is zero", "scope", "G", 0),
            ("'?' is its own bucket", "scope", "?", 1),
            ("'?' on another dimension", "amount", "?", 1),
            ("a missing value counts as unassessed", "scope", UNASSESSED, 1),
            ("unassessed per dimension", "amount", UNASSESSED, 2),
            ("unassessed per dimension", "complexity", UNASSESSED, 2),
            ("'?' is not unassessed", "complexity", "?", 0),
        ]
        for why, name, code, expected in cases:
            with self.subTest(why, dimension=name, code=code):
                self.assertEqual(dims[name][code], expected)

    def test_groups_in_order_of_first_appearance(self):
        stats = _stats(_plan(_node("a", group="page"), _node("b", group="check"),
                             _node("c", group="page"), _node("d", group="docs")))
        self.assertEqual(list(stats.group.items()), [("page", 2), ("check", 1), ("docs", 1)])

    def test_ungrouped_nodes_count_under_the_empty_group(self):
        stats = _stats(_plan(_node("a"), _node("b", group="g"), _node("c")))
        self.assertEqual(stats.group, {"": 2, "g": 1})


class TestNothingDropped(unittest.TestCase):
    def test_every_table_sums_to_the_total_on_the_example(self):
        stats = _stats(load_plan(EXAMPLE))
        self.assertGreater(stats.total, 0)
        tables = [("status", stats.status), ("kind", stats.kind), ("group", stats.group),
                  *((f"dimension {n}", c) for n, c in stats.dimensions.items())]
        for label, counts in tables:
            with self.subTest(table=label):
                self.assertEqual(sum(counts.values()), stats.total)

    def test_a_value_outside_the_vocabulary_is_counted_after_it_in_every_table(self):
        # The loader refuses such values; a Plan built in code is not validated.
        odd = Node(id="x", title="x", status="parked", kind="spike",  # type: ignore[arg-type]
                   scope="Z", amount="Y", complexity="X")
        stats = _stats(Plan(title="T", nodes=(Node(id="a", title="a"), odd)))
        tables = [("status", stats.status, STATUSES, "parked"),
                  ("kind", stats.kind, KINDS, "spike"),
                  *((f"dimension {name}", stats.dimensions[name], (*codes, UNASSESSED), value)
                    for (name, codes), value in zip(DIMENSIONS.items(), ("Z", "Y", "X")))]
        for label, counts, vocabulary, value in tables:
            with self.subTest(table=label):
                self.assertEqual(list(counts), [*vocabulary, value])
                self.assertEqual(counts[value], 1)
                self.assertEqual(sum(counts.values()), 2)

    def test_values_outside_the_vocabulary_keep_their_first_seen_order(self):
        nodes = tuple(Node(id=s, title=s, status=s) for s in ("zeta", "alpha", "zeta"))  # type: ignore[arg-type]
        stats = _stats(Plan(title="T", nodes=nodes))
        self.assertEqual(list(stats.status.items())[len(STATUSES):], [("zeta", 2), ("alpha", 1)])

    def test_group_names_are_counted_exactly_as_written(self):
        stats = _stats(_plan(_node("a", group="A"), _node("b", group="a"), _node("c", group="a ")))
        self.assertEqual(stats.group, {"A": 1, "a": 1, "a ": 1})


class TestPure(unittest.TestCase):
    def test_same_plan_same_stats(self):
        plan = load_plan(EXAMPLE)
        self.assertEqual(_stats(plan), _stats(plan))

    def test_node_order_changes_only_the_group_order(self):
        nodes = [_node("a", group="g", status="done", scope="L"), _node("b", group="h")]
        forward, backward = _stats(_plan(*nodes)), _stats(_plan(*reversed(nodes)))
        self.assertEqual(forward.status, backward.status)
        self.assertEqual(forward.dimensions, backward.dimensions)
        self.assertEqual(list(forward.group), ["g", "h"])
        self.assertEqual(list(backward.group), ["h", "g"])

    def test_the_result_cannot_be_rebound(self):
        stats = _stats(_empty())
        with self.assertRaises(AttributeError):
            stats.total = 1  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
