import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from control_flow import BoolLiteral, FlowCase, Logical, make_bad_predicate
import control_flow
import expressions
from expressions import Binary, ExpressionCase, Leaf
from seeded import Case, assess, main, minimize, MIN_I32


class ArithmeticLocations(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / 'case.ceru'
        self.case = Case(12345, '/', 0)

    def check(self, case, *, node=5, start_delta=0, end_delta=0,
              reason='division-by-zero', extra=b'', output=b''):
        def reply(args, timeout):
            program = Path(args[2]).read_bytes()
            start = program.index(b'left / right')
            end = program.index(b');', start)
            if 'ssa-sccp-v1' in args:
                message = f'code={reason} node={node} bytes={start + start_delta}..{end + end_delta}'
                data = f'cerune: runtime-v1 {message}\n'.encode() + extra
                return subprocess.CompletedProcess(args, 1, output, data)
            data = f'cerune: runtime-v1 code=division-by-zero node=5 bytes={start}..{end}\n'
            return subprocess.CompletedProcess(args, 1, b'', data.encode())

        with patch('seeded.execute', side_effect=reply) as run:
            result = assess(case, 'cerune', self.source, 1, with_ssa=True)
            self.assertEqual(run.call_count, 8)
            return result

    def test_exact_stop_and_node_agreement(self):
        self.assertEqual(self.check(self.case), ())
        route = 'run-mir --ssa --pass ssa-sccp-v1'
        self.assertIn((route, 'different-node'), self.check(self.case, node=6))
        self.assertIn((route, 'wrong-span', -1, 1), self.check(self.case, start_delta=-1, end_delta=1))
        self.assertIn((route, 'wrong-reason', 'division-overflow'),
                      self.check(self.case, reason='division-overflow'))
        self.assertIn((route, 'oracle-mismatch'), self.check(self.case, output=b'unexpected\n'))

    def test_unanimous_wrong_span_is_a_failure_even_with_the_right_code_and_output(self):
        bad = make_bad_predicate()
        case = FlowCase(Logical("||", Logical("&&", BoolLiteral(False), bad), bad))

        def wrong_site(args, timeout):
            data = self.source.read_bytes()
            start = data.index(b"(v0 / v1)")
            message = f"cerune: runtime-v1 code=division-by-zero node=5 bytes={start}..{start+9}\n"
            return subprocess.CompletedProcess(args, 1, b"entered\n", message.encode())

        with patch("seeded.execute", side_effect=wrong_site):
            result = assess(case, "cerune", self.source, 1, with_ssa=True)
        delta = self.source.read_bytes().index(b"(v0 / v1)") - self.source.read_bytes().index(b"(v3 / v4)")
        self.assertEqual(len(result), 8)
        self.assertTrue(all(row[1:] == ("wrong-span", delta, delta) for row in result))

    def test_nested_minimization_recomputes_the_failing_subexpression(self):
        bad = Binary("/", Leaf(12), Leaf(0))
        case = ExpressionCase(Binary("+", Binary("-", Leaf(50), Leaf(3)), bad))

        def off_by_one(args, timeout):
            data = self.source.read_bytes()
            slash = data.index(b" / ")
            start = data.rindex(b"(", 0, slash)
            end = data.index(b")", slash) + 1
            message = f"cerune: runtime-v1 code=division-by-zero node=5 bytes={start}..{end+1}\n"
            return subprocess.CompletedProcess(args, 1, b"", message.encode())

        def probe(candidate):
            return assess(candidate, "cerune", self.source, 1)

        with patch("seeded.execute", side_effect=off_by_one):
            original = probe(case)
            self.assertIn(("run", "wrong-span", 0, 1), original)
            smaller, _ = expressions.minimize(case, original, probe)
            self.assertEqual(probe(smaller), original)
        self.assertEqual(case.oracle()["expression"], "(v2 / v3)")
        self.assertEqual(smaller.oracle()["expression"], "(v0 / v1)")

    def test_reject_extra_lines_without_saving_them(self):
        for suffix in (b'private text\n', b'cerune: runtime-v1 code=division-by-zero node=5 bytes=1..2\n'):
            result = self.check(self.case, extra=suffix)
            self.assertIn(('run-mir --ssa --pass ssa-sccp-v1', 'invalid-diagnostic'), result)
            self.assertNotIn(suffix.decode().strip(), repr(result))

    def test_reduction_keeps_relative_offsets_as_declarations_get_shorter(self):
        def probe(case):
            return self.check(case, end_delta=2 if case.left == 0 else 1)

        fingerprint = probe(self.case)
        original = self.source.read_bytes().index(b'left / right')
        shrunk, attempts = minimize(self.case, fingerprint, probe)
        self.assertGreater(attempts, 0)
        self.assertEqual(abs(shrunk.left), 1)
        self.assertEqual(probe(shrunk), fingerprint)
        self.assertLess(self.source.read_bytes().index(b'left / right'), original)

    def test_reduction_cannot_trade_overflow_for_division_by_zero(self):
        case = Case(MIN_I32, '/', -1)
        candidate, attempts = minimize(case, ('same',), lambda _: ('same',))
        self.assertEqual(candidate, case)
        self.assertEqual(attempts, 0)

    def test_nested_generators_leave_existing_files_alone_and_forward_ssa(self):
        for generator in (expressions, control_flow):
            with self.subTest(name=generator.__name__):
                existing = self.source.with_name("current.ceru")
                existing.write_bytes(b"keep\n")
                with patch.object(generator, "assess", return_value=()) as run:
                    self.assertEqual(generator.main([
                        "--binary", __file__, "--seed", "0", "--count", "1", "--with-ssa",
                        "--out-dir", str(existing.parent)
                    ]), 0)
                    self.assertTrue(run.call_args.args[-1])
                    self.assertNotEqual(existing, run.call_args.args[2])
                self.assertEqual([existing], list(existing.parent.iterdir()))
                self.assertEqual(existing.read_bytes(), b"keep\n")

    def test_scratch_file_cannot_replace_an_existing_program(self):
        original = self.source.with_name('current.ceru')
        original.write_bytes(b'keep\n')
        with patch('seeded.assess', return_value=()) as run:
            self.assertEqual(main(['--binary', __file__, '--seed', '0', '--count', '1',
                                   '--out-dir', str(original.parent)]), 0)
        self.assertNotEqual(original, run.call_args.args[2])
        self.assertEqual([original], list(original.parent.iterdir()))
        self.assertEqual(original.read_bytes(), b'keep\n')
