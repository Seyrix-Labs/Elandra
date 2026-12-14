# Integration test scope

Unit tests live with the owning crates. System integration checks for native Wayland/XWayland, CEF subprocess isolation, sandboxing, rendering, input, media, and shutdown are hardware- and compositor-dependent. The current Phase 0 evidence and gaps are listed in `../docs/reports/phase-0-environment-and-feasibility.md`.

## Niri workspace for graphical tests

The automated lifecycle, TLS, GPU and page-count runs expect a named Niri
workspace called `testing`. Add the following to your Niri configuration or an
included file, then run `niri validate`. The workspace can be placed on a
specific output through its `open-on-output` setting.

```kdl
workspace "testing" {}

window-rule {
    match app-id=r#"^org\.elandra\.testing$"#
    match app-id=r#"^org\.elandra\.testing\.chrome$"#
    match app-id=r#"^org\.elandra\.gtk4-cef-surface-probe$"#
    open-on-workspace "testing"
    open-focused false
}
```

The harnesses verify the workspace and app ID reported by Niri for each test
window. They address windows by ID for cleanup. They never request focus.
The Chrome comparison uses a temporary profile and a test-only `--class`.
For a manually launched Elandra test instance, set
`ELANDRA_TEST_WINDOW=1 CHROME_DESKTOP=org.elandra.testing.desktop` and use a
fresh `XDG_CONFIG_HOME`. Switch to the workspace explicitly for manual input.

The Views shell uses `ELANDRA_CEF_VIEWS=1` for Alloy with Elandra's controls or
`ELANDRA_CEF_VIEWS=chrome` for the Chrome-style content-window diagnostic.

### Shell interaction and renderer recovery

Run `python scripts/views-smoke.py --output artifacts/views-smoke` on a Linux
system with Xvfb, the X11/XTest client libraries, Niri, `wtype`, and the Wayland
clipboard tools. The test starts a private, fixed-size Niri display and routes
its test browser to that instance's `testing` workspace. It uses separate
clipboard and focus state. The test exercises the real shell controls, kills a
sandboxed renderer belonging to the temporary browser, waits for the
termination notification, and verifies Reload repopulates the same window.

On the Phase 0.3 NVIDIA host, the nested display required
`__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json`
for compatible buffer import. This is a nested-test environment setting. Use
`--executable dist/elandra-split-debug/runtime/elandra` to test the package.
The output directory receives the shell screenshot, event results and logs.
