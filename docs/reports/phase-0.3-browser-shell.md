# Phase 0.3 browser shell and runtime feasibility

Date: 2026-12-14  
Branch: `codex/phase-0.3-browser-shell`, continued from `bf31ce5`

## 1. Closure verdict

**Phase 0 remains open.** Alloy Views is the selected Wayland shell path and
the single-window prototype works. Accessibility through a Linux assistive
client remains an acceptance blocker. The release remains experimental.

## 2. Browser shell demonstration

`ELANDRA_CEF_VIEWS=1` opens a native CEF Views window with an editable address
field, Back, Forward, Reload and a BrowserView. The packaged build passed
Ctrl+L, address submission, pointer clicks on each navigation button, page
clicks, scrolling, clipboard copy and paste, and focus transitions. The page
viewport changed from 1280 to 960 pixels wide and reported DPR 1.25 after a
fractional output-scale change. Input testing ran in a private Niri/Xvfb
session with the Mesa EGL vendor for compatible nested buffer import.
Physical Niri/Wayland runs verified mapping, clean shutdown and hardware
WebGL. See [the shell test procedure](../../tests/README.md).

The physical Niri session uses the persistent `testing` workspace. Native
Elandra and both Views modes mapped as `org.elandra.testing`. The GTK4 host
used `org.elandra.gtk4-cef-surface-probe`. The isolated comparison Chrome used
`org.elandra.testing.chrome`. All five were routed without changing foreground
focus or the active workspace. Before isolation, native Elandra inherited
`chatgpt` via `CHROME_DESKTOP` and the Views windows sent an empty app ID.
The exact app ID rules avoid affecting regular Chrome and ChatGPT. The local
compositor config includes a standalone rules file and retains its keybindings.

## 3. Rendering architecture

Use CEF Views with Alloy style and custom controls, as described in
[ADR-0006](../adr/ADR-0006-alloy-views-shell.md). The window delegate owns the
BrowserView and creates the layout in the UI-thread `OnWindowCreated`
callback. The same CEF loop runs the shell and its content. The delegate calls
`TryCloseBrowser`, and `OnBeforeClose` owns message-loop exit and trace
finalization.

