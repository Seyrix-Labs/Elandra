# ADR-0003: Native UI and browser rendering

- Status: Proposed; no permanent framework selected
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

Use CEF's minimal native windowed path for the initial runtime prototype. Do not accept this as the final UI framework decision. Evaluate GTK4, Iced, Slint, egui, and winit with measured integration, accessibility, input, and memory results. Accelerated OSR is a candidate and must be proven to avoid CPU readback and repeated uploads before adoption.

## Consequences

The first prototype can isolate CEF lifecycle quickly. Wayland, fractional scaling, IME, clipboard, and texture-copy behavior remain unvalidated until exercised.

## Comparative assessment

| Option | CEF surface compatibility | Wayland / GPU | Memory and overhead | Input, IME, accessibility, HiDPI | Portability, license, maintenance |
| --- | --- | --- | --- | --- | --- |
| Iced | Requires a bridge for CEF child windows or texture import | wgpu renderer and Wayland backend; accelerated CEF OSR interop remains custom | Rust GPU UI adds a renderer and allocations; measure before adoption | Text input is available; full browser chrome accessibility must be validated | Rust cross-platform; MIT; actively developed |
| Slint | Requires native child or imported texture integration | Multiple rendering backends; Wayland support depends on selected backend | Retained UI may be lean, but actual CEF+renderer cost is unmeasured | Strong accessibility features; validate IME and native integration in a prototype | Cross-platform; open-source GPLv3 or commercial licensing; active vendor-backed project |
| egui | Requires native child or texture bridge | wgpu/WGPU native paths and Wayland through window backend | Immediate-mode UI is compact for simple chrome; added GPU stack still needs measurement | Keyboard/mouse support is strong; accessibility and IME integration need explicit validation | Rust cross-platform; MIT/Apache-2.0 ecosystem; active project |
| GTK4 + gtk-rs | GTK child-surface embedding may not work across Wayland surfaces; OSR texture integration would be custom | Mature Wayland/X11, GL/Vulkan-backed rendering | System toolkit avoids bundling a second full GPU framework; GTK process/runtime overhead is still unmeasured | Best-established Linux accessibility, IME, clipboard, and scaling support among these options | GTK native on Linux with weaker Windows/macOS parity; GTK LGPL-2.1-or-later, gtk-rs bindings MIT; mature ecosystem |
| Custom winit + wgpu | Directly owns the window; CEF OSR integration required | Direct Wayland/X11 and GPU surface control; CEF shared texture import is complex | Can minimize UI framework overhead, while requiring an explicit rendering stack | IME hooks exist; accessibility, chrome widgets, clipboard, and focus rules become Elandra work | Cross-platform Rust crates; Apache-2.0/MIT; active foundation project |
| CEF native window / Views | Direct CEF integration, least surface-bridge work | Actual protocol depends on CEF's Linux build; observed binary links X11 libraries, so XWayland is a likely path | Avoids a separate app renderer; CEF runtime dominates and must be measured | Chromium content input is built in; native chrome accessibility, IME, and fractional scale still need testing | Cross-platform API, but binding and Linux backend update cadence are tied to CEF |

These are feasibility assessments, not benchmark results. GTK4 is the leading candidate for browser chrome if its surface model can coexist with CEF. An OSR/wgpu prototype is the leading candidate for native Wayland, contingent on measured DMA-BUF/external-memory import without CPU readback. No permanent choice is made in this phase.

## Unresolved risks

- Native CEF windowed path may be X11-only, causing XWayland under a Wayland session.
- Texture interop can fail across APIs/drivers or fall back to CPU copies.
- UI framework accessibility and IME support need hands-on verification.

## Phase 0.2 API inspection

The pinned CEF 158 headers expose `CefBrowserView`, `CefWindow`, and a
Chrome-style toolbar API that can host browser controls and web content in one
CEF Views hierarchy. This is the leading native-chrome prototype because it
avoids embedding a foreign Wayland surface. It has not yet been implemented or
validated for the address field, focus, keyboard, accessibility, resize, or
HiDPI behavior, so no permanent decision is made. The existing native CEF
windowed path opened under the Wayland session, but it provides no integrated
browser chrome.

On Linux, CEF's `cef_window_handle_t` is `unsigned long`, and `parent_window` is
the native child-window parent handle. That matches X11-style foreign-window
parenting; it is not a Wayland `wl_surface` handle. GTK4/Wayland cannot reparent
an unrelated CEF client's surface into its own widget tree. An XWayland GTK4
experiment remains possible, but it would be a separate compatibility path.

The pinned Rust binding's optional `accelerated_osr` feature provides a Linux
DMA-BUF/Vulkan import helper for `OnAcceleratedPaint`. The CEF frame is
transient and the helper copies into a client-owned texture while synchronizing
GPU completion. This is a viable experiment path that may require a GPU-to-GPU
copy; it does not imply CPU readback or zero-copy. No import or latency result
exists yet.
