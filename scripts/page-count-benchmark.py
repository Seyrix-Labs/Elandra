#!/usr/bin/env python3
"""Compare Elandra and Chrome on deterministic 1/5/10-page workloads."""

from __future__ import annotations

import argparse
import http.server
import ipaddress
import json
import os
import pathlib
import shutil
import socketserver
import statistics
import sys
import subprocess
import tempfile
import threading
import time

from niri_testing import CHROME_APP_ID, ELANDRA_APP_ID, check_window, testing_environment, testing_workspace

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSPECTOR = ROOT / "scripts" / "inspect-process-tree.py"
WORKLOAD_DIR = ROOT / "tests" / "workloads"


class WorkloadHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, directory=str(WORKLOAD_DIR), **kwargs)

    def log_message(self, _format: str, *_args: object) -> None:
        pass

    def log_error(self, _format: str, *_args: object) -> None:
        pass

    def do_GET(self) -> None:
        if not ipaddress.ip_address(self.client_address[0]).is_loopback:
            self.send_error(403)
            return
        super().do_GET()


class WorkloadServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, _request: object, _client_address: object) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(_request, _client_address)


def windows() -> list[dict]:
    return json.loads(subprocess.check_output(["niri", "msg", "-j", "windows"], text=True))


def inspect(pid: int) -> dict:
    result = subprocess.run(
        ["python3", str(INSPECTOR), str(pid)], check=True, capture_output=True, text=True
    )
    return json.loads(result.stdout)


def find_window(pid: int) -> dict | None:
    return next((item for item in windows() if item.get("pid") == pid), None)


