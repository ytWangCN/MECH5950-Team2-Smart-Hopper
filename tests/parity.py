"""Compare every field of the native app's Fusion.js to the Python monitor.

Run from the repository root with python3 -B tests/parity.py
Requires Node.js only for this development check, never for the app itself.
"""

import io
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_fusion
from fusion import Fusion

# Run in a browser-like context (including unrelated globals) and CommonJS.
NODE_CHECK = r"""
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const Native = require("./reference/Fusion.js");
assert.equal(Native, Native.Fusion);
const scope = vm.createContext({ window: {} });
vm.runInContext('const IR = 123, US = 456, TTL = 789;', scope);
vm.runInContext(fs.readFileSync("reference/Fusion.js", "utf8"), scope);
const cfg = require("./settings.json");
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
for (const lines of cases) {
  const a = new Native(cfg), b = new scope.window.Fusion(cfg);
  for (const line of [null, ...lines]) {
    const output = f => JSON.stringify([line === null ? null : f.feed(line), f.t, f.snapshot()]);
    const state = output(a);
    assert.equal(state, output(b));
    process.stdout.write(state + "\n");
  }
}
"""


def test_streams():
    """Reuse inputs from the existing independent behavior tests."""
    streams = []

    class RecordingFusion(Fusion):
        def __init__(self, *args, **kwargs):
            if not hasattr(self, "saved_lines"):
                self.saved_lines = []
                streams.append(self.saved_lines)
            super().__init__(*args, **kwargs)

        def feed(self, line):
            self.saved_lines.append(line)
            return super().feed(line)

    with patch.object(test_fusion, "Fusion", RecordingFusion):
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_fusion)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        if not result.wasSuccessful():
            raise AssertionError(result.errors + result.failures)
        print(f"Python baseline: {result.testsRun} behavior tests passed")
    return streams


def edge_cases():
    lines = [
        "",
        " ",
        "garbage",
        "__proto__,1,1",
        "constructor,1,1",
        "HOPPER,1\r\n",
        "I,2,-1,0,8190,8191",
        "I,2,100,100,100,100",
        "W,2,-8388608",
        "W,3,8388607",
        "W,4,8388608",
        "W,5,-8388609",
        "W,6,-82_967",
        "U,7,+1324",
        "U,8,",
        "U,9,1e3",
        "U,10,NaN",
        "W,11,0x800",
        "U,12,123.0",
        "U,13,123,456",
        "U,14,116",
        "U,15,23325",
        "U,16,0",
        "W,17,    -200 ",
        "U,18, x",
        "W,19,x",
        "W,-1,0",
        "I,20,0,x,50,600",
        "U,4294967296,500",
        "W,4294967295,1",
        "U,0,500",
        "W,0,0",
        "W,0,-300",
        "I,801,x,x,x,x",
        "HOPPER,1",
    ]
    r = random.Random(5950)
    t = 0
    for _ in range(2500):
        t += r.choice((0, 1, 35, 70, 80, 90, 111, 120, 220, 270, 550, 800, 801))
        sensor = r.choice("IUW")
        if sensor == "I":
            packet = [r.choice((r.randint(65, 270), "x", 0, 8191)) for _ in range(4)]
        elif sensor == "U":
            packet = [r.choice((r.randint(250, 1510), "x", 1324, 324))]
        else:
            packet = [r.choice((r.randint(-84000, -80000), "x", -82967, 1500000))]
        lines.append(",".join(map(str, [sensor, t] + packet)))
    return lines


def compare(label, cases):
    out = subprocess.run(
        ["node", "-e", NODE_CHECK],
        input=json.dumps(cases),
        text=True,
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    )
    results = iter(out.stdout.splitlines())
    states = set()
    total = 0
    for index, lines in enumerate(cases):
        f = Fusion()
        for n, line in enumerate([None, *lines]):
            expected = [None if line is None else f.feed(line), f.t, f.snapshot()]
            actual = json.loads(next(results))
            # JSON numbers 1 and 1.0 are equivalent; null is never omitted.
            if expected != actual:
                raise AssertionError(
                    f"{label} case {index}, frame {n}, {line!r}\n"
                    f"python={expected!r}\njs={actual!r}"
                )
            states.add(expected[2]["state"])
            total += line is not None
    assert next(results, None) is None
    print(
        f"{label}: {total} input lines, {len(cases)} initial states, "
        f"full snapshot match ({', '.join(sorted(states))})"
    )


if __name__ == "__main__":
    compare("qa/first.log", [(ROOT / "qa/first.log").read_text().splitlines()])
    compare("simulated sensor streams", test_streams())
    compare("invalid frames, resets and seeded mixed streams", [edge_cases()])
