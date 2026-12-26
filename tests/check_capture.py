"""Reproduce the acquisition intervals and first decision from a recorded stream."""

from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fusion import Fusion


def main():
    stream = Fusion()
    times = {k: [] for k in "IUW"}
    changes = []
    trace = (ROOT / "qa/first.log").read_text(encoding="ascii").splitlines()
    if not trace or trace[0] != "HOPPER,1":
        raise ValueError("Expected the original Uno capture header.")
    for record in trace[1:]:
        if not stream.feed(record):
            raise ValueError(f"Invalid record in the supplied capture: {record}")
        times[record[0]].append(stream.t)
        status = stream.snapshot()["state"]
        if not changes or status != changes[-1][1]:
            changes.append((stream.t, status))

    for key, ticks in times.items():
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        print(f"{key}   {len(ticks):3d} records   median interval {median(gaps):5.1f} ms")

    if changes != [(844, "HOLD"), (1366, "AVAILABLE")]:
        raise ValueError(f"Unexpected decisions for the original capture: {changes}")
    elapsed = changes[1][0] - changes[0][0]
    print(f"First AVAILABLE after {elapsed} ms of recorded data.")
    print(f"Valid channels at the final sample: {stream.snapshot()['valid_count']}/6")


if __name__ == "__main__":
    main()
