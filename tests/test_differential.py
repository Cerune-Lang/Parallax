from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from unittest.mock import patch
import subprocess
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.differential import check_call_sites, check_case, check_history, compare_result, stop_span

class TestOracle(unittest.TestCase):
    def test_file_stop_includes_progress_and_operation(self):
        spec = dict(kind="file_failure", code="limit-exceeded", operation="read-text",
                    phase="read", stdout="saved\n", limit=6, requested="unknown",
                    transferred=7, cleanup="closed")
        diagnostic = (b"cerune: file-v1 operation=read-text phase=read code=limit-exceeded limit=6 "
                      b"requested=unknown transferred=7 progress=known created=no cleanup=closed "
                      b"node=29 file=3 bytes=70..110\n")
        result = subprocess.CompletedProcess([], 1, b"saved\n", diagnostic)
        stop = dict(schema="trace-v1", seq=1, event="stop", operation="read-text",
                    node=29, file=3, start=70, end=110, code="limit-exceeded")
        end = dict(schema="trace-v1", event="end", status="complete")
        self.assertTrue(compare_result(result, spec))
        check_history(result, [stop, end], spec, (70, 110), file_id=3)
        for change in (dict(transferred=6), dict(phase="decode"), dict(cleanup="failed"), dict(stdout="")):
            self.assertFalse(compare_result(result, dict(spec, **change)))
        for change in (dict(node=30), dict(file=2), dict(end=111), dict(operation="write-new")):
            with self.assertRaises(ValueError):
                check_history(result, [dict(stop, **change), end], spec, (70, 110), file_id=3)

    def test_line_input_compares_consumption_prior_output_and_stop(self):
        spec = {"kind": "read_failure", "stdout": "ready\n", "code": "limit-exceeded",
                "limit": 6, "consumed": 7}
        diagnostic = (b"cerune: io-v1 operation=read-line code=limit-exceeded limit=6 "
                      b"consumed=7 consumption=known node=1 file=2 bytes=206..240\n")
        result = subprocess.CompletedProcess([], 1, b"ready\n", diagnostic)
        stop = dict(schema="trace-v1", seq=1, event="stop", operation="read-line",
                    node=1, file=2, start=206, end=240, code="limit-exceeded")
        end = dict(schema="trace-v1", event="end", status="complete")
        self.assertTrue(compare_result(result, spec))
        check_history(result, [stop, end], spec, (206, 240), file_id=2)
        for change in (dict(consumed=6), dict(limit=7), dict(stdout=""), dict(code="invalid-utf8")):
            self.assertFalse(compare_result(result, dict(spec, **change)))
        for change in (dict(node=2), dict(file=1), dict(end=239), dict(operation="write")):
            with self.assertRaises(ValueError):
                check_history(result, [dict(stop, **change), end], spec, (206, 240), file_id=2)

    def test_argument_stop_requires_index_origin_operation_and_prior_output(self):
        spec = dict(kind="argument_failure", code="invalid-index", index=-1, stdout="0\nMissing{}\n")
        diagnostic = (b"cerune: arguments-v1 phase=execute operation=get code=invalid-index "
                      b"index=-1 node=13 file=2 bytes=350..373\n")
        result = subprocess.CompletedProcess([], 1, spec["stdout"].encode(), diagnostic)
        stop = dict(schema="trace-v1", seq=1, event="stop", operation="get",
                    node=13, file=2, start=350, end=373, code="invalid-index")
        end = dict(schema="trace-v1", event="end", status="complete")
        self.assertTrue(compare_result(result, spec))
        check_history(result, [stop, end], spec, (350, 373), file_id=2)
        for change in (dict(index=0), dict(code="budget-exceeded"), dict(stdout="")):
            self.assertFalse(compare_result(result, dict(spec, **change)))
        for change in (dict(node=9), dict(file=1), dict(start=351), dict(operation="count")):
            with self.assertRaises(ValueError):
                check_history(result, [dict(stop, **change), end], spec, (350, 373), file_id=2)

    def test_success(self):
        result = subprocess.CompletedProcess([], 0, b"42\n", b"")
        self.assertTrue(compare_result(result, {"kind":"success", "stdout":"42\n"}))
    def test_expected_failure(self):
        result = subprocess.CompletedProcess([], 1, b"before\n", b"cerune: runtime-v1 code=division-by-zero origin=x\n")
        self.assertTrue(compare_result(result, {"kind":"failure", "code":"division-by-zero", "stdout":"before\n"}))
    def test_crash_rejected(self):
        result = subprocess.CompletedProcess([], -11, b"before\n", b"cerune: runtime-v1 code=division-by-zero\n")
        self.assertFalse(compare_result(result, {"kind":"failure", "code":"division-by-zero", "stdout":"before\n"}))



