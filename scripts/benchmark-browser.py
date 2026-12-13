#!/usr/bin/env python3
"""Collect process-tree PSS samples for a manually exercised browser session.

This helper does not claim first-paint timing or frame latency. Those require
browser instrumentation and display-capture tools, which are not yet present.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import statistics
import subprocess
import time


def children(pid: int) -> set[int]:
    result = {pid}
    todo = [pid]
    while todo:
        current = todo.pop()
        try:
            tasks = pathlib.Path(f"/proc/{current}/task").iterdir()
        except (FileNotFoundError, PermissionError):
            continue
        for task in tasks:
            try:
                raw = pathlib.Path(task, "children").read_text()
            except (FileNotFoundError, PermissionError):
                continue
            for child in map(int, raw.split()):
                if child not in result:
                    result.add(child)
                    todo.append(child)
    return result


def pss_kib(pids: set[int]) -> int:
    total = 0
    for pid in pids:
        try:
            for line in pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1])
                    break
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
    return total


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--warmup-seconds", type=float, default=3)
    parser.add_argument("--sample-seconds", type=float, default=20)
    parser.add_argument("--output", type=pathlib.Path, default=pathlib.Path("benchmark.json"))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("provide the browser command after --")

    records = []
    for index in range(args.runs):
        start = time.perf_counter()
        child = subprocess.Popen(command, env=os.environ.copy())
        spawn_seconds = time.perf_counter() - start
        print(f"Run {index + 1}/{args.runs}: spawned in {spawn_seconds:.3f}s. Exercise the page; close the window to continue.", flush=True)
        time.sleep(args.warmup_seconds)
        if child.poll() is not None:
            raise subprocess.CalledProcessError(child.returncode or 1, command)
        pss_samples = []
        deadline = time.monotonic() + args.sample_seconds
        while child.poll() is None and time.monotonic() < deadline:
            pss_samples.append(pss_kib(children(child.pid)))
            time.sleep(1)
        if child.poll() is None:
            input("Sampling window ended. Close the browser window, then press Enter here: ")
        child.wait()
        shutdown_seconds = time.perf_counter() - start
        values = [value for value in pss_samples if value > 0]
        if child.returncode != 0 or not values:
            raise subprocess.CalledProcessError(child.returncode or 1, command)
        records.append({
            "run": index + 1,
            "process_spawn_seconds_only": spawn_seconds,
            "total_session_seconds_including_manual_close": shutdown_seconds,
            "warmup_seconds_excluded_from_pss": args.warmup_seconds,
            "process_tree_pss_kib_median": statistics.median(values) if values else None,
            "process_tree_pss_kib_max": max(values) if values else None,
            "pss_samples_kib": values,
        })

    args.output.write_text(json.dumps({
        "command": command,
        "sample_seconds": args.sample_seconds,
        "warmup_seconds": args.warmup_seconds,
        "records": records,
        "limitations": ["spawn time is not first visible window", "manual workload", "GPU memory and frame latency not measured"],
    }, indent=2) + "\n")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
