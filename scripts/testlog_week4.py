"""Record observations from live unittest cases. No skipped or unlisted test passes."""

import argparse
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.cases_week4 import CASES
from scripts.fetch_week4 import ROOT

PREFIX = {
    "test_collect": "W1",
    "test_week2": "W2",
    "test_week3": "W3",
    "test_week3_ab": "AB",
    "test_week4": "W4",
    "test_panel_week4": "P",
}


class Ledger(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.rows = {}
        self.failed = []

    def startTest(self, test):
        super().startTest(test)
        self.started = time.perf_counter()
        self.case = test._testMethodName
        self.frame = None
        self.previous = sys.gettrace()
        target = getattr(test, self.case).__code__

        def capture(frame, event, arg):
            if frame.f_code is target:
                frame.f_trace_lines = False
                if event == "return":
                    self.frame = SimpleNamespace(**frame.f_locals)
                return capture

        sys.settrace(capture)

    def stopTest(self, test):
        sys.settrace(self.previous)
        successful = (
            self.frame is not None and getattr(self, "passed", None) == test.id()
        )
        elapsed = (time.perf_counter() - self.started) * 1000
        title, inputs, boundary, expected, measure = CASES[self.case]
        group = PREFIX[test.__class__.__module__]
        if self.case in self.rows:
            raise ValueError("Nonunique test name")
        try:
            actual = measure(self.frame) if successful else "请查看错误日志"
        except Exception as err:  # noqa: BLE001 - include observation errors as failures
            actual = "Observation error: " + repr(err)
            successful = False
        if not successful:
            self.failed.append((test.id(), actual))
        self.rows[self.case] = {
            "group": group,
            "method": test.id(),
            "title": title,
            "inputs": inputs,
            "boundary": boundary,
            "expected": expected,
            "actual": actual,
            "ms": round(elapsed, 3),
            "status": "PASS" if successful else "FAIL",
        }
        self.frame = None
        super().stopTest(test)

    def addSuccess(self, test):
        self.passed = test.id()
        super().addSuccess(test)


def run(out):
    tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    r = Ledger()
    tests.run(r)
    if set(r.rows) != set(CASES):
        raise ValueError("Missing cases " + str(set(r.rows) ^ set(CASES)))
    counts = {}
    rows = []
    for name in CASES:
        x = r.rows[name]
        g = x["group"]
        counts[g] = counts.get(g, 0) + 1
        rows.append(dict(id=f"{g}-{counts[g]:02}", **x))
    out.mkdir(parents=True, exist_ok=True)
    (out / "cases.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    )
    print(counts, len(rows), "run", len(r.failed), "failed", len(r.skipped), "skipped")
    if r.failed or not r.wasSuccessful() or r.skipped:
        print(r.failed, r.errors, r.failures, r.skipped)
        raise SystemExit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "data/panel")
    run(ap.parse_args().out)
