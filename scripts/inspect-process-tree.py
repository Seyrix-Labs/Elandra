#!/usr/bin/env python3
"""Inspect a live Elandra/Chromium process family without trusting argv titles."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from collections import defaultdict


PROC = pathlib.Path("/proc")


def read_process(pid: int) -> dict | None:
    base = PROC / str(pid)
    try:
        status = {}
        for line in (base / "status").read_text().splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                status[key] = value.strip()
        raw_argv = (base / "cmdline").read_bytes().split(b"\0")
        argv = [value.decode(errors="replace") for value in raw_argv if value]
        exe = os.readlink(base / "exe")
        stat = (base / "stat").read_text()
        comm = stat[stat.find("(") + 1 : stat.rfind(")")]
        ppid = int(status.get("PPid", "0"))
        pss_kib = private_kib = shared_kib = None
        try:
            rollup = (base / "smaps_rollup").read_text()
            fields = {line.split(":", 1)[0]: int(line.split()[1]) for line in rollup.splitlines() if ":" in line and len(line.split()) > 1 and line.split()[1].isdigit()}
            pss_kib = fields.get("Pss")
            private_kib = fields.get("Private_Clean", 0) + fields.get("Private_Dirty", 0)
            shared_kib = fields.get("Shared_Clean", 0) + fields.get("Shared_Dirty", 0)
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
        ns = {}
        for name in ("pid", "user", "mnt", "net", "ipc", "uts", "cgroup", "time"):
            try:
                ns[name] = os.readlink(base / "ns" / name)
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                pass
        args = " ".join(argv)
        role = "unknown"
        if "--type=renderer" in args:
            role = "renderer"
        elif "--type=gpu-process" in args:
            role = "gpu"
        elif "--type=zygote" in args or "zygote" in comm.lower():
            role = "zygote-or-forked-child (argv title may be stale)"
        elif "--utility-sub-type=network.mojom.NetworkService" in args:
            role = "network-service"
        elif "--utility-sub-type=" in args:
            role = "utility"
        elif "--type=utility" in args:
            role = "utility"
        elif "--type=" not in args:
            role = "browser-or-launcher"
        return {
            "pid": pid,
            "ppid": ppid,
            "comm": comm,
            "exe": exe,
            "argv": argv,
            "role_hint": role,
            "nspid": status.get("NSpid"),
            "uid": status.get("Uid"),
            "gid": status.get("Gid"),
            "no_new_privs": status.get("NoNewPrivs"),
            "seccomp": status.get("Seccomp"),
            "seccomp_filters": status.get("Seccomp_filters"),
            "namespaces": ns,
            "pss_kib": pss_kib,
            "private_kib": private_kib,
            "shared_kib": shared_kib,
        }
    except (FileNotFoundError, PermissionError, ProcessLookupError, ValueError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root_pid", type=int, help="browser process PID while it is still running")
    parser.add_argument("--output", type=pathlib.Path, help="write JSON snapshot to this path")
    args = parser.parse_args()

    processes = {}
    for entry in PROC.iterdir():
        if entry.name.isdigit():
            record = read_process(int(entry.name))
            if record:
                processes[record["pid"]] = record
    children: dict[int, list[int]] = defaultdict(list)
    for pid, record in processes.items():
        children[record["ppid"]].append(pid)
    selected = set()
    todo = [args.root_pid]
    while todo:
        pid = todo.pop()
        if pid in selected or pid not in processes:
            continue
        selected.add(pid)
        todo.extend(children[pid])
    # Chromium can reparent helpers during teardown. Include matching executable
    # and profile descendants, but keep them marked as outside the PPID tree.
    root = processes.get(args.root_pid)
    if root:
        root_exe = root["exe"]
        profile_tokens = [arg for arg in root["argv"] if "user-data-dir=" in arg]
        for pid, record in processes.items():
            if record["exe"] == root_exe and any(token in " ".join(record["argv"]) for token in profile_tokens):
                selected.add(pid)
    result = []
    for pid in sorted(selected):
        record = processes[pid]
        record["in_ppid_tree"] = pid == args.root_pid or record["ppid"] in selected
        result.append(record)
    snapshot = {"root_pid": args.root_pid, "processes": result}
    rendered = json.dumps(snapshot, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    pss = sum(record["pss_kib"] or 0 for record in result)
    roles = defaultdict(int)
    for record in result:
        roles[record["role_hint"]] += 1
    print(f"Included {len(result)} processes; summed PSS={pss} KiB; role hints={dict(roles)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