The pinned C++ `cefsimple` built against the matching upstream binary and
mapped in both Chrome and Alloy styles in nested Niri. The Rust prototype also
mapped and closed cleanly five times in each style on physical Wayland. A
local Rust diagnostic branch within the experiment toggled LOCATION,
pre-show centering, and toolbar attachment. Every tested Chrome-style variant
mapped once under the corrected lifecycle. CEF's default Window style is
Chrome, so a style mismatch alone does not explain Phase 0.2. The original Phase 0.2 executable also mapped an 800×600 top-level in
the private nested setup. The physical-session timeout was not reproduced,
so its exact cause remains unresolved. The upstream and Rust runs show
Chrome-style Views can map Wayland windows in supported configurations. See
[the pinned upstream window example](https://github.com/chromiumembedded/cef/blob/8900448/tests/cefsimple/simple_app.cc)
and [CEF's Chrome toolbar setup](https://github.com/chromiumembedded/cef/blob/8900448/libcef/browser/chrome/views/chrome_browser_view.cc).

Accelerated OSR was missing `WindowInfo.shared_texture_enabled`. Setting that
one field delivered a 1280×800 single-plane DMA-BUF under physical Wayland
and the Vulkan importer completed its first copy and wait in 3.901 ms.
CEF's Linux path prefers native-handle shared images. The consumer copies
before the frame lifetime ends. One successful import leaves producer fence
behavior, frame correctness, presentation latency, resize behavior, and
sustained bandwidth open. The working Alloy prototype and accelerated frame
delivery remove the trigger for a software OSR fallback shell. See
[the OSR experiment](../../prototypes/accelerated-osr/README.md).

## 4. Renderer security and recovery

The stripped Alloy runtime kept the `localhost` document and its
`127.0.0.1` cross-site child in separate host PIDs and PID namespaces. CEF
context timestamps matched Chromium trace events within 25 and 42 μs.
Both renderers showed `NoNewPrivs=1`, seccomp mode 2 with one filter, zero
effective capabilities and a single UID/GID mapping for the desktop user.
They shared a sandbox user namespace and the host mount namespace. The
Network Service remains outside the service sandbox as recorded in Phase 0.2.
The original and test launch paths retained Chromium's security defaults.

The Rust request handler received `OnRenderProcessTerminated` after
`SIGKILL` of an established renderer in a fresh native or Alloy browser.
The callback reported status 1 and error 9. The C++ sample, instrumented
locally with the corresponding request handler, reported the same values
in both styles. The pinned callback is dispatched for the primary main
frame and eligible termination statuses. The earlier initial
`chrome://crash` result remains specific to that test sequence. A crash
before a primary frame commits is a possible explanation. See
[CEF's callback dispatch](https://github.com/chromiumembedded/cef/blob/8900448/libcef/browser/browser_contents_delegate.cc).

The packaged Alloy shell reported the renderer loss in the window title.
Clicking Reload opened a fresh renderer context for the local document and
the original browser process and window survived. Recovery follows an
explicit Reload action, avoiding uncontrolled retries on crash-looping pages.

## 5. Chromium component inventory

The [optimization manifest](phase-0.3-cef-optimization-manifest.md) records
the service inventory, the role and limitations of process PSS, runtime
controls, build options, security and compatibility impact, and maintenance
consequences. The browser and GPU medians fell with Alloy. Network Service
memory remained in the same range. The renderer count and PSS vary with
Chrome UI services, spare processes and isolated documents.

## 6. Runtime optimization experiments

The native-to-Alloy comparison showed 55.8, 52.4 and 48.9 MiB lower median
family PSS at 1, 5 and 10 documents. This is a configuration comparison
covering shell and CEF runtime-style behavior together. It does not assign
the savings to individual internal services.

A separate scratch build toggled Chromium's
`SpareRendererForSitePerProcess` feature via the browser process's CEF
command-line callback. The same executable ran with fresh profiles in each
arm. The five-run blank-page median fell from 487,278 to 481,374 KiB
(5.8 MiB). Window-map medians were 0.733 and 0.729 seconds. The two-site
test retained separate sandboxed renderers with the feature disabled.
Longer navigation and memory-pressure regressions remain unmeasured, so the
feature change remains a scratch experiment.

## 7. Custom CEF build feasibility

The manifest pins the relevant source revisions, toolchain and GN settings
and records resource estimates, symbol and ABI compatibility, licensing
and security-update obligations. The upstream application sample was built
against the current CEF binary. A full Chromium build requires owner approval.

## 8. Optimized distribution

`scripts/package-linux.sh --split-debug` produces a copied runtime and a
separate symbol directory. Both the stripped `libcef.so` and its debug ELF
have build ID `deaa37aa3077806a617f4fcd27b11f22e317a605`. The runtime
contains a matching GNU debug link, SHA-256 correspondence, CEF licensing,
Chromium credits, and Elandra's license. The CEF debug ELF is 1,208,311,968
apparent bytes and ships separately.

| Package | Installed apparent bytes | Zstandard `-6 -T1` archive bytes |
| --- | ---: | ---: |
| Original | 1,619,132,939 | 329,093,635 |
| Split-debug runtime | 608,574,805 | 173,361,192 |

The original and split archives used the same Elandra executable, normalized
GNU tar metadata and the same Zstandard parameters. Splitting debug symbols
saved 62.4% installed and 47.3% compressed. The resulting bundle passed five
native launch/close runs, three invalid TLS rejection cases and a valid
HTTPS control, hardware WebGL/WebGL2 and Canvas, split-runtime renderer
sandbox and cross-site tests, and the Alloy shell and renderer reload test.

The packaged runtime decoded a looping 1080p/30 VP8 workload. The page
reported 221 decoded frames by the last sample and 13 presentation callbacks
while its workspace was hidden. The media trace recorded
`VpxVideoDecoder` and 261 `vpx_codec_decode` calls, showing
software decode for this clip. Per-process NVIDIA `pmon` showed unavailable
decoder counters for the CEF GPU PID. This run did not establish hardware
decoding for VP8 or other codecs. Graphics and media measurements describe
the tested workload and configuration.

## 9. Comparative benchmarks

Five fresh-profile runs per configuration and document count used the physical
Arch desktop, Niri 26.04/Wayland, a Ryzen 9 5900X and NVIDIA RTX 5070 Ti (620.85.02). The
test workspace stayed hidden and host applications could remain active.
Startup time is measured to window registration or the all-documents title
marker. The rows below show medians. Original and stripped builds ran with
the same executable and native UI. The native-to-Alloy comparison used the
same launcher and toggled Views. Phase 0.2 Chrome numbers are separate
historical comparisons.

| Comparison | Documents | Family PSS, KiB | Window map, s | Page ready, s | Idle CPU, % of one logical core |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native → Alloy | 1 | 485,803 → 428,647 | 0.741 → 0.556 | 0.750 → 0.567 | 0.00 → 0.39 |
| Native → Alloy | 5 | 527,552 → 473,903 | 0.800 → 0.556 | 0.811 → 0.567 | 0.00 → 0.39 |
| Native → Alloy | 10 | 583,111 → 533,053 | 0.815 → 0.560 | 0.829 → 0.569 | 0.38 → 0.39 |
| Original → stripped | 1 | 489,281 → 491,554 | 0.736 → 0.736 | 0.747 → 0.746 | 0.00 → 0.00 |
| Original → stripped | 5 | 533,008 → 534,598 | 0.795 → 0.742 | 0.804 → 0.752 | 0.00 → 0.39 |
| Original → stripped | 10 | 585,206 → 584,800 | 0.797 → 0.801 | 0.807 → 0.812 | 0.39 → 0.77 |

Stripping did not yield consistent process-memory or startup savings. The
idle window is short and CPU ticks are coarse. Background windows yielded no
Paint Timing samples in the physical comparison. Role-level PSS, percentiles
and individual runs are in [the raw data](../../benchmarks/phase-0.3-comparisons.json).

In the private nested Niri session, alternating five runs per package moved
the wheel over a colored page and sampled pixels from Xvfb. The median upper
bound from input injection to observing the color change was 15.725 ms
original and 14.877 ms stripped. The scroll-handler-to-rAF medians were
0.8 ms and 0.6 ms. The test measures a bounded software display observation.
It does not measure physical input-to-photon latency or establish a
performance difference between the two distributions.

A paired private-display test also measured Paint Timing and removed the
cross-site iframes after the initial PSS snapshot, then sampled PSS again after
2.5 s. Each row has five runs per package.

| Documents | Navigation-to-first-paint median, original / stripped | PSS reclaimed median, original / stripped |
| ---: | ---: | ---: |
| 1 | 96 / 100 ms | −976 / −998 KiB |
| 5 | 136 / 116 ms | 37,094 / 36,932 KiB |
| 10 | 176 / 180 ms | 84,817 / 84,502 KiB |

The one-document case had no iframe to remove and gained about 1 MiB by the
second snapshot. Both packages shed four renderer candidates at five
documents and nine at ten. These are nested display measurements. See
[the benchmark procedures](../../benchmarks/README.md).


## 10. Remaining blockers and deferred limitations

- The private AT-SPI test did not verify the browser and chrome control tree.
  The address field has an accessible name in CEF. Keep Phase 0 open until
  assistive-technology behavior can be exercised and recorded.
- IME service was unavailable in the physical session. Test composition and
  candidate windows when a service is available.
- Mesa's `/usr/lib/gbm/dri_gbm.so` was world-readable and its directory
  searchable on the host. The pinned NVIDIA GPU broker source lists Mesa
  libraries under `/usr/lib64` and does not list that Arch GBM path.
  A sandbox-time driver path failure is consistent with the observed
  permission error. The exact rejected operation was not traced. Keep XWayland
  deferred with Wayland as the primary path. See
  [Chromium's pinned GPU sandbox hook](https://github.com/chromium/chromium/blob/158.0.8127.108/content/common/gpu_pre_sandbox_hook_linux.cc).
- Real display frame pacing and OSR frame synchronization require further
  validation. The 250 MiB target remains aspirational.

## 11. Git synchronization

The continuation branch tracks `origin/codex/phase-0.3-browser-shell`.
The shell and Niri-aware harness milestone is `3e8e545`, packaging is
`c2edcfe`, OSR and renderer loss reporting is `6e565cc`, and the matched
performance harness is `b5ac880`. The isolated interaction and recovery
harness is `7ef538e`. Cargo artifact selection for packaging is
`db5ef34`. Formatting, Clippy, workspace tests and
release compilation passed. Generated distributions, profiles, host
configuration and CEF checkouts stay local.

## 12. Recommended Phase 1 scope

After Phase 0 acceptance, build navigation and lifecycle reliability on the
Alloy Views shell. Prioritize accessible controls, crash/reload UX, profile
and session boundaries, and the upstream CEF update process. Track GPU
buffers, browser services and warm-renderer costs through measured,
reversible experiments. Keep a custom distribution or direct fork subject to
a separate owner decision.
