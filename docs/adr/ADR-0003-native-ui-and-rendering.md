# ADR-0003: Native UI and browser rendering

- Status: CEF Views selected for the Linux browser chrome direction; validation remains open
- Date: 2026-12-13

## Context

CEF offers native windowed rendering and off-screen rendering (OSR). Elandra targets Wayland first and X11 second, while preserving input, IME, accessibility, HiDPI, and GPU performance.

## Alternatives

- Iced: Rust UI and wgpu rendering; CEF integration would need native child embedding or texture import and accessibility/input bridge work.
- Slint: native-oriented declarative UI; CEF surface sharing and browser accessibility/input integration require a bridge.
- egui: compact immediate-mode GPU UI; accessibility and native browser integration need added work.
- GTK4 with Rust bindings: strong Linux accessibility, input methods, and native Wayland support; CEF child-surface compatibility and cross-platform portability are concerns.
- Custom winit: direct Wayland/X11 window control and portable GPU surface; requires implementing browser chrome, accessibility, clipboard, IME, and OS integration.
- CEF native Views or platform window embedding: avoids a second rendering toolkit but Linux backend/protocol coverage is tied to CEF.
- CEF accelerated OSR into wgpu: promising texture sharing via DMA-BUF/external-memory paths; can avoid CPU copies only when supported import and synchronization work on the actual driver.

## Decision

Use CEF Views with its location toolbar and CEF-native window rendering for the Linux browser chrome direction. This avoids a cross-toolkit surface bridge and succeeded once in a live Wayland run. Keep the ordinary native CEF path as the fallback while the Views startup reproducibility and resize/focus/accessibility checks remain open. GTK4 Wayland child embedding is incompatible with the available native handle types. GTK4/XWayland remains an unproven fallback because its first CEF child-window run failed in Mesa GPU initialization. Accelerated OSR remains a separate candidate; its transfer, synchronization, and input behavior must be measured before adoption.

## Consequences

The Views prototype exercised one native Wayland window and address-field navigation. Reproducibility, resizing, fractional scaling, IME, clipboard, and texture-copy behavior remain unvalidated.

## Comparative assessment

| Option | CEF surface compatibility | Wayland / GPU | Memory and overhead | Input, IME, accessibility, HiDPI | Portability, license, maintenance |
| --- | --- | --- | --- | --- | --- |
| Iced | Requires a bridge for CEF child windows or texture import | wgpu renderer and Wayland backend; accelerated CEF OSR interop remains custom | Rust GPU UI adds a renderer and allocations; measure before adoption | Text input is available; full browser chrome accessibility must be validated | Rust cross-platform; MIT; actively developed |
| Slint | Requires native child or imported texture integration | Multiple rendering backends; Wayland support depends on selected backend | Retained UI may be lean, but actual CEF+renderer cost is unmeasured | Strong accessibility features; validate IME and native integration in a prototype | Cross-platform; open-source GPLv3 or commercial licensing; active vendor-backed project |
| egui | Requires native child or texture bridge | wgpu/WGPU native paths and Wayland through window backend | Immediate-mode UI is compact for simple chrome; added GPU stack still needs measurement | Keyboard/mouse support is strong; accessibility and IME integration need explicit validation | Rust cross-platform; MIT/Apache-2.0 ecosystem; active project |
| GTK4 + gtk-rs | GTK child-surface embedding may not work across Wayland surfaces; OSR texture integration would be custom | Mature Wayland/X11, GL/Vulkan-backed rendering | System toolkit avoids bundling a second full GPU framework; GTK process/runtime overhead is still unmeasured | Best-established Linux accessibility, IME, clipboard, and scaling support among these options | GTK native on Linux with weaker Windows/macOS parity; GTK LGPL-2.1-or-later, gtk-rs bindings MIT; mature ecosystem |
| Custom winit + wgpu | Directly owns the window; CEF OSR integration required | Direct Wayland/X11 and GPU surface control; CEF shared texture import is complex | Can minimize UI framework overhead, while requiring an explicit rendering stack | IME hooks exist; accessibility, chrome widgets, clipboard, and focus rules become Elandra work | Cross-platform Rust crates; Apache-2.0/MIT; active foundation project |
| CEF native window / Views | Direct CEF integration, least surface-bridge work | Actual protocol depends on CEF's Linux build; observed binary links X11 libraries, so XWayland is a likely path | Avoids a separate app renderer; CEF runtime dominates and must be measured | Chromium content input is built in; native chrome accessibility, IME, and fractional scale still need testing | Cross-platform API, but binding and Linux backend update cadence are tied to CEF |

These are feasibility assessments, not benchmark results. The Phase 0.2 architecture direction is CEF Views on Linux. No OSR/wgpu integration was completed.

## Unresolved risks

- A second CEF Views launch produced a blank window; startup and navigation reliability need investigation.
- The GTK4/XWayland child-window test failed during Mesa GPU initialization; a working CEF child surface was not demonstrated.
- Resizing, fractional scale, accessibility, IME, and clipboard behavior need hands-on verification.

## Phase 0.2 API inspection

The pinned CEF 158 headers expose `CefBrowserView`, `CefWindow`, and a
Chrome-style toolbar API. An opt-in prototype creates this hierarchy with the
`LOCATION` toolbar. One native Wayland run loaded a page and accepted a second
URL from its location field. A later launch produced a blank 800x600 window, so
startup repeatability and further interaction checks remain open. The selected
Linux direction is CEF Views; this evidence does not close production readiness.

On Linux, CEF's `cef_window_handle_t` is `unsigned long`, and `parent_window` is
the native child-window parent handle. That matches X11-style foreign-window
parenting; it is not a Wayland `wl_surface` handle. GTK4/Wayland cannot
reparent an unrelated CEF client's surface into its own widget tree. The local GTK4 Wayland probe confirmed the surface is a `wl_surface` pointer. The GTK4/X11 host obtained an XID and launched Elandra with it as
`parent_window`, but CEF's GPU process exited repeatedly with code 139 after
Mesa failed to open the GBM device; no child rendering was observed.

The pinned Rust binding's optional `accelerated_osr` feature provides a Linux
DMA-BUF/Vulkan import helper for `OnAcceleratedPaint`; it copies the transient
frame into a client-owned texture and waits for GPU completion. The local
NVIDIA adapter exposes the required DMA-BUF extensions, but CEF produced only
software `OnPaint` callbacks on both Wayland and XWayland during the prototype
runs. The importer therefore did not execute, and no copy or latency result
exists. The delivery blocker is in CEF's accelerated OSR path on this host, not
in Vulkan extension availability. No zero-copy claim is made.
