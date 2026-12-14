#!/usr/bin/env python3
"""Correlate WebGL renderer, Chromium GPU threads, and NVIDIA accounting."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import signal
import subprocess
import tempfile
import time

from niri_testing import ELANDRA_APP_ID, check_window, testing_environment, testing_workspace

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKLOAD = ROOT / "tests" / "workloads" / "gpu-probe.html"


def windows() -> list[dict]:
    return json.loads(subprocess.check_output(["niri", "msg", "-j", "windows"], text=True))


def inspect(pid: int) -> dict:
    result = subprocess.run(
        ["python3", str(ROOT / "scripts" / "inspect-process-tree.py"), str(pid)],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=pathlib.Path, default=ROOT / "benchmarks" / "phase-0.1-gpu.json")
    parser.add_argument("--settle-seconds", type=float, default=5)
    parser.add_argument("--executable", default="scripts/run-elandra.sh",
                        help="Elandra launcher or a packaged Elandra executable")
    args = parser.parse_args()
    workspace_id = testing_workspace()
    root = pathlib.Path(tempfile.mkdtemp(prefix="elandra-gpu-"))
    env = testing_environment()
    env["XDG_CONFIG_HOME"] = str(root / "config")
    log_path = root / "elandra.log"
    with log_path.open("w") as log:
        process = subprocess.Popen(
            [args.executable, WORKLOAD.as_uri()], cwd=ROOT, env=env,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        window = None
        deadline = time.monotonic() + 30
        try:
            while time.monotonic() < deadline and process.poll() is None:
                window = next((item for item in windows() if item.get("pid") == process.pid), None)
                if window:
                    check_window(window, workspace_id, ELANDRA_APP_ID)
                if window and "webgl2=PASS" in window.get("title", ""):
                    break
                time.sleep(0.1)
            if not window or "webgl2=PASS" not in window.get("title", ""):
                raise RuntimeError(f"GPU workload did not finish; inspect {log_path}")
            time.sleep(args.settle_seconds)
            window = next(item for item in windows() if item["id"] == window["id"])
            snapshot = inspect(process.pid)
            records = []
            for item in snapshot["processes"]:
                base = pathlib.Path("/proc") / str(item["pid"])
                thread_names = []
                graphics_libraries = []
                drm_fds = []
                try:
                    for task in (base / "task").iterdir():
                        try:
                            thread_names.append((task / "comm").read_text().strip())
                        except OSError:
                            pass
                    maps = (base / "maps").read_text().splitlines()
                    graphics_libraries = sorted({
                        line.split()[-1] for line in maps
                        if len(line.split()) > 5 and any(name in line for name in ("libEGL", "libGLX_nvidia", "libnvidia-glcore", "libvulkan"))
                    })
                    for fd in (base / "fd").iterdir():
                        try:
                            target = os.readlink(fd)
                            if target.startswith("/dev/dri/"):
                                drm_fds.append(target)
                        except OSError:
                            pass
                except (FileNotFoundError, PermissionError, ProcessLookupError):
                    pass
                unique_threads = sorted(set(thread_names))
                role_signatures = []
                if any("VizCompositor" in name and "GpuWatchdog" in unique_threads for name in unique_threads):
                    role_signatures.append("GPU process (VizCompositor + GpuWatchdog threads)")
                records.append({
                    "pid": item["pid"],
                    "ppid": item["ppid"],
                    "executable": pathlib.Path(item["exe"]).name,
                    "argv_type_hints": [arg for arg in item["argv"] if arg.startswith("--type=") or arg.startswith("--utility-sub-type=")],
                    "security_switches": [arg for arg in item["argv"] if any(flag in arg for flag in ("--no-sandbox", "--disable-gpu-sandbox", "--ignore-certificate-errors", "--remote-debugging"))],
                    "role_hint": item["role_hint"],
                    "nspid": item["nspid"],
                    "no_new_privs": item["no_new_privs"],
                    "seccomp": item["seccomp"],
                    "seccomp_filters": item["seccomp_filters"],
                    "pss_kib": item["pss_kib"],
                    "private_kib": item["private_kib"],
                    "shared_kib": item["shared_kib"],
                    "role_signatures": role_signatures,
                    "thread_names": unique_threads,
                    "graphics_libraries": graphics_libraries,
                    "drm_device_fds": sorted(set(drm_fds)),
                })

            pids = {item["pid"] for item in records}
            nvidia_rows = []
            nvidia_result = subprocess.run(
                ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                check=True, capture_output=True, text=True,
            )
            for line in nvidia_result.stdout.splitlines():
                fields = [field.strip() for field in line.split(",")]
                if fields and fields[0].isdigit() and int(fields[0]) in pids:
                    nvidia_rows.append({"pid": int(fields[0]), "process": fields[1], "memory": fields[2]})

            title = window["title"]
            match = re.fullmatch(
                r"2d=(PASS|FAIL) \| webgl=(PASS|FAIL):(.+?) \| webgl2=(PASS|FAIL):(.+) - Chromium",
                title,
            )
            logs = log_path.read_text(errors="replace")
            gpu_processes = [item for item in records if item["role_signatures"]]
            result = {
                "cef_version": "158.0.7",
                "chromium_version": "158.0.8127.108",
                "gpu": "NVIDIA GeForce RTX 5070 Ti",
                "driver": "620.85.02",
                "protocol": "Wayland",
                "workload": "tests/workloads/gpu-probe.html",
                "window_title": title,
                "canvas_2d_pass": bool(match and match.group(1) == "PASS"),
                "webgl_pass": bool(match and match.group(2) == "PASS"),
                "webgl_renderer": match.group(3) if match else None,
                "webgl2_pass": bool(match and match.group(4) == "PASS"),
                "webgl2_renderer": match.group(5) if match else None,
                "process_tree_pss_kib": sum(item.get("pss_kib") or 0 for item in records),
                "nvidia_process_accounting": nvidia_rows,
                "gpu_thread_signature_processes": gpu_processes,
                "processes": records,
                "wayland_vulkan_warning": "not compatible with Vulkan" in logs,
                "gpu_sandbox_disabled_switch_present": any("--disable-gpu-sandbox" in item["security_switches"] for item in records),
                "limitations": [
                    "WebGL renderer and NVIDIA process accounting demonstrate hardware WebGL; they do not prove every compositor path is accelerated",
                    "video playback and hardware video decode are not measured",
                    "no distinct --type=gpu-process argv survived; the role is identified by VizCompositor/GpuWatchdog threads, DRM fds, and NVIDIA accounting",
                    "Wayland Ozone reports Vulkan incompatibility while ANGLE uses NVIDIA OpenGL ES 3.2 successfully",
                ],
            }
            ok = result["canvas_2d_pass"] and result["webgl_pass"] and result["webgl2_pass"] and gpu_processes and nvidia_rows
            result["passed"] = bool(ok)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n")
            subprocess.run(["niri", "msg", "action", "close-window", "--id", str(window["id"])], check=True, capture_output=True)
            process.wait(timeout=15)
            print(f"title={title}; NVIDIA rows={nvidia_rows}; PSS={result['process_tree_pss_kib']} KiB; passed={result['passed']}")
            print(f"Wrote {args.output}")
            return 0 if result["passed"] and process.returncode == 0 else 1
        except BaseException:
            if window:
                subprocess.run(["niri", "msg", "action", "close-window", "--id", str(window["id"])], check=False, capture_output=True)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
            raise


if __name__ == "__main__":
    raise SystemExit(main())
