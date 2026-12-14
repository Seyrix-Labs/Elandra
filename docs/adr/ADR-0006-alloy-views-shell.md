# ADR-0006: Alloy Views for the Wayland browser shell

- Status: Selected for Phase 0.3 feasibility, pending release acceptance
- Date: 2026-12-14
- Updates: ADR-0003's unresolved browser chrome decision

## Decision

Use an Alloy-style CEF Window with a vertical layout that contains a native
Views toolbar and a windowed BrowserView. Elandra owns the address field and
navigation actions. CEF owns the widgets, focus traversal, browser input, and
content presentation. Keep the Rust Views implementation inside
`elandra-engine` and the URL policy inside `elandra-core`.

Build the view hierarchy in `OnWindowCreated` on the CEF UI thread. The window
delegate retains the BrowserView. Use the existing CEF message loop and let
`TryCloseBrowser` and `OnBeforeClose` coordinate shutdown. The normal native
CEF window remains the control configuration for measurements. The shell
is opt-in until release acceptance.

## Evidence and tradeoffs

| Approach | Evidence | Remaining work and ownership |
| --- | --- | --- |
| Alloy Views with custom controls | Address, Back, Forward, Reload, focus, mouse, wheel, clipboard, and resize worked in one window. Physical Wayland launch and exit were repeatable. | Verify the assistive-technology tree, full presentation timing, and supported platform behavior. |
| Chrome-style Views | A minimal matching BrowserView and Window mapped on Wayland. This remains a useful CEF reference. | Shipped controls and Chrome profile features bring their own lifecycle and resource costs. |
| Native Rust UI with OSR | The Linux diagnostic imported one DMA-BUF and copied it to an owned texture. | Develop presentable and synchronized output, damage handling, input translation, clipboard, IME, and accessibility. Keep OSR available for investigation. |
| Custom CEF distribution | The pinned upstream runtime supported the shell and split-debug workflow. | Build a pinned control distribution before attempting removal. Take ownership of builds, security upgrades, and redistribution. |
| Direct Chromium fork | A source fork could change Chrome and content internals directly. | Requires a separate architecture decision, explicit approval, and ongoing Chromium merge, build, and release ownership. |

Native GTK4 and CEF remain separate Wayland clients. The tested Linux CEF
child-window API expects an X11-compatible native window ID. The Wayland
architecture avoids that integration boundary.

Phase 1 would begin with navigation and lifecycle reliability on the selected
shell. Keep accelerated OSR as an experiment until producer/consumer
synchronization and end-to-end frame behavior can be verified. Track supported
CEF releases and re-run security and lifecycle checks with every upgrade.
