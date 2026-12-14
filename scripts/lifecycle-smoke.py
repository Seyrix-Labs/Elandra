#!/usr/bin/env python3
"""Measure clean-profile native-window startup and graceful close under niri."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import signal
import statistics
import subprocess
import sys
import tempfile
import time

from niri_testing import CHROME_APP_ID, ELANDRA_APP_ID, check_window, testing_environment, testing_workspace

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSPECTOR = ROOT / "scripts" / "inspect-process-tree.py"


def windows() -> list[dict]:
    result = subprocess.run(
        ["niri", "msg", "-j", "windows"],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def wait_window(pid: int, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for window in windows():
            if window.get("pid") == pid:
                return window
        time.sleep(0.05)
    raise TimeoutError(f"niri did not map a window for process {pid} within {timeout}s")


def pss_snapshot(pid: int) -> dict:
    result = subprocess.run(
        [sys.executable, str(INSPECTOR), str(pid)],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    groups: dict[str, dict[str, int]] = {}
    for process in data["processes"]:
        role = process["role_hint"]
        group = groups.setdefault(role, {
            "processes": 0,
            "pss_kib": 0,
            "private_kib": 0,
            "private_dirty_kib": 0,
            "shared_kib": 0,
            "anonymous_kib": 0,
        })
        group["processes"] += 1
        for field in ("pss_kib", "private_kib", "private_dirty_kib", "shared_kib", "anonymous_kib"):
            group[field] += process.get(field) or 0
    return {
        "process_count": len(data["processes"]),
        "process_tree_pss_kib": sum(group["pss_kib"] for group in groups.values()),
        "by_role_hint": groups,
        "processes": data["processes"],
    }


def profile_processes_remain(profile: str) -> bool:
    for entry in pathlib.Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().decode(errors="replace")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if profile in argv:
            return True
    return False


def cleanup_window(window_id: int | None) -> None:
    if window_id is not None:
        subprocess.run(
            ["niri", "msg", "action", "close-window", "--id", str(window_id)],
            check=False,
            capture_output=True,
            text=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--startup-timeout", type=float, default=30)
    parser.add_argument("--shutdown-timeout", type=float, default=15)
    parser.add_argument("--settle-seconds", type=float, default=1)
    parser.add_argument("--output", type=pathlib.Path, default=ROOT / "benchmarks" / "phase-0.1-lifecycle.json")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        command = ["scripts/run-elandra.sh", "about:blank"]
    if args.runs < 1:
        parser.error("--runs must be at least one")
    if sys.platform != "linux" or not os.environ.get("WAYLAND_DISPLAY"):
        parser.error("this smoke runner needs a live Linux Wayland session")

    workspace_id = testing_workspace()
    expected_app_id = CHROME_APP_ID if f"--class={CHROME_APP_ID}" in command else ELANDRA_APP_ID
    temp_root = pathlib.Path(tempfile.mkdtemp(prefix="elandra-lifecycle-"))
    records = []
    for index in range(args.runs):
        profile_root = temp_root / f"run-{index + 1}"
        env = testing_environment()
        env["XDG_CONFIG_HOME"] = str(profile_root / "config")
        profile_token = str(profile_root / "config" / "elandra" / "profile")
        launch_command = []
        for argument in command:
            if "{profile}" in argument:
                resolved = argument.replace("{profile}", str(profile_root))
                profile_token = resolved.split("=", 1)[-1] if "=" in resolved else resolved
                launch_command.append(resolved)
            else:
                launch_command.append(argument)
        log_path = profile_root / "elandra.log"
        profile_root.mkdir(parents=True)
        start = time.perf_counter()
        with log_path.open("w") as log:
            process = subprocess.Popen(launch_command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            window = None
            try:
                window = wait_window(process.pid, args.startup_timeout)
                check_window(window, workspace_id, expected_app_id)
                window_seconds = time.perf_counter() - start
                time.sleep(args.settle_seconds)
                memory = pss_snapshot(process.pid)
                close_start = time.perf_counter()
                cleanup_window(window["id"])
                process.wait(timeout=args.shutdown_timeout)
                close_seconds = time.perf_counter() - close_start
                deadline = time.monotonic() + args.shutdown_timeout
                while profile_processes_remain(profile_token) and time.monotonic() < deadline:
                    time.sleep(0.05)
                leftovers = profile_processes_remain(profile_token)
                records.append({
                    "run": index + 1,
                    "seconds_to_niri_window": round(window_seconds, 6),
                    "seconds_from_window_close_to_exit": round(close_seconds, 6),
                    "pss_sample_seconds_after_window": args.settle_seconds,
                    **memory,
                    "exit_code": process.returncode,
                    "orphan_processes_detected": leftovers,
                })
                print(f"Run {index + 1}/{args.runs}: window {window_seconds:.3f}s, close {close_seconds:.3f}s, PSS {memory['process_tree_pss_kib']} KiB, orphans {leftovers}", flush=True)
                if process.returncode != 0 or leftovers:
                    raise RuntimeError(f"run {index + 1} did not shut down cleanly; see {log_path}")
            except BaseException:
                cleanup_window(window.get("id") if window else None)
                try:
                    process.wait(timeout=args.shutdown_timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                raise

    starts = [record["seconds_to_niri_window"] for record in records]
    memory_samples = [record["process_tree_pss_kib"] for record in records]
    summary = {
        "host_kernel": pathlib.Path("/proc/sys/kernel/osrelease").read_text().strip(),
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "wayland_display": bool(os.environ.get("WAYLAND_DISPLAY")),
        "compositor": "niri",
                "command": command,
        "profile_policy": "one new temporary XDG_CONFIG_HOME per run",
        "settle_seconds_before_pss": args.settle_seconds,
        "records": records,
        "summary": {
            "run_count": len(records),
            "window_startup_median_seconds": statistics.median(starts),
            "window_startup_p90_seconds": sorted(starts)[max(0, int(len(starts) * 0.9 + 0.5) - 1)],
            "process_tree_pss_median_kib": statistics.median(memory_samples),
            "process_tree_pss_p90_kib": sorted(memory_samples)[max(0, int(len(memory_samples) * 0.9 + 0.5) - 1)],
            "orphan_runs": sum(record["orphan_processes_detected"] for record in records),
        },
        "limitations": [
            "niri window mapping is first visible native window, not first rendered page",
            "fresh temporary profile per run; warm-start behavior is not measured",
            "PSS is sampled once after the configured settle interval",
            "role totals use command-line hints and retain an ambiguous zygote/forked-child bucket",
            "GPU memory, JavaScript, video decode, scrolling, and frame latency are not measured",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
