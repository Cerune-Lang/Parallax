from pathlib import Path
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compiled_arguments import CASES, LIST, SEED, compare, observed


def outcome(code=1, out=b"before\n", err=b"stop node=1 file=2 bytes=5..8\n"):
    return CompletedProcess([], code, out, err)


class ArgumentComparison(unittest.TestCase):
    def test_each_input_gets_its_own_reference(self):
        for cases, count in ((CASES, 7), (LIST, 6), (SEED, 12)):
            self.assertEqual(len({name for name, _, _ in cases}), count)
            self.assertEqual(len({argv for _, argv, _ in cases}), count)

    def test_mismatched_stop_or_partial_output_fails(self):
        for actual in [outcome(0), outcome(2), outcome(out=b""), outcome(err=b""),
                       outcome(err=b"stop node=2 file=2 bytes=5..8\n"),
                       outcome(err=b"stop node=1 file=2 bytes=6..8\n")]:
            with self.assertRaises(ValueError):
                compare(actual, outcome())

    def test_only_the_windows_diagnostic_can_end_in_crlf(self):
        expected = outcome(err=b"stop\n")
        actual = outcome(err=b"stop\r\n")
        compare(actual, expected, windows=True)
        with self.assertRaises(ValueError):
            compare(actual, expected)
        with self.assertRaises(ValueError):
            compare(outcome(out=b"before\r\n", err=b"stop\r\n"), expected, windows=True)

    def test_early_refusal_requires_the_expected_limit_and_no_trace(self):
        spec = LIST[-1][2]
        diagnostic = b"cerune: arguments-v1 phase=capture code=count-limit-exceeded\n"
        with tempfile.TemporaryDirectory() as folder, patch("compiled_arguments.execute") as run:
            trace = Path(folder) / "events"
            for out, err in ((b"ran", diagnostic), (b"", diagnostic.replace(b"count", b"byte"))):
                run.return_value = outcome(out=out, err=err)
                with self.assertRaises(ValueError):
                    observed([], spec, None, trace)
            run.return_value = outcome(out=b"", err=diagnostic)
            self.assertEqual(observed([], spec, None, trace)[1], [])
            trace.touch()
            with self.assertRaises(ValueError):
                observed([], spec, None, trace)
