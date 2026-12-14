import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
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

    def test_scratch_file_cannot_replace_an_existing_program(self):
        original = self.source.with_name('current.ceru')
        original.write_bytes(b'keep\n')
        with patch('seeded.assess', return_value=()) as run:
            self.assertEqual(main(['--binary', __file__, '--seed', '0', '--count', '1',
                                   '--out-dir', str(original.parent)]), 0)
        self.assertNotEqual(original, run.call_args.args[2])
        self.assertEqual([original], list(original.parent.iterdir()))
        self.assertEqual(original.read_bytes(), b'keep\n')
