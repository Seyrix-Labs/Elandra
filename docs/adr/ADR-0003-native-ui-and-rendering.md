# ADR-0003: Native UI and browser rendering

- Status: Provisional native CEF top-level window baseline; permanent browser chrome unresolved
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

Keep CEF's ordinary top-level native window as the Linux content-rendering baseline. Do not select a permanent browser-chrome architecture yet: with CEF's default Views runtime style, page content rendered but its `LOCATION` toolbar was absent, five repeated keyboard-navigation runs did not change the page, and the requested 1280x800 size opened as 800x600. CEF documents that `GetChromeToolbar()` is only available with Chrome runtime style. The prototype now requests `RuntimeStyle::CHROME`; CEF created the browser and renderer context, but no top-level window mapped during a 25-second Wayland check. GTK4 cannot embed an unrelated CEF Wayland surface using the available handle types; its XWayland child attempt failed during Mesa GPU initialization. Accelerated OSR remains a candidate only after CEF delivers accelerated frames. Reopen this decision when one native chrome path demonstrates repeatable startup, visible navigation, resize, focus, accessibility, and IME behavior.

## Consequences

The ordinary CEF window passed keyboard entry, clipboard copy/paste, resizing, and a 1.25 fractional output-scale probe on this host. Five CEF Views launches produced windows, but did not demonstrate visible location chrome or keyboard navigation. Mouse interaction, accessibility, IME, and accelerated texture delivery remain unvalidated.

## Comparative assessment

| Option | CEF surface compatibility | Wayland / GPU | Memory and overhead | Input, IME, accessibility, HiDPI | Portability, license, maintenance |
| --- | --- | --- | --- | --- | --- |
| Iced | Requires a bridge for CEF child windows or texture import | wgpu renderer and Wayland backend; accelerated CEF OSR interop remains custom | Rust GPU UI adds a renderer and allocations; measure before adoption | Text input is available; full browser chrome accessibility must be validated | Rust cross-platform; MIT; actively developed |
| Slint | Requires native child or imported texture integration | Multiple rendering backends; Wayland support depends on selected backend | Retained UI may be lean, but actual CEF+renderer cost is unmeasured | Strong accessibility features; validate IME and native integration in a prototype | Cross-platform; open-source GPLv3 or commercial licensing; active vendor-backed project |
| egui | Requires native child or texture bridge | wgpu/WGPU native paths and Wayland through window backend | Immediate-mode UI is compact for simple chrome; added GPU stack still needs measurement | Keyboard/mouse support is strong; accessibility and IME integration need explicit validation | Rust cross-platform; MIT/Apache-2.0 ecosystem; active project |
| GTK4 + gtk-rs | GTK child-surface embedding may not work across Wayland surfaces; OSR texture integration would be custom | Mature Wayland/X11, GL/Vulkan-backed rendering | System toolkit avoids bundling a second full GPU framework; GTK process/runtime overhead is still unmeasured | Best-established Linux accessibility, IME, clipboard, and scaling support among these options | GTK native on Linux with weaker Windows/macOS parity; GTK LGPL-2.1-or-later, gtk-rs bindings MIT; mature ecosystem |
| Custom winit + wgpu | Directly owns the window; CEF OSR integration required | Direct Wayland/X11 and GPU surface control; CEF shared texture import is complex | Can minimize UI framework overhead, while requiring an explicit rendering stack | IME hooks exist; accessibility, chrome widgets, clipboard, and focus rules become Elandra work | Cross-platform Rust crates; Apache-2.0/MIT; active foundation project |
| CEF native window / Views | Direct CEF integration, least surface-bridge work | Actual protocol depends on CEF's Linux build; observed binary links X11 libraries, so XWayland is a likely path | Avoids a separate app renderer; CEF runtime dominates and must be measured | Chromium content input is built in; native chrome accessibility, IME, and fractional scale still need testing | Cross-platform API, but binding and Linux backend update cadence are tied to CEF |

These are feasibility assessments, not benchmark results. No permanent chrome architecture passed the Phase 0.2 demonstration gate. The ordinary native CEF top-level window remains the least-bridged content baseline, not a complete browser UI. Accelerated OSR imports were implemented, but CEF did not deliver an accelerated frame on the tested Wayland or XWayland paths.

## Unresolved risks

- Five CEF Views windows mapped, but none demonstrated keyboard navigation; a separate data-page screenshot showed content without a visible location toolbar. Diagnose the toolbar/window layout before reconsidering it.
- The GTK4/XWayland child-window test failed during Mesa GPU initialization; a working CEF child surface was not demonstrated.
- Mouse interaction and wheel scrolling, accessibility, and IME remain unverified. Clipboard, resizing, and fractional scale were checked on the ordinary CEF window.

## Phase 0.2 API inspection

The pinned CEF 158 headers expose `CefBrowserView`, `CefWindow`, and a
Chrome-style toolbar API. An opt-in prototype creates this hierarchy with the
`LOCATION` toolbar. With the default runtime style, five launches mapped
Wayland windows but none changed from `about:blank` after
Ctrl+L/input/Return. A data URL with visible text rendered, but the toolbar was
absent and the surface was 800x600 rather than the requested 1280x800. The CEF
158 [`CefBrowserView` API](https://cef-builds.spotifycdn.com/docs/158.0/classCefBrowserView.html)
states that `GetChromeToolbar()` is supported only with Chrome runtime style.
After explicitly requesting `RuntimeStyle::CHROME`, CEF emitted browser and
renderer-context callbacks but no niri window mapped within 25 seconds. The
toolbar path therefore remains blocked on Linux, and CEF Views is not selected
as a permanent architecture.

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

The normal CEF top-level window passed a focused text-entry probe and
copy/paste (`ELANDRA_KEYBOARD_PASS`) through the Wayland clipboard. Changing the
floating window to 700x500 produced a 700x413 renderer viewport and a page
resize event. Moving the window to an output temporarily scaled to 1.25
produced `devicePixelRatio=1.25`; the output was restored to 1.0 after the
probe. Mouse injection and wheel scrolling were not tested. No fcitx or ibus
input-method service was running, so IME behavior was unavailable. A local
H.264 playback attempt never reached `loadedmetadata` or a rendered frame; the
browser closed the transfer before playback and NVDEC utilization remained
zero. Hardware video decode and even basic video playback therefore remain
unverified. The earlier GPU smoke proves hardware WebGL, not video decode or
the full compositor path.
