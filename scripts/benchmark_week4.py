"""Throughput and wall-clock latency for independent seeded Heston QE-M batches."""

import argparse
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import numpy as np
import pandas as pd

from scripts.chooser import Contract
from scripts.heston_week4 import Parameters, payoff_samples, qe_paths
from scripts.run_week4 import ARCHIVE, CFG, OUT, export


def work(case, p, n, steps, seed):
    t = perf_counter()
    levels = qe_paths(case.spot, case.rate, case.dividend, p, steps, n, seed)
    pay, _ = payoff_samples(levels, case)
    mean = float(pay.mean())
    return mean, 1000 * (perf_counter() - t)


def benchmark(out, rounds, repeats, paths, steps):
    if min(rounds, repeats, paths) < 2:
        raise ValueError("At least two rounds, batches and paths required")
    src = out / "parameters.csv"
    par = pd.read_csv(src if src.exists() else ARCHIVE / "parameters.csv").iloc[0].to_dict()
    p = Parameters(**{k: par[k] for k in Parameters.__annotations__})
    case = Contract(
        par["spot"],
        CFG["chooser"]["main_strike"],
        par["rate"],
        par["dividend"],
        par["sigma"],
        0.5,
        1.0,
    )
    expect = [work(case, p, paths, steps, 41000 + i)[0] for i in range(repeats)]
    batches, detail, summary = [], [], []
    for j in range(rounds):
        for w in np.roll([1, 2, 4], -j).tolist():
            with ThreadPoolExecutor(w) as ex:
                start = perf_counter()
                tasks = [ex.submit(work, case, p, paths, steps, 41000 + i) for i in range(repeats)]
                values = [task.result() for task in tasks]
                wall = perf_counter() - start
            for i, (mean, ms) in enumerate(values):
                if mean != expect[i]:
                    raise ArithmeticError("Concurrency changed price")
                batches.append(
                    dict(round=j + 1, workers=w, seed=41000 + i, price=mean, ms=ms, verified=True)
                )
            detail.append(
                dict(round=j + 1, workers=w, seconds=wall, paths_s=paths * repeats / wall)
            )
    for w in (1, 2, 4):
        ms = [b["ms"] for b in batches if b["workers"] == w]
        wall = sum(d["seconds"] for d in detail if d["workers"] == w)
        summary.append(
            dict(
                workers=w,
                batches=len(ms),
                paths_batch=paths,
                steps=steps,
                seconds=wall,
                p50_ms=np.median(ms),
                p95_ms=np.percentile(ms, 95),
                max_ms=max(ms),
                batches_s=len(ms) / wall,
                paths_s=len(ms) * paths / wall,
            )
        )
    for rows, name in [(summary, "benchmark"), (batches, "timings"), (detail, "rounds")]:
        export(pd.DataFrame(rows), out, name)
    print(
        platform.system(),
        platform.machine(),
        os.cpu_count(),
        "logical CPUs",
        platform.python_version(),
    )
    print(pd.DataFrame(summary).round(3).to_string(index=False))


if __name__ == "__main__":
    from pathlib import Path

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--repeats", type=int, default=12)
    ap.add_argument("--paths", type=int, default=4096)
    ap.add_argument("--steps", type=int, default=48)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    benchmark(a.out, a.rounds, a.repeats, a.paths, a.steps)
