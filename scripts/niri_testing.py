"""Keep automated graphical workloads on the dedicated Niri workspace."""

import json
import os
import subprocess

ELANDRA_APP_ID = "org.elandra.testing"
CHROME_APP_ID = "org.elandra.testing.chrome"


def testing_workspace() -> int:
    workspaces = json.loads(subprocess.check_output(["niri", "msg", "-j", "workspaces"], text=True))
    for workspace in workspaces:
        if workspace["name"] == "testing":
            return workspace["id"]
    raise SystemExit("Niri workspace 'testing' is required. See tests/README.md for its window rules.")


def testing_environment() -> dict[str, str]:
    return dict(os.environ, ELANDRA_TEST_WINDOW="1", CHROME_DESKTOP=f"{ELANDRA_APP_ID}.desktop")


def check_window(window: dict, workspace_id: int, expected_app_id: str) -> None:
    if window["workspace_id"] != workspace_id or window["app_id"] != expected_app_id:
        raise RuntimeError(
            f"Test window {window['id']} mapped on workspace {window['workspace_id']} "
            f"with app ID {window['app_id']!r}. Expected the 'testing' workspace and "
            f"{expected_app_id!r}. Check the Niri window rules."
        )
