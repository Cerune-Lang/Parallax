from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.differential import check_case


class SavedImages(unittest.TestCase):
    case = Path(__file__).resolve().parents[1] / "cases/basic_arithmetic.ceru"
    spec = {"kind": "success", "stdout": "42\n"}

    def run_check(self, *, mismatch=False, refusal=None, partial=False, reason="unsupported scalar type",
                  failed_routes=()):
        builds = []
        replays = []

        def fake(args, timeout):
            if args[1] in failed_routes:
                return CompletedProcess(args, 0, b"wrong output\n", b"")
            if args[1] == "build":
                builds.append(args[2])
                self.assertEqual(Path(args[3]).read_bytes(), self.case.read_bytes())
                self.assertIn("--include-sources", args)
                if not refusal or partial:
                    Path(args[-1]).write_bytes(b"example")
                if refusal:
                    text = f"cerune: cannot build {args[2]} image: {reason}\n"
                    return CompletedProcess(args, 1, b"", text.encode())
                return CompletedProcess(args, 0, b"", b"")
            events = [{"schema": "trace-v1", "event": "end", "status": "complete"}]
            if args[1] == "run-image":
                replays.append(args[2])
                image = Path(args[3])
                self.assertTrue(image.is_file())
                self.assertFalse((image.parent / self.case.name).exists())
                if mismatch and args[2] == "vm":
                    events[:0] = [
                        dict(schema="trace-v1", event="call", function="extra", seq=1),
                        dict(schema="trace-v1", event="return", function="extra", seq=2),
                    ]
            if "--trace" in args:
                Path(args[-1]).write_text("".join(json.dumps(e) + "\n" for e in events))
            return CompletedProcess(args, 0, b"42\n", b"")

        spec = dict(self.spec)
        if refusal:
            spec["image_error"] = refusal
        with patch("scripts.differential.execute", side_effect=fake), redirect_stderr(StringIO()) as log:
            failures = check_case("cerune", self.case, spec, 1, False, quiet=True, verify_images=True)
        self.assertEqual(builds, ["ir", "vm"])
        self.assertEqual(replays, [] if refusal else ["ir", "ir", "vm", "vm"])
        self.assertTrue(self.case.is_file())
        return failures, log.getvalue()

    def test_reads_only_the_images_and_compares_events(self):
        self.assertEqual(self.run_check(), (0, ""))
        failures, reason = self.run_check(mismatch=True)
        self.assertEqual(failures, 1)
        self.assertIn("saved event history differs", reason)

    def test_saved_histories_use_the_first_valid_source_or_replay(self):
        for failed, reference in ((("run",), "run-mir"), (("run", "run-mir", "run-vm"), "run-image ir")):
            with self.subTest(failed=failed):
                self.assertEqual(self.run_check(failed_routes=failed)[0], len(failed))
                count, errors = self.run_check(failed_routes=failed, mismatch=True)
                self.assertEqual(count, len(failed) + 1)
                self.assertIn(f"[run-image vm]: saved event history differs from {reference}", errors)

    def test_replay_checks_the_importing_file_number(self):
        case = self.case.parents[1] / "modules/utf8_parent.ceru"
        spec = json.loads(case.with_suffix(".json").read_text(encoding="utf-8"))
        start = case.read_bytes().index(spec["expression"].encode())
        end = start + len(spec["expression"].encode())

        def fake(args, timeout):
            if args[1] == "build":
                Path(args[-1]).write_bytes(b"example")
                return CompletedProcess(args, 0, b"", b"")
            # Only the VM replay misreports the entry as an anonymous source.
            file_id = 0 if args[1:3] == ["run-image", "vm"] else 1
            if "--trace" in args:
                stop = dict(schema="trace-v1", event="stop", seq=1, node=4, file=file_id,
                            code=spec["code"], start=start, end=end)
                done = dict(schema="trace-v1", event="end", status="complete")
                Path(args[-1]).write_text(json.dumps(stop) + "\n" + json.dumps(done) + "\n")
            file = " file=1" if file_id else ""
            error = f"cerune: runtime-v1 code={spec['code']} node=4{file} bytes={start}..{end}\n"
            return CompletedProcess(args, 1, spec["stdout"].encode(), error.encode())

        with patch("scripts.differential.execute", side_effect=fake), redirect_stderr(StringIO()) as log:
            failures = check_case("cerune", case, spec, 1, False, quiet=True, verify_images=True)
        self.assertEqual(failures, 1)
        self.assertIn("[run-image vm]: stop differs", log.getvalue())

    def test_refusal_requires_the_exact_reason_and_no_partial_file(self):
        reason = "unsupported scalar type"
        self.assertEqual(self.run_check(refusal=reason), (0, ""))
        self.assertEqual(self.run_check(refusal=reason, reason="I/O error")[0], 2)
        self.assertEqual(self.run_check(refusal=reason, partial=True)[0], 2)
