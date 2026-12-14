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
