"""Threaded throughput of in-memory BSM quote batches. No HTTP, disk I/O or MC timed."""
import argparse
import os
import platform
from itertools import cycle, islice
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
import pandas as pd

from scripts.chooser import quote
from scripts.run_week3 import ROOT, history_inputs, load_config


def timed_batch(contracts):
    start = perf_counter()
    values = [quote(c)["chooser"] for c in contracts]
    return perf_counter() - start, values


def benchmark(dest, repeats=12, rounds=6):
    if repeats < 2 or rounds < 1:
        raise ValueError("At least two batches and one round required")
    cfg, c = load_config()
    contracts = [x[-1] for x in history_inputs(c, cfg)]
    _, reference = timed_batch(contracts)  # warm-up outside measurements
    runs, totals, details = [], [], []
    # Rotate the order so that no concurrency setting always runs first.
    rotation = cycle([1, 2, 4])
    for turn in range(1, rounds + 1):
        for workers in islice(rotation, 3):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                begin = perf_counter()
                futures = [pool.submit(timed_batch, contracts) for _ in range(repeats)]
                results = [task.result() for task in futures]
                wall = perf_counter() - begin
            times = []
            for i, (elapsed, values) in enumerate(results, 1):
                if values != reference:
                    raise ArithmeticError("Price mismatch")
                times.append(elapsed * 1000)
                runs.append(dict(round=turn, workers=workers, batch=i, quotes=len(values),
                                 latency_ms=times[-1], verified=True))
            details.append(dict(round=turn, workers=workers, batches=repeats, wall_seconds=wall,
                                median_ms=median(times), quotes_per_s=repeats * len(contracts) / wall))
        next(rotation)
    for workers in [1, 2, 4]:
        total = sum(d["wall_seconds"] for d in details if d["workers"] == workers)
        times = [r["latency_ms"] for r in runs if r["workers"] == workers]
        totals.append(dict(workers=workers, batches=len(times), quotes_per_batch=len(contracts),
                           wall_seconds=total, median_ms=median(times), p95_ms=np.percentile(times, 95),
                           max_ms=max(times), batches_per_s=len(times) / total,
                           quotes_per_s=len(times) * len(contracts) / total))
    dest.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(runs).to_csv(dest / "timings.csv", index=False, float_format="%.9f")
    pd.DataFrame(details).to_csv(dest / "rounds.csv", index=False, float_format="%.9f")
    summary = pd.DataFrame(totals)
    summary.to_csv(dest / "benchmark.csv", index=False, float_format="%.9f")
    print(platform.system(), platform.machine(), "logical CPUs", os.cpu_count(),
          "Python", platform.python_version(), "pandas", pd.__version__, "NumPy", np.__version__)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "data/week_03")
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=6)
    args = parser.parse_args()
    benchmark(args.out, args.repeats, args.rounds)
