import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from control_flow import (BoolLiteral, Comparison, Logical, Negation, FlowCase,
                          eval_bool, generate, minimize, make_bad_predicate)
from expressions import Binary, Leaf

class FlowTests(unittest.TestCase):
    def test_short_circuit(self):
        bad = make_bad_predicate()
        self.assertEqual(FlowCase(Logical("&&", BoolLiteral(False), bad)).oracle(), {"kind":"success","stdout":"entered\nelse\nend\n"})
        self.assertEqual(FlowCase(Logical("||", BoolLiteral(True), bad)).oracle(), {"kind":"success","stdout":"entered\nthen\nend\n"})
        self.assertEqual(FlowCase(Logical("&&", BoolLiteral(True), bad)).oracle()["code"], "division-by-zero")
        self.assertEqual(FlowCase(Logical("||", BoolLiteral(False), bad)).oracle()["code"], "division-by-zero")

    def test_skipped_copy_occupies_names_but_cannot_report_a_stop(self):
        bad = make_bad_predicate()
        for skipped, outer in [(Logical("&&", BoolLiteral(False), bad), "||"),
                               (Logical("||", BoolLiteral(True), bad), "&&")]:
            case = FlowCase(Logical(outer, skipped, bad))
            self.assertEqual(case.oracle(), {
                "kind": "failure", "stdout": "entered\n", "code": "division-by-zero",
                "expression": "(v3 / v4)"
            })
            self.assertIn("(v0 / v1)", case.source())
            self.assertIn("(v3 / v4)", case.source())

    def test_negation_and_right_comparison_keep_declaration_indices(self):
        left = Comparison("<", Leaf(0), Leaf(1))
        right = Comparison(">", Binary("+", Leaf(4), Leaf(2)), Binary("/", Leaf(3), Leaf(0)))
        case = FlowCase(Logical("&&", left, Negation(right)))
        self.assertEqual(case.oracle()["expression"], "(v4 / v5)")

    def test_nested_boolean_and_branch_output(self):
        tree = Logical("&&", Negation(BoolLiteral(False)), Comparison("<", Leaf(1), Leaf(2)))
        case = FlowCase(tree)
        self.assertEqual(case.oracle()["stdout"], "entered\nthen\nend\n")
        self.assertIn("if ", case.source())

    def test_deterministic_generation(self):
        self.assertEqual(list(generate(1337, 24, 3)), list(generate(1337, 24, 3)))
        self.assertNotEqual(list(generate(1337, 24, 3)), list(generate(1234, 24, 3)))

    def test_minimize(self):
        case = FlowCase(Logical("&&", BoolLiteral(True), Comparison("==", Leaf(3), Leaf(3))))
        signature = (("run-vm", "oracle-mismatch"),)
        def probe(candidate):
            return signature if candidate.oracle()["kind"] == "success" else ()
        small, attempts = minimize(case, signature, probe, budget=32)
        self.assertLess(len(small.source()), len(case.source()))
        self.assertEqual(probe(small), signature)
        self.assertLessEqual(attempts, 32)

if __name__ == "__main__": unittest.main()
