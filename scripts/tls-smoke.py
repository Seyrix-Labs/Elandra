#!/usr/bin/env python3
"""Check Chromium's visible TLS interstitials without certificate-bypass flags."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import tempfile
import time

from niri_testing import ELANDRA_APP_ID, check_window, testing_environment, testing_workspace

ROOT = pathlib.Path(__file__).resolve().parents[1]
CASES = [
    ("expired", "https://expired.badssl.com/", "Privacy error - Chromium", True),
    ("self-signed", "https://self-signed.badssl.com/", "Privacy error - Chromium", True),
    ("hostname-mismatch", "https://wrong.host.badssl.com/", "Privacy error - Chromium", True),
    ("valid", "https://example.com/", "Example Domain - Chromium", False),
]


def find_window(pid: int) -> dict | None:
    output = subprocess.check_output(["niri", "msg", "-j", "windows"], text=True)
    return next((item for item in json.loads(output) if item.get("pid") == pid), None)


def remaining_profile_process(profile: str) -> bool:
    for entry in pathlib.Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if profile in (entry / "cmdline").read_bytes().decode(errors="replace"):
                    return True
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                pass
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=pathlib.Path, default=ROOT / "benchmarks" / "phase-0.1-tls.json")
    parser.add_argument("--settle-seconds", type=float, default=4)
    parser.add_argument("--executable", default="scripts/run-elandra.sh",
                        help="Elandra launcher or a packaged Elandra executable")
    args = parser.parse_args()
    workspace_id = testing_workspace()
    temp_root = pathlib.Path(tempfile.mkdtemp(prefix="elandra-tls-"))
    records = []
    for name, url, expected_title, invalid in CASES:
        case_root = temp_root / name
        config = case_root / "config"
        case_root.mkdir(parents=True)
        env = testing_environment()
        env["XDG_CONFIG_HOME"] = str(config)
        log_path = case_root / "elandra.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [args.executable, url], cwd=ROOT, env=env,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            window = None
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and process.poll() is None:
                window = find_window(process.pid)
                if window:
                    break
                time.sleep(0.1)
            if not window:
                raise RuntimeError(f"niri did not map a window for {name}; inspect {log_path}")
            try:
                check_window(window, workspace_id, ELANDRA_APP_ID)
            except RuntimeError:
                process.terminate()
                process.wait(timeout=15)
                raise
            time.sleep(args.settle_seconds)
            window = find_window(process.pid) or window
            title = window["title"]
            subprocess.run(
                ["niri", "msg", "action", "close-window", "--id", str(window["id"])],
                check=True, capture_output=True, text=True,
            )
            process.wait(timeout=15)
        log_text = log_path.read_text(errors="replace")
        net_errors = [int(match) for match in re.findall(r"net_error (-\d+)", log_text)]
        profile = str(config / "elandra" / "profile")
        until = time.monotonic() + 5
        while remaining_profile_process(profile) and time.monotonic() < until:
            time.sleep(0.05)
        record = {
            "case": name,
            "url": url,
            "expected_title": expected_title,
            "observed_title": title,
            "expected_invalid_certificate": invalid,
            "tls_net_errors": net_errors,
            "exit_code": process.returncode,
            "profile_processes_remaining": remaining_profile_process(profile),
            "passed": title == expected_title and process.returncode == 0 and not remaining_profile_process(profile),
        }
        records.append(record)
        print(f"{name}: title={title!r}, TLS errors={net_errors}, passed={record['passed']}", flush=True)

    result = {
        "cef_version": "158.0.7",
        "chromium_version": "158.0.8127.108",
        "profile_policy": "one fresh temporary XDG_CONFIG_HOME per URL",
        "certificate_bypass_flags": [],
        "cases": records,
        "passed": all(record["passed"] for record in records),
        "limitations": [
            "uses the visible Chromium title and CEF net error logs, not an internal certificate callback",
            "depends on live badssl.com and example.com DNS/network/certificates",
            "a passing TLS interstitial proves rejection, not the full certificate policy surface",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {args.output}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
