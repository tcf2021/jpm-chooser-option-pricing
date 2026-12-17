"""Benchmark the archived Week 2 pipeline including CSV output, with no network I/O."""
import argparse
import hashlib
import os
import platform
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from prepare_week2 import build, save


def timed_run(output, expected):
    start = perf_counter()
    frame = build()
    save(frame, output)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    elapsed = perf_counter() - start
    if digest != expected:
        raise ValueError(f"Output mismatch: {output}")
    return len(frame), elapsed, digest


def benchmark(dest):
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    totals = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        reference = root / "reference.csv"
        save(build(), reference)
        expected = hashlib.sha256(reference.read_bytes()).hexdigest()
        for workers in (1, 2, 4):
            begin = perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(timed_run, root / f"{workers}-{i}.csv", expected)
                           for i in range(1, 13)]
                runs = [future.result() for future in futures]
            wall = perf_counter() - begin
            for i, (size, seconds, digest) in enumerate(runs, start=1):
                records.append((workers, i, size, seconds, digest))
            times = [r[1] * 1000 for r in runs]
            totals.append((workers, len(runs), wall, np.median(times), max(times),
                           len(runs) / wall, sum(r[0] for r in runs) / wall))
    runs = pd.DataFrame(records, columns=["workers", "run", "rows", "seconds", "sha256"])
    summary = pd.DataFrame(totals, columns=["workers", "verified", "wall_s", "median_ms",
                                          "max_ms", "batches_per_s", "rows_per_s"])
    runs.to_csv(dest / "runs.csv", index=False, float_format="%.6f")
    summary.to_csv(dest / "timing.csv", index=False, float_format="%.6f")
    print(platform.system(), platform.machine(), "logical CPUs", os.cpu_count(),
          "Python", platform.python_version(), "pandas", pd.__version__, "NumPy", np.__version__)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/week_02/experiments"))
    benchmark(parser.parse_args().out)
