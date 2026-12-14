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
        stat_end = stat.rfind(")")
        comm = stat[stat.find("(") + 1 : stat_end]
        stat_fields = stat[stat_end + 2 :].split()
        start_time_ticks = int(stat_fields[19])
        ppid = int(status.get("PPid", "0"))
        pss_kib = private_kib = private_dirty_kib = shared_kib = None
        anonymous_kib = anon_hugepages_kib = None
        try:
            rollup = (base / "smaps_rollup").read_text()
            fields = {line.split(":", 1)[0]: int(line.split()[1]) for line in rollup.splitlines() if ":" in line and len(line.split()) > 1 and line.split()[1].isdigit()}
            pss_kib = fields.get("Pss")
            private_kib = fields.get("Private_Clean", 0) + fields.get("Private_Dirty", 0)
            private_dirty_kib = fields.get("Private_Dirty", 0)
            shared_kib = fields.get("Shared_Clean", 0) + fields.get("Shared_Dirty", 0)
            anonymous_kib = fields.get("Anonymous")
            anon_hugepages_kib = fields.get("AnonHugePages")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
        ns = {}
        for name in ("pid", "user", "mnt", "net", "ipc", "uts", "cgroup", "time"):
            try:
                ns[name] = os.readlink(base / "ns" / name)
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                pass
        thread_names = []
        try:
            for task in (base / "task").iterdir():
                try:
                    thread_names.append((task / "comm").read_text().strip())
                except (FileNotFoundError, PermissionError, ProcessLookupError):
                    pass
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
        render_node_fds = []
        try:
            for fd in (base / "fd").iterdir():
                try:
                    target = os.readlink(fd)
                    if target.startswith("/dev/dri/renderD"):
                        render_node_fds.append(target)
                except (FileNotFoundError, PermissionError, ProcessLookupError):
                    pass
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
        id_maps = {}
        for name in ("uid_map", "gid_map"):
            try:
                id_maps[name] = (base / name).read_text().strip().splitlines()
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                id_maps[name] = None
        args = " ".join(argv)
        role = "unknown"
        role_evidence = []
        if "--type=renderer" in args:
            role = "renderer"
            role_evidence.append("command_line_type")
        elif "--type=gpu-process" in args:
            role = "gpu"
            role_evidence.append("command_line_type")
        elif {
            "GpuWatchdog",
            "VizCompositorTh",
        }.issubset(thread_names) and render_node_fds:
            role = "gpu (thread and render-node evidence)"
            role_evidence = ["GpuWatchdog", "VizCompositorTh", "render_node_fd"]
        elif {"Compositor", "ThreadPoolSingl"}.issubset(thread_names):
            role = "renderer-candidate (thread evidence)"
            role_evidence = ["Compositor", "ThreadPoolSingl", "argv_may_be_stale"]
        elif "--type=zygote" in args or "zygote" in comm.lower():
            role = "zygote-or-forked-child (argv title may be stale)"
            role_evidence.append("ambiguous_zygote_command_line_or_comm")
        elif "--utility-sub-type=network.mojom.NetworkService" in args:
            role = "network-service"
            role_evidence.append("network_service_command_line")
        elif "--utility-sub-type=" in args:
            role = "utility"
            role_evidence.append("utility_command_line")
        elif "--type=utility" in args:
            role = "utility"
            role_evidence.append("utility_command_line")
        elif "--type=" not in args:
            executable_name = pathlib.Path(exe).name.lower()
            if executable_name in {"chrome", "chromium", "elandra"}:
                role = "browser-or-launcher"
                role_evidence.append("browser_executable_without_child_type_switch")
            else:
                role = "external-helper"
                role_evidence.append("non_browser_executable_without_child_type_switch")
        return {
            "pid": pid,
            "ppid": ppid,
            "comm": comm,
            "exe": exe,
            "argv": argv,
            "role_hint": role,
            "role_evidence": role_evidence,
            "thread_names": thread_names,
            "render_node_fds": render_node_fds,
            "nspid": status.get("NSpid"),
            "uid": status.get("Uid"),
            "gid": status.get("Gid"),
            "cap_inh": status.get("CapInh"),
            "cap_prm": status.get("CapPrm"),
            "cap_eff": status.get("CapEff"),
            "cap_bnd": status.get("CapBnd"),
            "cap_amb": status.get("CapAmb"),
            "uid_map": id_maps["uid_map"],
            "gid_map": id_maps["gid_map"],
            "no_new_privs": status.get("NoNewPrivs"),
            "seccomp": status.get("Seccomp"),
            "seccomp_filters": status.get("Seccomp_filters"),
            "namespaces": ns,
            "start_time_ticks": start_time_ticks,
            "pss_kib": pss_kib,
            "private_kib": private_kib,
            "private_dirty_kib": private_dirty_kib,
            "shared_kib": shared_kib,
            "anonymous_kib": anonymous_kib,
            "anon_hugepages_kib": anon_hugepages_kib,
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
        if pid == args.root_pid:
            record["role_hint"] = "browser-or-launcher"
            record["role_evidence"] = ["requested_root_pid"]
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