def wait_window(pid: int, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window = find_window(pid)
        if window:
            return window
        time.sleep(0.05)
    raise TimeoutError(f"niri did not map a window for PID {pid} within {timeout}s")


def wait_title(window_id: int, expected: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    last_title = "<window disappeared>"
    while time.monotonic() < deadline:
        window = next((item for item in windows() if item.get("id") == window_id), None)
        if window:
            last_title = window.get("title", "")
            if expected in last_title:
                return window
        time.sleep(0.05)
    raise TimeoutError(f"window {window_id} title {last_title!r} did not contain {expected!r}")


def profile_processes_remain(profile_root: pathlib.Path) -> bool:
    token = str(profile_root)
    for entry in pathlib.Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if token in (entry / "cmdline").read_bytes().decode(errors="replace"):
                return True
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return False


def close_window(window_id: int | None) -> None:
    if window_id is not None:
        subprocess.run(
            ["niri", "msg", "action", "close-window", "--id", str(window_id)],
            check=False,
            capture_output=True,
            text=True,
        )


def summarize_records(records: list[dict]) -> dict:
    pss = [record["process_tree_pss_kib"] for record in records]
    ready = [record["seconds_to_page_ready"] for record in records]
    mapped = [record["seconds_to_window"] for record in records]
    p90_index = max(0, int(len(records) * 0.9 + 0.5) - 1)
    roles: dict[str, dict[str, list[int]]] = {}
    for record in records:
        for role, values in record["by_role_hint"].items():
            bucket = roles.setdefault(role, {"processes": [], "pss_kib": [], "private_dirty_kib": [], "shared_kib": [], "anonymous_kib": []})
            for key in bucket:
                bucket[key].append(values.get(key, 0))
    return {
        "runs": len(records),
        "window_mapping_median_seconds": statistics.median(mapped),
        "window_mapping_p90_seconds": sorted(mapped)[p90_index],
        "page_ready_median_seconds": statistics.median(ready),
        "page_ready_p90_seconds": sorted(ready)[p90_index],
        "process_tree_pss_median_kib": statistics.median(pss),
        "process_tree_pss_p90_kib": sorted(pss)[max(0, int(len(pss) * 0.9 + 0.5) - 1)],
        "by_role_hint_median": {
            role: {key: statistics.median(samples) for key, samples in fields.items()}
            for role, fields in roles.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--settle-seconds", type=float, default=2)
    parser.add_argument("--ready-timeout", type=float, default=30)
    parser.add_argument("--output", type=pathlib.Path, default=ROOT / "benchmarks" / "phase-0.2-page-count.json")
    parser.add_argument("--chrome", default="google-chrome-stable")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least one")
    if not os.environ.get("WAYLAND_DISPLAY"):
        parser.error("this benchmark needs a live Wayland session")

    workspace_id = testing_workspace()
    with WorkloadServer(("0.0.0.0", 0), WorkloadHandler) as server:
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        temp_root = pathlib.Path(tempfile.mkdtemp(prefix="elandra-page-count-"))
        profile_temp_root = temp_root / "profiles"
        log_root = temp_root / "logs"
        log_root.mkdir()
        records: dict[str, dict[str, list[dict]]] = {"elandra": {}, "chrome": {}}
        commands = {
            "elandra": ["scripts/run-elandra.sh"],
            "chrome": [
                args.chrome,
                "--no-first-run",
                "--no-default-browser-check",
                "--ozone-platform=wayland",
                f"--class={CHROME_APP_ID}",
                "--user-data-dir={profile}/chrome",
            ],
        }
        try:
            for browser, template in commands.items():
                for page_count in (1, 5, 10):
                    case_records = records[browser].setdefault(str(page_count), [])
                    for run in range(1, args.runs + 1):
                        profile_root = profile_temp_root / browser / f"pages-{page_count}" / f"run-{run}"
                        profile_root.mkdir(parents=True)
                        profile = str(profile_root)
                        command = [argument.replace("{profile}", profile) for argument in template]
                        url = f"http://127.0.0.1:{port}/page-count-root.html?pages={page_count}"
                        if browser == "elandra":
                            command.append(url)
                        else:
                            command.append(url)
                        env = testing_environment()
                        env["XDG_CONFIG_HOME"] = str(profile_root / "config")
                        log_path = log_root / f"{browser}-pages-{page_count}-run-{run}.log"
                        with log_path.open("w") as log:
                            start = time.perf_counter()
                            process = subprocess.Popen(
                                command,
                                cwd=ROOT,
                                env=env,
                                stdout=log,
                                stderr=subprocess.STDOUT,
                                start_new_session=True,
                            )
                            window = None
                            try:
                                window = wait_window(process.pid, args.ready_timeout)
                                check_window(window, workspace_id, CHROME_APP_ID if browser == "chrome" else ELANDRA_APP_ID)
                                seconds_to_window = time.perf_counter() - start
                                title_marker = f"phase02-pages-{page_count}-loaded={page_count}/{page_count}"
                                window = wait_title(window["id"], title_marker, args.ready_timeout)
                                seconds_to_ready = time.perf_counter() - start
                                time.sleep(args.settle_seconds)
                                snapshot = inspect(process.pid)
                                grouped: dict[str, dict[str, int]] = {}
                                for item in snapshot["processes"]:
                                    role = item["role_hint"]
                                    group = grouped.setdefault(role, {"processes": 0, "pss_kib": 0, "private_dirty_kib": 0, "shared_kib": 0, "anonymous_kib": 0})
                                    group["processes"] += 1
                                    for field in ("pss_kib", "private_dirty_kib", "shared_kib", "anonymous_kib"):
                                        group[field] += item.get(field) or 0
                                case_records.append({
                                    "run": run,
                                    "command": command,
                                    "url": url,
                                    "seconds_to_window": round(seconds_to_window, 6),
                                    "seconds_to_page_ready": round(seconds_to_ready, 6),
                                    "settle_seconds_after_page_ready": args.settle_seconds,
                                    "process_tree_pss_kib": sum(item.get("pss_kib") or 0 for item in snapshot["processes"]),
                                    "by_role_hint": grouped,
                                    "processes": snapshot["processes"],
                                    "window_title": window["title"],
                                    "exit_code": None,
                                    "orphan_processes_detected": None,
                                })
                                print(f"{browser} {page_count}p run {run}/{args.runs}: ready {seconds_to_ready:.3f}s, PSS {case_records[-1]['process_tree_pss_kib']} KiB", flush=True)
                            except BaseException:
                                close_window(window.get("id") if window else None)
                                try:
                                    process.wait(timeout=15)
                                except subprocess.TimeoutExpired:
                                    process.terminate()
                                    process.wait(timeout=5)
                                raise
                            close_window(window["id"] if window else None)
                            process.wait(timeout=15)
                            leftovers = profile_processes_remain(profile_root)
                            case_records[-1]["exit_code"] = process.returncode
                            case_records[-1]["orphan_processes_detected"] = leftovers
                            if process.returncode != 0 or leftovers:
                                raise RuntimeError(f"{browser} run did not shut down cleanly; see {log_path}")
        finally:
            server.shutdown()
            shutil.rmtree(profile_temp_root, ignore_errors=True)
            print(f"Browser logs retained at {log_root}", file=sys.stderr)

    result = {
        "host_kernel": pathlib.Path("/proc/sys/kernel/osrelease").read_text().strip(),
        "protocol": "Wayland",
        "compositor": "niri",
        "gpu": subprocess.check_output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], text=True).strip(),
        "gpu_driver": subprocess.check_output(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"], text=True).strip(),
        "cef_version": "158.0.7",
        "chromium_version": "158.0.8127.108",
        "chrome_version": subprocess.check_output([args.chrome, "--version"], text=True).strip(),
        "runs_per_browser_per_workload": args.runs,
        "profile_policy": "fresh temporary profile for every run; profile removed after clean shutdown",
        "workload": "one top-level local page plus zero/four/nine cross-origin loopback iframe documents, each with 400 DOM cells",
        "settle_seconds_after_page_ready": args.settle_seconds,
        "records": records,
        "summary": {
            browser: {count: summarize_records(samples) for count, samples in workloads.items()}
            for browser, workloads in records.items()
        },
        "limitations": [
            "window mapping is the first visible top-level window, not first paint",
            "page readiness is the root document title after all cross-origin iframes load",
            "renderer process role hints remain ambiguous for forked zygote children",
            "Chrome production UI and Elandra's minimal CEF window differ",
            "GPU VRAM, CPU idle, JS speed, scrolling latency, and memory reclamation are not measured",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
