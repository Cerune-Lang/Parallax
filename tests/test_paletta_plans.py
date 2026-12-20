import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paletta_plans import export, MAX_INPUT


class PalettaPlans(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / "plans"

    def program(self, index):
        root = self.output / f"case-{index:02d}"
        source = (root / "program.ceru").read_bytes()
        plan = json.loads((root / "plan.json").read_bytes())
        self.assertEqual(plan["schema"], "paletta-plan-v1")
        entry = plan["cases"]["program"]
        self.assertEqual(entry["source"], "program.ceru")
        self.assertEqual(entry["sha256"], hashlib.sha256(source).hexdigest())
        self.assertIs(entry["images"], True)
        self.assertNotIn(b"\r", source)
        return source, entry

    def test_arithmetic_uses_the_written_bytes_and_keeps_earlier_runs(self):
        data = b"-7\r\n3\r\n2\r\n" * 12
        self.assertEqual(export("arithmetic", BytesIO(data), self.output), 12)
        _, entry = self.program(11)
        self.assertEqual(entry["stdout"], "-3\n")
        self.assertNotIn("stop", entry)
        with self.assertRaises(FileExistsError):
            export("arithmetic", BytesIO(b"1\n0\n1\n" * 12), self.output)
        self.assertEqual(self.program(11)[1], entry)

    def test_same_division_skipped_and_evaluated(self):
        rows = [(0, guard, 0, 1, 0, 3, 1, 0, 0) for guard in (0, 1)] * 12
        numbers = [1, 24, *(value for row in rows for value in row)]
        data = "\n".join(map(str, numbers)).encode()
        self.assertEqual(export("flow", BytesIO(data), self.output), 24)
        _, skipped = self.program(0)
        self.assertEqual(skipped["stdout"], "entered\nelse\nend\n")
        self.assertNotIn("stop", skipped)
        source, executed = self.program(1)
        self.assertEqual(executed["stdout"], "entered\n")
        self.assertEqual(executed["stop"]["code"], "division-by-zero")
        self.assertEqual(source.count(executed["stop"]["expression"].encode()), 1)

    def test_invalid_batch_leaves_no_plans(self):
        for data in (b"", b"1\n0\n2\n" * 11 + b"1\n9\n2\n", b"\xff", b"0" * (MAX_INPUT + 1)):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                export("arithmetic", BytesIO(data), self.output)
            self.assertFalse(self.output.exists())