class TraceChecks(unittest.TestCase):
    spec = {"kind": "failure", "code": "division-by-zero", "stdout": "before\n", "expression": "1 / 0"}
    stop = {"schema": "trace-v1", "event": "stop", "seq": 1, "code": "division-by-zero",
            "node": 3, "file": 0, "start": 24, "end": 29}
    end = {"schema": "trace-v1", "event": "end", "status": "complete"}
    failure = subprocess.CompletedProcess(
        [], 1, b"before\n", b"cerune: runtime-v1 code=division-by-zero node=3 bytes=24..29\n"
    )

    def test_positions_count_bytes_including_cr_and_multibyte_text(self):
        prefix = 'print("計測");\r\nprint('.encode()
        self.assertEqual(stop_span(prefix + b"1 / 0);", self.spec), (24, 29))
        for source in (b"print(2);", b"1 / 0 + 1 / 0"):
            with self.assertRaises(ValueError):
                stop_span(source, self.spec)

    def test_plain_runs_compare_the_exact_stop_without_enabling_trace(self):
        path = Path(__file__).resolve().parents[1] / "cases/stop_after_loop.ceru"
        spec = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        source = path.read_bytes()
        start, end = stop_span(source, spec)
        wrong = source.index(b"1 / 0")
        reason = "cerune: runtime-v1 code=division-by-zero"
        good = f"{reason} node=3 bytes={start}..{end}\n"
        for message, failures in (
            (good, 0),
            (f"{reason} node=3 bytes={wrong}..{wrong + 5}\n", 3),
            (good.replace("node=3 ", ""), 3),
            (good.replace("node=3", "node=03"), 3),
            (good.replace("bytes=", "file=1 bytes="), 3),
            (good + "extra\n", 3),
        ):
            result = subprocess.CompletedProcess([], 1, spec["stdout"].encode(), message.encode())
            with self.subTest(message=message), patch("scripts.differential.execute", return_value=result) as run:
                with redirect_stderr(StringIO()):
                    self.assertEqual(check_case("cerune", path, spec, 1, False, quiet=True), failures)
                self.assertEqual(run.call_count, 3)
                for call in run.call_args_list:
                    self.assertNotIn("--trace", call.args[0])

        def different_vm_node(args, timeout):
            message = good.replace("node=3", "node=4") if args[1] == "run-vm" else good
            return subprocess.CompletedProcess(args, 1, spec["stdout"].encode(), message.encode())

        with patch("scripts.differential.execute", side_effect=different_vm_node), redirect_stderr(StringIO()):
            self.assertEqual(check_case("cerune", path, spec, 1, False, quiet=True), 1)

    def test_invalid_run_does_not_fail_other_routes_or_disable_their_comparison(self):
        path = Path(__file__).resolve().parents[1] / "cases/stop_after_loop.ceru"
        spec = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        start, end = stop_span(path.read_bytes(), spec)

        def fake(args, timeout):
            offset = 0 if args[1] == "run" else start
            node = 4 if mismatch and args[1] == "run-vm" else 3
            if "--trace" in args:
                stop = dict(self.stop, node=node, start=offset, end=end)
                Path(args[-1]).write_text(json.dumps(stop) + "\n" + json.dumps(self.end))
            message = f"cerune: runtime-v1 code=division-by-zero node={node} bytes={offset}..{end}\n"
            return subprocess.CompletedProcess(args, 1, spec["stdout"].encode(), message.encode())

        for trace in (False, True):
            for mismatch in (False, True):
                with self.subTest(trace=trace, mismatch=mismatch), patch("scripts.differential.execute", side_effect=fake):
                    with redirect_stderr(StringIO()) as errors:
                        failures = check_case("cerune", path, spec, 1, trace, quiet=True)
                    self.assertEqual(failures, 2 if mismatch else 1)
                    self.assertIn("[run]:", errors.getvalue())
                    if mismatch:
                        self.assertIn("[run-vm]:", errors.getvalue())
                        self.assertIn("differs from run-mir", errors.getvalue())

    def test_plain_failure_without_expression_still_compares_reason_and_output(self):
        spec = {k: v for k, v in self.spec.items() if k != "expression"}
        with patch("scripts.differential.execute", return_value=self.failure):
            self.assertEqual(check_case("cerune", Path(__file__), spec, 1, False, quiet=True), 0)

    def test_only_the_innermost_call_can_return(self):
        def events(*pairs):
            return [dict(schema="trace-v1", seq=i, event=kind, function=name)
                    for i, (kind, name) in enumerate(pairs, 1)]

        enter, nested = ("call", "read"), ("call", "close")
        leave, done = ("return", "read"), ("return", "close")
        spec = dict(kind="success", calls=["read", "close"], returns=["close", "read"])
        check_history(None, events(enter, nested, done, leave) + [self.end], spec, None)
        for steps in [(enter, nested, leave, done), (done,), (enter,), (enter, done),
                      (("call", None), ("return", None)), (enter, ("return", ""))]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                check_history(None, events(*steps) + [self.end], dict(kind="success"), None)
        # Both functions ran, but close ran after read had returned.
        with self.assertRaisesRegex(ValueError, "return order"):
            check_history(None, events(enter, leave, nested, done) + [self.end], spec, None)
        recursive = events(enter, enter, leave, leave) + [self.end]
        twice = dict(kind="success", calls=["read", "read"], returns=["read", "read"])
        check_history(None, recursive, dict(twice, call_depths=[1, 2]), None)
        for depths in [[1, 1], [True, 2]]:
            with self.assertRaisesRegex(ValueError, "nesting"):
                check_history(None, recursive, dict(twice, call_depths=depths), None)

    def test_deferred_calls_need_their_own_sites_even_when_every_route_agrees(self):
        path = Path(__file__).resolve().parents[1] / "cases/scope_exit/release.ceru"
        spec = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        source = path.read_bytes()
        def call(text):
            start = source.index(text)
            return dict(event="call", file=0, start=start, end=start + len(text))
        read = call(b"read(true)")
        inner = call(b"defer finish(9);")
        outer = call(b"defer finish(8);")
        good = [read, inner, outer, self.end]
        bad = [read, inner, inner, self.end]
        for records, images, failures in [(good, good, 0), (bad, bad, 10), (good, bad, 2)]:
            errors = StringIO()
            with patch("scripts.differential.checked_run", return_value=records), \
                    patch("scripts.differential.check_image", return_value=images), \
                    redirect_stderr(errors):
                actual = check_case("cerune", path, spec, 3, True, quiet=True, verify_images=True)
            self.assertEqual(actual, failures)
            self.assertEqual(errors.getvalue().count("unexpected call sites"), failures)

    def test_repeated_calls_can_share_one_site_but_must_use_integer_offsets(self):
        event = dict(event="call", file=0, start=1, end=8)
        sites = [(0, 1, 8)] * 2
        check_call_sites([event, event], sites)
        for change in [dict(file=1), dict(start=True), dict(end=None)]:
            with self.assertRaisesRegex(ValueError, "call site"):
                check_call_sites([event, dict(event, **change)], sites)

    def test_stop_preserves_the_unfinished_call(self):
        call = dict(schema="trace-v1", seq=1, event="call", function="read")
        leave = dict(call, seq=2, event="return")
        expected = dict(self.spec, calls=["read"], returns=[])
        check_history(self.failure, [call, dict(self.stop, seq=2), self.end], expected, (24, 29))
        for name, reason in [("read", "return order"), ("other", "active call")]:
            events = [call, dict(leave, function=name), dict(self.stop, seq=3), self.end]
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, reason):
                check_history(self.failure, events, expected, (24, 29))

    def test_cli_and_trace_must_identify_the_expected_site(self):
        check_history(self.failure, [self.stop, self.end], self.spec, (24, 29))
        for field, value in (("node", 4), ("file", 2), ("start", 23), ("end", 30),
                             ("code", "integer-overflow"), ("seq", 2), ("seq", True),
                             ("seq", 1.0), ("start", 24.0), ("end", 29.0)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_history(self.failure, [{**self.stop, field: value}, self.end], self.spec, (24, 29))
        with self.assertRaises(ValueError):
            check_history(self.failure, [self.stop, self.end], self.spec, (23, 28))

    def test_incomplete_or_extra_events_fail(self):
        for records in ([], [self.stop], [self.end], [self.stop, self.stop, self.end],
                        [self.stop, {**self.end, "status": "truncated"}]):
            with self.assertRaises(ValueError):
                check_history(self.failure, records, self.spec, (24, 29))
        with self.assertRaises(ValueError):
            check_history(self.failure, [self.stop, self.end], {"kind": "success"}, None)

    def test_imported_stop_checks_the_oracle_even_if_the_trace_and_cli_agree(self):
        def failure(file_id):
            message = f"cerune: runtime-v1 code=division-by-zero node=3 file={file_id} bytes=24..29\n"
            return subprocess.CompletedProcess([], 1, b"before\n", message.encode())

        def events(file_id):
            return [dict(self.stop, file=file_id), self.end]

        check_history(failure(2), events(2), self.spec, (24, 29), file_id=2)
        for cli, trace in ((3, 3), (2, 3), (3, 2), (2, 2.0)):
            with self.subTest(cli=cli, trace=trace), self.assertRaises(ValueError):
                check_history(failure(cli), events(trace), self.spec, (24, 29), file_id=2)
        with self.assertRaises(ValueError):
            check_history(failure(2), events(2), self.spec, (24, 29))

    def test_imported_entry_stop_uses_the_fixture_file_id(self):
        path = Path(__file__).resolve().parents[1] / "modules/utf8_parent.ceru"
        spec = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        start, end = stop_span(path.read_bytes(), spec)
        self.assertEqual(path.read_bytes()[start:end], b"borrow row[1 .. end]")

        def fake(args, timeout):
            # Both observations agree, even in the run with the wrong expected file.
            if "--trace" in args:
                stop = dict(self.stop, file=1, start=start, end=end, code="array-range-out-of-bounds")
                Path(args[-1]).write_text(json.dumps(stop) + "\n" + json.dumps(self.end))
            message = f"cerune: runtime-v1 code=array-range-out-of-bounds node=3 file=1 bytes={start}..{end}\n"
            return subprocess.CompletedProcess(args, 1, b"Invalid{offset: 1}\nafter\n", message.encode())

        with patch("scripts.differential.execute", side_effect=fake), redirect_stderr(StringIO()):
            for trace, routes in ((False, 3), (True, 8)):
                self.assertEqual(check_case("cerune", path, spec, 1, trace, quiet=True), 0)
                for wrong in (0, 2):
                    with self.subTest(file_id=wrong, trace=trace):
                        self.assertEqual(check_case("cerune", path, dict(spec, file_id=wrong),
                                                    1, trace, quiet=True), routes)
                for invalid in (True, 1.0, -1, "1"):
                    with self.subTest(file_id=invalid, trace=trace), self.assertRaisesRegex(ValueError, "file_id"):
                        check_case("cerune", path, dict(spec, file_id=invalid), 1, trace, quiet=True)

    def test_observer_and_pass_differences_are_detected(self):
        def fake(args, timeout):
            output = b"ok\n"
            if "--trace" in args:
                events = [self.end]
                if "ssa-sccp-v1" in args:
                    output = b"changed\n"
                if "ssa-licm-v1" in args:
                    events[:0] = [
                        dict(schema="trace-v1", event="call", function="extra", seq=1),
                        dict(schema="trace-v1", event="return", function="extra", seq=2),
                    ]
                Path(args[-1]).write_text("".join(json.dumps(row) + "\n" for row in events))
            return subprocess.CompletedProcess(args, 0, output, b"")

        with patch("scripts.differential.execute", side_effect=fake) as run:
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors:
                failures = check_case("cerune", Path(__file__), {"kind": "success", "stdout": "ok\n"}, 1, True)
            self.assertEqual(run.call_count, 16)
            self.assertEqual(failures, 2)
            self.assertIn("tracing changed", errors.getvalue())
            self.assertIn("event history differs", errors.getvalue())


if __name__ == "__main__": unittest.main()
