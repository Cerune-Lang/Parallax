import os
import subprocess
import sys
import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cerune_calls import CallCase, decode, expand
from differential import check_generated, check_history, stop_span

def rows():
    return [(mode,3,second if mode in (3,6) else -2)
            for second in (0,1) for mode in range(8)]

def protocol(cases):
    return "\n".join(map(str,[1,len(cases),*(x for row in cases for x in row)]))+"\n"

class CallProtocolTests(unittest.TestCase):
    def test_oracles(self):
        cases=decode(protocol(rows()))
        expected=("1\n","2\n","3\n-2\n1\n","91\n3\n","3\n6\n-2\n","3\ncall!\n","88\n")
        for case, stdout in zip(cases[:7],expected):
            self.assertEqual(case.oracle()["kind"], "success")
            self.assertEqual(case.oracle()["stdout"], stdout)
        self.assertEqual(cases[1].oracle()["calls"], ["add", "twice", "add"])
        self.assertEqual(cases[1].oracle()["returns"], ["add", "add", "twice"])
        self.assertEqual(cases[7].oracle(),{
            "kind": "failure", "code": "division-by-zero", "stdout": "3\n",
            "expression": "1 / 0", "calls": ["seen"], "returns": ["seen"]})
        self.assertEqual(cases[11].oracle()["stdout"],"91\n92\n4\n")
        self.assertEqual(cases[14].oracle()["stdout"],"3\n88\n")

    def test_sources(self):
        cases=decode(protocol(rows()))
        for mode,part in [(1,"twice(add("),(2,"seen(3), seen(-2)"),
                          (3,"if flag == 0 { return value; }"),
                          (4,"copy[0] = copy[0] + delta;"),
                          (5,'concat(text, "!")'),(6,"if skip { return; }"),
                          (7,"seen(1 / 0)")]:
            self.assertIn(part,cases[mode].source())

    def test_invalid_inputs(self):
        original=rows()
        bad=("", "1\n16\n",protocol(original)+"0\n",
             protocol([(8,3,0),*original[1:]]),
             protocol([(0,41,0),*original[1:]]),
             protocol([(0,3,41),*original[1:]]),
             protocol([(1 if mode==0 else mode,a,b) for mode,a,b in original]),
             protocol([(3,3,2) if i==3 else row for i,row in enumerate(original)]),
             protocol([(3,3,0) if i==11 else row for i,row in enumerate(original)]),
             protocol(original).replace("\n3\n","\n3_0\n",1))
        for data in bad:
            with self.subTest(data=data[:25]),self.assertRaises(ValueError):
                decode(data)

    def test_competing_calls(self):
        cases = list(expand(decode(protocol(rows()))))
        self.assertEqual(len(cases), 20)
        left, right = cases[8:10]
        self.assertEqual(left.oracle()["stdout"], right.oracle()["stdout"])
        for case, expression, order in [(left, "11 / n", ["first"]), (right, "22 / n", ["first", "second"])]:
            raw = case.source().replace("\n", "\r\n").encode()
            spec = case.oracle()
            self.assertEqual(spec["calls"], order)
            self.assertEqual(spec["returns"], order[:-1])
            start, end = stop_span(raw, spec)
            self.assertEqual(raw[start:end].decode(), expression)
            self.assertGreater(start, raw.decode().index(expression))

    def test_reject_second_call_even_if_all_routes_agree(self):
        spec = CallCase(8, 3, 0).oracle()
        records = [{"schema": "trace-v1", "event": "call", "function": name, "seq": i}
                   for i, name in enumerate(["first", "second"], 1)]
        records.append({"schema": "trace-v1", "event": "end", "status": "complete"})
        with self.assertRaisesRegex(ValueError, "call order"):
            check_history(None, records, spec, (0, 6))

    def test_four_routes_and_stdout(self):
        case = CallCase(7, 3, 0)
        raw = case.source().replace("\n", os.linesep).encode()
        start = raw.index(b"1 / 0")
        message = f"cerune: runtime-v1 code=division-by-zero node=3 bytes={start}..{start + 5}\n"
        good = subprocess.CompletedProcess([], 1, b"3\n", message.encode())
        bad = subprocess.CompletedProcess([], 1, b"", good.stderr)
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors:
            with patch("differential.execute", return_value=good) as run:
                self.assertFalse(check_generated("cerune", [case], "call", False, include_ssa=True))
                self.assertEqual(run.call_count, 4)
                ssa = run.call_args_list[2].args[0]
                self.assertEqual((ssa[1], ssa[3]), ("run-mir", "--ssa"))
            with patch("differential.execute", side_effect=[good, bad, good, good]):
                self.assertTrue(check_generated("cerune", [case], "call", False, include_ssa=True))
                self.assertIn("run-mir", errors.getvalue())

if __name__=="__main__":
    unittest.main()
