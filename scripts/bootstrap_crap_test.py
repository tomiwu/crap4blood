#!/usr/bin/env python3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap_crap import GateError, analyze, function_ranges, parse_lcov


SOURCE = '''namespace demo

pub fn first() -> str {
    let s = "} {"
    // }
    let c = '}'
    let r = r#"}"#
    s
}

pub fn Counter.step(c: Counter) -> i64 {
    if c.n > 0 { 1 } else { 0 }
}
'''


class BootstrapCrapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "src").mkdir()
        (self.root / "src/a.blood").write_text(SOURCE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def defs(self, cc=2):
        return [
            {"name": "demo.first", "file": "src/a.blood", "kind": "fn", "cc": 1},
            {"name": "demo.Counter.step", "file": "src/a.blood", "kind": "fn", "cc": cc},
            {"name": "std.other", "file": "std/a.blood", "kind": "fn", "cc": 50},
            {"name": "sample.x", "file": "tests/sample/src/main.blood", "kind": "fn", "cc": 50},
        ]

    def test_ranges_ignore_literals_and_comments(self):
        self.assertEqual(function_ranges(SOURCE), [("first", 3, 9), ("Counter.step", 11, 13)])

    def test_scores(self):
        lcov = "SF:src/a.blood\nDA:4,1\nDA:8,1\nDA:12,1\nDA:13,0\nend_of_record\n"
        rows = {r["name"]: r for r in analyze(self.defs(), lcov, self.root)}
        self.assertEqual(set(rows), {"demo.first", "demo.Counter.step"})
        self.assertEqual(rows["demo.first"]["crap"], 1)
        self.assertEqual(rows["demo.Counter.step"]["coverage"], 0.5)
        self.assertEqual(rows["demo.Counter.step"]["crap"], 2.5)

    def test_missing_coverage_is_zero(self):
        rows = {r["name"]: r for r in analyze(self.defs(3), "", self.root)}
        self.assertEqual(rows["demo.Counter.step"]["crap"], 12)

    def test_errors(self):
        with self.assertRaises(GateError):
            analyze([], "", self.root)
        with self.assertRaises(GateError):
            parse_lcov("DA:1,1\n", self.root)
        with self.assertRaises(GateError):
            analyze([{"name": "demo.none", "file": "src/a.blood", "kind": "fn", "cc": 1}], "", self.root)


if __name__ == "__main__":
    unittest.main()
