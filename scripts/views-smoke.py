#!/usr/bin/env python3
"""Exercise the Views shell in a private Niri session over Xvfb."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import pathlib
import re
import select
import signal
import subprocess
import tempfile
import time
from contextlib import ExitStack

from niri_testing import ELANDRA_APP_ID, check_window, testing_environment, testing_workspace


ROOT = pathlib.Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests/workloads/phase-0.2-interaction-probe.html"
NIRI_CONFIG = r'''
hotkey-overlay { skip-at-startup; }
prefer-no-csd
layout {
    gaps 0
    default-column-width { proportion 1.0; }
    focus-ring { off; }
}
workspace "testing" {}
window-rule {
    match app-id=r#"^org\.elandra\.testing$"#
    open-on-workspace "testing"
    open-focused false
}
'''


def wait_for(read, description):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = read()
        if result is not None:
            return result
        time.sleep(0.05)
    raise TimeoutError(description)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(5)


def niri_action(*arguments):
    subprocess.run(["niri", "msg", "action", *arguments], check=True)


def window_for(pid):
    windows = json.loads(subprocess.check_output(["niri", "msg", "-j", "windows"], text=True))
    return next((window for window in windows if window["pid"] == pid), None)


def press(*arguments):
    subprocess.run(["wtype", *arguments], check=True)
    time.sleep(0.15)


def paste(text):
    subprocess.run(["wl-copy", text], check=True)
    press("-M", "ctrl", "-k", "v", "-m", "ctrl")


class Mouse:
    def __init__(self):
        self.xlib = ctypes.CDLL("libX11.so.6")
        self.xtest = ctypes.CDLL("libXtst.so.6")
        self.xlib.XOpenDisplay.restype = ctypes.c_void_p
        self.display = ctypes.c_void_p(self.xlib.XOpenDisplay(None))
        if not self.display:
            raise RuntimeError("could not open the private Xvfb display")

    def close(self):
        self.xlib.XCloseDisplay(self.display)

    def move(self, x, y):
        self.xtest.XTestFakeMotionEvent(self.display, 0, x, y, 0)
        self.xlib.XSync(self.display, 0)
        time.sleep(0.15)

    def button(self, button):
        self.xtest.XTestFakeButtonEvent(self.display, button, 1, 0)
        self.xtest.XTestFakeButtonEvent(self.display, button, 0, 0)
        self.xlib.XSync(self.display, 0)
        time.sleep(0.15)

    def click(self, x, y):
        self.move(x, y)
        self.button(1)


def renderer_loss(process, log_path):
    inspect = subprocess.check_output(
        ["python3", str(ROOT / "scripts/inspect-process-tree.py"), str(process.pid)],
        stderr=subprocess.DEVNULL,
    )
    for child in json.loads(inspect)["processes"]:
        if not (child["role_hint"].startswith("renderer") and child["seccomp"] == "2"
                and child["no_new_privs"] == "1" and int(child["cap_eff"], 16) == 0):
            continue
        try:
            pidfd = os.pidfd_open(child["pid"])
        except ProcessLookupError:
            continue
        try:
            signal.pidfd_send_signal(pidfd, signal.SIGKILL)
        finally:
            os.close(pidfd)
        time.sleep(0.5)
        match = re.search(r"event=renderer_terminated[^\n]+", log_path.read_text())
        if match:
            return {"pid": child["pid"], "callback": match.group()}
    raise RuntimeError("no renderer termination callback")


def exercise(process, window_id, second_page, mouse, output, log_path):
    observed = []

    def expect(marker):
        def matched():
            window = window_for(process.pid)
            return window["title"] if window and marker in window.get("title", "") else None
        observed.append(wait_for(matched, f"browser window never reported {marker!r}"))

    def navigate(path):
        press("-M", "ctrl", "-k", "l", "-m", "ctrl")
        paste(path.as_uri())
        press("-k", "Return")

    niri_action("focus-window", "--id", window_id)
    wait_for(lambda: (window_for(process.pid) or {}).get("title") or None, "missing probe title")
    mouse.click(300, 150)
    expect("focus:w=1280:h=")
    niri_action("screenshot-window", "--path", str(output / "shell.png"))
    navigate(second_page)
    expect("views-second")
    mouse.click(20, 18)
    expect("focus:w=")
    mouse.click(82, 18)
    expect("views-second")
    second_page.write_text("<title>views-reloaded</title>")
    mouse.click(150, 18)
    expect("views-reloaded")
    mouse.click(20, 18)
    expect("focus:w=")
    mouse.click(480, 150)
    expect("click:w=")
    mouse.move(300, 300)
    mouse.button(5)
    expect("scroll-")
    niri_action("set-window-width", "--id", window_id, "75%")
    expect("resize:w=960:")
    mouse.click(300, 150)
    press("-M", "ctrl", "-k", "a", "-m", "ctrl")
    paste("ELANDRA_CLIPBOARD")
    expect("input-ELANDRA_CLIPBOARD")
    press("-M", "ctrl", "-k", "a", "-k", "c", "-m", "ctrl")
    copied = subprocess.check_output(["wl-paste", "--no-newline"], text=True)
    if copied != "ELANDRA_CLIPBOARD":
        raise RuntimeError("page-to-Wayland clipboard copy failed")
    navigate(second_page)
    expect("views-reloaded")
    second_page.write_text("<title>views-recovered</title>")
    crash = renderer_loss(process, log_path)
    expect("Page renderer stopped")
    mouse.click(150, 18)
    expect("views-recovered")
    navigate(PROBE)
    expect("focus:w=")
    outputs = json.loads(subprocess.check_output(["niri", "msg", "-j", "outputs"], text=True))
    subprocess.run(["niri", "msg", "output", next(iter(outputs)), "scale", "1.25"], check=True)
    expect("dpr=1.25")
    return {"titles": observed, "renderer_loss": crash, "clipboard_round_trip": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=pathlib.Path, default=ROOT / "scripts/run-elandra.sh")
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="elandra-views-smoke-") as temporary, ExitStack() as cleanup:
        directory = pathlib.Path(temporary)
        config = directory / "niri.kdl"
        config.write_text(NIRI_CONFIG)
        xr, xw = os.pipe()
        with os.fdopen(xr) as display_reader, os.fdopen(xw, "w") as display_writer:
            xvfb = subprocess.Popen(
                ["Xvfb", "-displayfd", str(xw), "-screen", "0", "1440x960x24", "-nolisten", "tcp"],
                pass_fds=(xw,), stdout=subprocess.DEVNULL,
            )
            cleanup.callback(stop, xvfb)
            display_writer.close()
            if not select.select([display_reader], [], [], 10)[0]:
                raise TimeoutError("Xvfb did not return a display number")
            display = display_reader.readline().strip()
            if not display.isdecimal():
                raise RuntimeError("Xvfb did not return a display number")
        os.environ.update(DISPLAY=f":{display}", XDG_RUNTIME_DIR=str(directory))
        os.environ.pop("WAYLAND_DISPLAY", None)
        os.environ.pop("NIRI_SOCKET", None)
        compositor_log = cleanup.enter_context((output / "niri.log").open("w"))
        compositor = subprocess.Popen(["niri", "-c", str(config)], stdout=compositor_log,
                                      stderr=subprocess.STDOUT, cwd=ROOT)
        cleanup.callback(stop, compositor)
        socket = wait_for(lambda: next(directory.glob("niri.wayland-*.sock"), None),
                          "private Niri did not create its IPC socket")
        os.environ.update(NIRI_SOCKET=str(socket), WAYLAND_DISPLAY=socket.name.split(".")[1])
        workspace = testing_workspace()

        mouse = Mouse()
        cleanup.callback(mouse.close)
        second_page = directory / "second.html"
        second_page.write_text("<title>views-second</title>")
        log_path = output / "elandra.log"
        browser_log = cleanup.enter_context(log_path.open("w"))
        env = dict(testing_environment(), ELANDRA_CEF_VIEWS="1", ELANDRA_DIAGNOSTICS="1",
                   XDG_CONFIG_HOME=str(directory / "profile"))
        browser = subprocess.Popen([str(args.executable.resolve()), PROBE.as_uri()],
                                   env=env, stdout=browser_log, stderr=subprocess.STDOUT, cwd=ROOT)
        cleanup.callback(stop, browser)
        window = wait_for(lambda: window_for(browser.pid), "the Views shell did not map")
        check_window(window, workspace, ELANDRA_APP_ID)
        window_id = str(window["id"])
        result = exercise(browser, window_id, second_page, mouse, output, log_path)
        niri_action("close-window", "--id", window_id)
        result["exit_code"] = browser.wait(10)
        (output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
        return int(result["exit_code"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
