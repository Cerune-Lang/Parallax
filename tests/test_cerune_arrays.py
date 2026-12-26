import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cerune_arrays import ArrayCase, MatrixWrite, RecordRead, COUNT, decode, expand, image_groups, main
from differential import check_history, stop_span


def protocol(rows):
    return "\n".join(map(str, [1, COUNT, *(x for row in rows for x in row)])) + "\n"


def rows():
    indices = [1, 1, 1, -1, 3, -1, 3, 1]
    return [(i // 8 % 2, i % 8, 1, 2, 3, 44, indices[i % 8]) for i in range(COUNT)]


class ArrayTests(unittest.TestCase):
    def test_copy_is_independent(self):
        case = ArrayCase(0, 0, (4, 8, 12), 99, 1)
        self.assertEqual(case.oracle()["stdout"], "begin\n[4, 99, 12]\n[4, 8, 12]\nend\n")
        self.assertIn("mut saved: [i64; 3] = original;", case.source())

    def test_dynamic_copy_is_independent(self):
        case = ArrayCase(1, 1, (4, 8, 12), 99, 1)
        self.assertEqual(case.oracle()["stdout"], "begin\n[4, 8, 12]\n[4, 99, 12]\nend\n")
        self.assertIn("array_copy(", case.source())

    def test_element_output_preserves_each_copy_and_first_failure(self):
        full = list(expand(decode(protocol(rows()))))
        whole, replays, nested = image_groups(full)
        self.assertEqual(len(nested), 20)
        self.assertEqual(len(whole), 40)
        self.assertCountEqual(full, whole + nested)
        for original, scalar in zip(whole, replays, strict=True):
            self.assertIn("print(saved);", original.source())
            self.assertEqual(original.source().split("print(original);")[0],
                             scalar.source().split("print(original[0]);")[0])
        self.assertEqual(len(replays), 40)
        for kind in (0, 1):
            selected = [case for case in replays if case.kind == kind]
            self.assertEqual(len(selected), 20)
            self.assertEqual({case.mode for case in selected}, set(range(8)))
            self.assertEqual(selected[0].oracle(), replays[0].oracle())
            self.assertEqual(selected[1].oracle(), replays[1].oracle())
        self.assertEqual(replays[0].oracle()["stdout"], "begin\n1\n44\n3\n1\n2\n3\nend\n")
        self.assertEqual(replays[1].oracle()["stdout"], "begin\n1\n2\n3\n1\n44\n3\nend\n")
        self.assertEqual(replays[2].oracle()["stdout"], "begin\n2\n1\n2\n3\n1\n2\n3\nend\n")
        for case in replays:
            self.assertEqual("array_copy(" in case.source(), case.kind == 1)
            self.assertIn("print(saved[2]);", case.source())
            self.assertNotIn("print(saved);", case.source())
            if case.mode >= 3:
                original = ArrayCase(case.kind, case.mode, case.values, case.replacement, case.index)
                self.assertEqual(case.oracle(), original.oracle())
        self.assertIn("print(saved);", full[0].source())

    def test_appending_a_record_extends_only_the_original(self):
        for index, value in enumerate((8, -3, 20)):
            case = RecordRead((8, -3, 20), 7, index)
            self.assertEqual(case.oracle(), {
                "kind": "success", "stdout": "true\n" + f"{{seq: {index}, value: {value}}}\n" * 2,
            })
        for index, stdout, expression in [
            (-1, "true\n", "samples[-1]"),
            (3, "true\n{seq: 3, value: 7}\n", "snapshot[3]"),
        ]:
            case = RecordRead((8, -3, 20), 7, index)
            self.assertEqual(case.oracle(), {
                "kind": "failure", "stdout": stdout,
                "code": "array-index-out-of-bounds", "expression": expression,
            })
            source = case.source().encode()
            start, end = stop_span(source, case.oracle())
            self.assertEqual(source[start:end].decode(), expression)

    def test_image_flag_covers_all_groups_even_after_a_discrepancy(self):
        output = subprocess.CompletedProcess([], 0, protocol(rows()).encode(), b"")
        with patch.object(sys, "argv", ["cerune_arrays", "--binary", sys.executable,
                                        "--verify-images", "--with-ssa"]), \
             patch("cerune_arrays.execute", return_value=output) as run, \
             patch("cerune_arrays.check_generated", side_effect=[1, 0, 0, 0]) as check:
            self.assertEqual(main(), 1)
        run.assert_called_once_with(
            [str(Path(sys.executable).resolve()), "run", str(Path("cerune/generate_arrays.ceru").resolve())], 15)
        self.assertEqual([(c.args[2], len(c.args[1])) for c in check.call_args_list],
                         [("array", 40), ("array-elements", 40), ("array-nested", 20),
                          ("array-records", 6)])
        records = check.call_args_list[-1].args[1]
        self.assertCountEqual([r.index for r in records], [1, -1, 3] * 2)
        self.assertTrue(all(r.values == (1, 2, 3) and r.appended == 44 for r in records))
        for invocation in check.call_args_list:
            self.assertTrue(invocation.args[3])
            self.assertTrue(invocation.kwargs["verify_images"])

    def test_read_and_bounds(self):
        self.assertEqual(ArrayCase(0, 2, (4, 8, 12), 99, 2).oracle()["stdout"],
                         "begin\n12\n[4, 8, 12]\n[4, 8, 12]\nend\n")
        for kind in (0, 1):
            for mode, index in [(3, -1), (4, 3), (5, -1), (6, 3)]:
                case = ArrayCase(kind, mode, (4, 8, 12), 99, index)
                expr = f"original[{index}]" if mode in (3, 4) else f"[{index}]"
                self.assertEqual(case.oracle(), {
                    "kind": "failure", "code": "array-index-out-of-bounds",
                    "stdout": "begin\n", "expression": expr,
                })

    def test_bad_index_stops_before_trapping_rhs(self):
        for kind in (0, 1):
            for index in (-1, 3, 0, 2):
                case = ArrayCase(kind, 7, (4, 8, 12), 99, index)
                self.assertIn(f"original[{index}] = 1 / 0;", case.source())
                result = case.oracle()
                self.assertEqual(result["stdout"], "begin\n")
                if index in (-1, 3):
                    self.assertEqual(result["code"], "array-index-out-of-bounds")
                    self.assertEqual(result["expression"], f"[{index}]")
                else:
                    self.assertEqual(result["code"], "division-by-zero")
                    self.assertEqual(result["expression"], "1 / 0")

    def test_matrix_checks_before_the_next_call(self):
        for kind in (0, 1):
            for row, col, text, expression in [
                (-1, 3, "row\n", "[row()]"),
                (3, -1, "row\n", "[row()]"),
                (0, 3, "row\ncolumn\n", "[column()]"),
                (0, -1, "row\ncolumn\n", "[column()]"),
                (0, 2, "row\ncolumn\nrhs\n", "1 / 0"),
            ]:
                case = MatrixWrite(kind, (1, 2, 3), row, col)
                result = case.oracle()
                self.assertEqual((result["stdout"], result["expression"]), (text, expression))
                source = case.source().replace("\n", "\r\n").encode()
                start, end = stop_span(source, result)
                self.assertEqual(source[start:end], expression.encode())

    def test_same_reason_and_output_at_wrong_index_is_a_failure(self):
        case = MatrixWrite(1, (1, 2, 3), -1, 3)
        spec = case.oracle()
        data = case.source().encode()
        start = data.index(b"[column()]")
        end = start + len(b"[column()]")
        records = [
            {"schema": "trace-v1", "seq": 1, "event": "stop", "file": 0, "node": 5,
             "code": spec["code"], "start": start, "end": end},
            {"schema": "trace-v1", "event": "end", "status": "complete"},
        ]
        message = f"cerune: runtime-v1 code={spec['code']} node=5 bytes={start}..{end}\n"
        output = subprocess.CompletedProcess([], 1, b"row\n", message.encode())
        with self.assertRaisesRegex(ValueError, "stop differs"):
            check_history(output, records, spec, stop_span(data, spec))

    def test_protocol_and_coverage(self):
        original = decode(protocol(rows()))
        expanded = list(expand(original))
        self.assertEqual(expanded[:COUNT], original)
        self.assertEqual(len(expanded), 60)
        for kind in (0, 1):
            examples = [c for c in expanded if isinstance(c, MatrixWrite) and c.kind == kind]
            self.assertEqual({c.oracle()["expression"] for c in examples},
                             {"[row()]", "[column()]", "1 / 0"})
        good = protocol(rows())
        for bad in ("", good + "0\n", good.replace("1\n32\n", "2\n32\n", 1)):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_reject_mislabeled_or_missing_inputs(self):
        malformed = rows()
        malformed[7] = (*malformed[7][:-1], 3)
        with self.assertRaisesRegex(ValueError, "index"):
            decode(protocol(malformed))
        incomplete = rows()
        incomplete[8] = incomplete[24] = incomplete[0]
        with self.assertRaisesRegex(ValueError, "coverage"):
            decode(protocol(incomplete))


if __name__ == "__main__":
    unittest.main()
