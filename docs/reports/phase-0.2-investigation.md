# Phase 0.2 investigation (in progress)

Date: 2026-12-13  
Branch: `codex/phase-0.2-security-rendering-memory`  
Status: In progress; Phase 0 acceptance gates remain open

## Instrumentation and host PID correlation

`ELANDRA_DIAGNOSTICS` enables CEF renderer lifecycle logging. Each renderer
handler gets a process-local token and logs `OnBrowserCreated` and
`OnContextCreated` with the namespace-local PID, browser/frame IDs, main-frame
flag, URL, and `CefNowFromSystemTraceTime` timestamp. The instrumentation creates
no JavaScript binding and exposes no privileged API to page content.

`ELANDRA_TRACE_PATH` enables a CEF all-category trace export when the browser
starts. The trace exports on orderly window close. Its process metadata includes
host-visible PIDs and process names. The `OnContextCreated` timestamp was
correlated with the nearest renderer `RenderFrameImpl::DidClearWindowObject`
trace event, then joined to the simultaneous host `/proc` snapshot. The
correlation is within 24 microseconds for the main frame and 32 microseconds for
the cross-site iframe. The joined details and trace hash are in
[`phase-0.2-process-trace-map.json`](../../benchmarks/phase-0.2-process-trace-map.json);
the full raw process snapshot is in
[`phase-0.2-site-isolation-processes-traced.json`](../../benchmarks/phase-0.2-site-isolation-processes-traced.json).
The full 21 MB CEF trace is kept at `/tmp/elandra-phase02-renderer-trace5.json`
outside Git; its SHA-256 is recorded in the process trace map.

## Renderer separation and security

The controlled local test loaded
`http://localhost:8765/tests/workloads/site-isolation.html`, with an iframe at
`http://127.0.0.1:8765/tests/workloads/site-isolation-child.html`. These are
different sites. CEF created separate renderer handler instances for the main
frame and iframe. Trace correlation mapped them to two distinct host PIDs:

| Frame | Host PID | PID namespace | `NSpid` | `NoNewPrivs` | Seccomp | Filters | Effective caps | PSS |
| --- | ---: | --- | --- | ---: | ---: | ---: | --- | ---: |
| Main frame (`localhost`) | 188078 | `pid:[4026533234]` | `188078 34 1` | 1 | 2 | 1 | `0000000000000000` | 27,631 KiB |
| Cross-site iframe (`127.0.0.1`) | 188077 | `pid:[4026533168]` | `188077 33 1` | 1 | 2 | 1 | `0000000000000000` | 25,190 KiB |

Both renderer processes ran as UID/GID 1000. Their user namespace maps only
`1000 -> 1000` with a single ID extent, and their effective capability sets
were empty. The renderer PIDs and PID namespace inodes differ. This demonstrates
cross-site process separation and cross-origin iframe isolation for this
controlled workload, and verifies effective seccomp filtering and namespace
isolation for the corresponding renderer host PIDs.

Both renderers shared the same user namespace and the host mount namespace in
this snapshot; PID namespaces were distinct. The trusted zygote helper PID
187994 had `CAP_SYS_ADMIN` in the unprivileged user namespace, which maps only
host UID/GID 1000 and had `NoNewPrivs: 1`. Its renderer children had zero
effective capabilities and active seccomp filters. This is Chromium's sandbox
setup state, not a capability held by page renderers. The browser process had
`Seccomp: 0` and no capabilities; it is the application/browser host process.

The GPU process was identified independently by CEF trace process name `GPU
Process`, `GpuWatchdog`/`VizCompositorThread` signatures, and open render-node
FDs. It had `Seccomp: 2`, one filter, `NoNewPrivs: 1`, and no effective
capabilities. The host-side process inspector now records trace-supporting
thread names, render-node FD evidence, `NSpid`, namespace inodes, capability
sets, ID maps, `Private_Dirty`, shared mappings, and anonymous memory.

## Network Service sandbox behavior

The pinned runtime's Network Service command line contains
`--service-sandbox-type=none`; its host `/proc` status has `Seccomp: 0` and no
PID namespace. Chromium's published process sandbox matrix lists the Linux
Network Service as unsandboxed. Chromium's policy source also makes the
separate Network Service sandbox opt-in; its Linux seccomp and file-allowlist
features only apply when that sandbox is enabled. The observed state matches
upstream Chromium behavior and is not evidence of an Elandra integration
defect. It leaves the network service less isolated than renderer and GPU
processes, so compromise there has a wider same-user impact. Keep TLS
validation and renderer/site isolation intact, and track upstream changes.
Do not claim the Linux Network Service is sandboxed.

References: [Chromium sandbox matrix](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/security/process-sandboxes-by-platform.md), [Chromium sandbox policy features](https://chromium.googlesource.com/chromium/src/+/HEAD/sandbox/policy/features.cc), [CEF sandbox setup](https://github.com/chromiumembedded/cef/blob/master/docs/sandbox_setup.md).

## Renderer crash and recovery

With a fresh profile at `/tmp/elandra-phase02-crash-profile`, loading
`chrome://crash` emitted Chromium's intentional renderer-crash log. The browser
window stayed alive; using its location field to navigate to a local `data:`
page produced a new renderer context and changed the title to “Crash recovery
page.” This verifies recovery by a new navigation. No
`ELANDRA_DIAG event=renderer_terminated` callback was observed, so CEF crash
notification remains unexplained and automatic reload of the crashed URL was
not tested.

A second direct `chrome://crash` launch logged
`ELANDRA_DIAG event=request_handler_attached` before Chromium's intentional
null dereference, then left the browser window alive. After a five-second
observation, no renderer-termination callback appeared; closing the window
returned exit code 0. This confirms the request handler was installed, but does
not explain why CEF omitted the callback. Diagnostic mode now logs handler
attachment to separate registration from callback delivery.

## Comparative blank-page measurement

Five fresh-profile runs per browser used `about:blank` under niri/Wayland. The
process inspector sampled `/proc` one second after the first top-level window
mapped; startup time is therefore window mapping, not first paint. The host was
an NVIDIA GeForce RTX 5070 Ti with driver 620.85.02. Elandra used CEF 158.0.7 /
Chromium 158.0.8127.108; Google Chrome was 158.0.8127.36. Both share the same
Chromium major/minor/build, but the patch levels differ. Chrome's production
browser UI and Elandra's minimal CEF window are also feature differences.

| Browser | Window mapping median / p90 | Process-family PSS median / p90 | Orphan runs |
| --- | ---: | ---: | ---: |
| Elandra | 0.670 / 0.673 s | 493,767 / 495,162 KiB | 0/5 |
| Google Chrome | 0.730 / 0.733 s | 371,944 / 394,851 KiB | 0/5 |

The median gap is 121,823 KiB (119.0 MiB) in this workload, close to the earlier
reported approximately 126 MiB difference. The second Chrome run had 17
processes and 394,851 KiB PSS; the other four measured 366,016–372,882 KiB.
Both browser families closed cleanly with no profile-matching processes left.

Median process-role attribution is below. Renderer roles in Elandra are labeled
candidates because its inherited zygote argv is stale; the inspector uses
`Compositor`/`ThreadPoolSingl` thread evidence, while GPU and Network Service
have separate thread/FD or command-line evidence. Full per-process argv, thread
names, namespace/security fields, PSS, private dirty, anonymous, and shared
measurements are retained in the raw JSON files.

| Role group | Elandra count; PSS / private dirty / anonymous / shared KiB | Chrome count; PSS / private dirty / anonymous / shared KiB |
| --- | --- | --- |
| Browser | 1; 129,804 / 49,644 / 47,592 / 132,744 | 1; 82,128 / 53,352 / 51,280 / 188,572 |
| GPU | 1; 143,995 / 95,552 / 120,356 / 177,676 | 1; 115,825 / 75,468 / 100,436 / 202,568 |
| Network Service | 1; 36,788 / 17,364 / 17,140 / 84,676 | 1; 26,445 / 18,744 / 18,320 / 98,696 |
| Renderer / renderer candidate | 4; 126,551 / 44,356 / 101,648 / 357,356 | 6; 97,462 / 61,552 / 173,968 / 588,992 |
| Other helpers and utilities | 5; 56,945 / 4,808 / 99,172 / 249,692 | 7; 48,082 / 5,084 / 115,116 / 287,492 |

PSS was higher for Elandra in the browser (+47,676 KiB), GPU (+28,170 KiB),
Network Service (+10,343 KiB), and renderer candidate group (+29,089 KiB).
This attributes where the gap sits but does not establish a single causal
allocation. Renderer role labels are not exact for every Elandra process,
shared-memory totals overlap, Chrome patch/UI features differ, and dedicated GPU
VRAM was not sampled. No memory optimization was made from this data.

Raw five-run datasets: [Elandra](../../benchmarks/phase-0.2-elandra-blank.json)
and [Google Chrome](../../benchmarks/phase-0.2-chrome-blank.json).

## One, five, and ten page workloads

The page-count harness ran five fresh-profile repetitions per browser and page
count. Each workload loaded one top-level local document and zero, four, or nine
cross-origin loopback iframe documents. Every iframe built 400 DOM elements.
The harness waited for the top-level title to report all documents loaded, then
sampled process-family `/proc` memory 1.5 seconds later. All 30 runs exited with
code 0 and left no profile-matching processes.

| Documents | Browser | Window mapped median / p90 | Page ready median / p90 | Process PSS median / p90 |
| ---: | --- | ---: | ---: | ---: |
| 1 | Elandra | 0.666 / 0.725 s | 0.676 / 0.734 s | 496,036 / 496,713 KiB |
| 1 | Chrome | 0.728 / 0.730 s | 0.738 / 0.740 s | 361,621 / 365,117 KiB |
| 5 | Elandra | 0.668 / 0.669 s | 0.678 / 0.679 s | 538,917 / 541,689 KiB |
| 5 | Chrome | 0.734 / 0.793 s | 0.744 / 0.803 s | 420,607 / 423,111 KiB |
| 10 | Elandra | 0.671 / 0.731 s | 0.681 / 0.740 s | 589,815 / 591,877 KiB |
| 10 | Chrome | 0.790 / 0.793 s | 0.799 / 0.803 s | 513,380 / 523,722 KiB |

The median Elandra-minus-Chrome PSS gap was 131.3 MiB at one document,
115.5 MiB at five, and 74.6 MiB at ten. At ten documents, renderer candidate
PSS was 226,179 KiB for Elandra versus 227,344 KiB for Chrome; Elandra's browser
and GPU groups remained higher at 132,269 versus 96,844 KiB and 145,301 versus
117,191 KiB. Elandra's inherited zygote children remain a role-hint bucket, so
this is attribution rather than a causal allocation diagnosis. The counts,
PSS, private dirty, shared, anonymous, argv, namespace, and security fields for
every process are retained in the raw data.

Both browsers used fresh profiles, Wayland/niri, NVIDIA GeForce RTX 5070 Ti,
driver 620.85.02, and the same local page workload. Elandra uses CEF 158.0.7 /
Chromium 158.0.8127.108; Chrome is 158.0.8127.36. Chrome's production browser
UI and Elandra's minimal CEF window differ. P90 uses nearest rank; with five
runs it is the maximum observed sample. Page-ready and window mapping are not
first paint. This benchmark does not measure CPU idle, JavaScript speed, scroll
or frame latency, GPU VRAM, or memory reclamation. Raw records are in
[`phase-0.2-page-count.json`](../../benchmarks/phase-0.2-page-count.json), and
the reproduction command is in [`benchmarks/README.md`](../../benchmarks/README.md).

## Process-family memory snapshot

The traced cross-site run used one Elandra window, two local page contexts, a
fresh profile, and one `/proc` snapshot after both contexts existed. It reported
14 processes and 522,338 KiB (510.1 MiB) process-family PSS. This is one
diagnostic sample, not a median or an equivalent-workload benchmark.

| Trace/process role | PID(s) | PSS | Private dirty | Anonymous | Shared clean + dirty |
| --- | --- | ---: | ---: | ---: | ---: |
| Browser/launcher | 187964 | 129,557 KiB | 51,712 KiB | 49,296 KiB | 138,680 KiB |
| GPU process | 188023 | 144,243 KiB | 96,740 KiB | 121,892 KiB | 179,936 KiB |
| Network Service | 188025 | 37,187 KiB | 17,944 KiB | 17,656 KiB | 88,416 KiB |
| Main-frame renderer | 188078 | 27,631 KiB | 7,796 KiB | 21,936 KiB | 109,104 KiB |
| Cross-site iframe renderer | 188077 | 25,190 KiB | 7,436 KiB | 21,612 KiB | 105,424 KiB |
| Other renderer | 188120 | 15,010 KiB | 5,932 KiB | 20,220 KiB | 72,752 KiB |
| WebUI top renderer | 188065 | 51,554 KiB | 22,432 KiB | 36,700 KiB | 108,792 KiB |
| Extension renderer | 188105 | 21,457 KiB | 8,528 KiB | 22,876 KiB | 84,512 KiB |
| Storage Service | 188039 | 6,465 KiB | 1,440 KiB | 16,024 KiB | 45,932 KiB |
| Tracing Service | 188053 | 15,152 KiB | 7,968 KiB | 22,596 KiB | 48,664 KiB |
| Zygote helpers | 187991, 187992, 187994 | 27,932 KiB | 1,072 KiB | 45,476 KiB | 163,448 KiB |
| Unnamed GPU-process child | 188132 | 20,960 KiB | 2,764 KiB | 37,960 KiB | 45,244 KiB |

PSS is allocated proportionally for shared pages; shared columns overlap and
must not be added as unique physical RAM. The `WebUI Top Renderer`, extension
renderer, and extra renderer are trace-named process roles; their association
with the two tested web documents was not asserted. No memory optimization was
made. The sample cannot explain the prior approximately 126 MiB Elandra/Chrome
gap because its workload and Chrome's production browser chrome differ from the
prior blank-page comparison.

## Rendering architecture findings

An opt-in `ELANDRA_CEF_VIEWS=1` path creates a `CefBrowserView` and a top-level
`CefWindow`. With the default runtime style, five windows mapped but none
demonstrated Ctrl+L navigation; a screenshot of a data page showed page text,
no visible location toolbar, and an 800x600 window instead of 1280x800. CEF 158
documents that its Chrome toolbar requires `RuntimeStyle::CHROME`, so the
prototype now requests that style. The browser and renderer context were
created, but no top-level Wayland window mapped within 25 seconds. CEF Views is
not selected for permanent browser chrome. The normal startup path remains the
ordinary native CEF window.

The GTK4 host prototype is in [`prototypes/gtk4-cef-host`](../../prototypes/gtk4-cef-host/README.md).
On this Wayland session it reported a `wl_surface` pointer. The pinned CEF Linux
`cef_window_handle_t` is `unsigned long`, and CEF's child-window API expects a
native window ID; the GTK Wayland pointer cannot be used as that parent handle.
The GTK4/X11 mode obtained XID `0xe00004` and launched Elandra with that parent,
but the CEF GPU process repeatedly exited with code 139. Mesa reported that it
could not open `/usr/lib/gbm/dri_gbm.so` due to permission denied, followed by
`XGetWindowAttributes` failure. No rendered CEF child was observed. This is a
failed XWayland integration run, not evidence that GTK4/CEF X11 embedding works.

**Architecture assessment:** keep the ordinary top-level CEF window as the
Linux content-rendering baseline, but do not select a permanent browser-chrome
architecture yet. Five repeated CEF Views windows mapped, but none demonstrated
location-field navigation. A separate screenshot showed page text but no
location toolbar; the window was 800x600 rather than the requested 1280x800.
CEF 158 documents that `GetChromeToolbar()` needs Chrome runtime style. After
the prototype explicitly requested that style, it emitted browser and renderer
context callbacks but no top-level window mapped within 25 seconds. GTK4/Wayland
cannot parent the foreign CEF surface, GTK4/XWayland did not render the child,
and accelerated OSR did not receive accelerated frames. No tested approach
currently meets the native chrome gate. See the [CEF BrowserView API docs](https://cef-builds.spotifycdn.com/docs/158.0/classCefBrowserView.html).

On Linux, `cef_window_info_t.parent_window` is an `unsigned long` native handle
for child-window creation; it is not a Wayland `wl_surface` handle. GTK4 cannot
reparent an unrelated CEF Wayland client's surface into its widget tree, and
GTK4 does not provide GTK3's `GtkSocket`/`GtkPlug` embedding path. The GTK4/X11
child-window experiment is documented above; it did not render content and
would not demonstrate native Wayland embedding even if successful.

An opt-in accelerated OSR path now builds against the pinned CEF DMA-BUF importer.
It requests a Vulkan `wgpu` device with `VULKAN_EXTERNAL_MEMORY_DMA_BUF`; the
adapter was the NVIDIA GeForce RTX 5070 Ti, and `/dev/dri/renderD128` maps to the
same vendor/device IDs in sysfs. The NVIDIA and llvmpipe Vulkan devices report
`VK_KHR_external_memory_fd`, `VK_EXT_external_memory_dma_buf`, and
`VK_EXT_image_drm_format_modifier` support; results and the probe are in
[`phase-0.2-osr-vulkan-capabilities.json`](../../benchmarks/phase-0.2-osr-vulkan-capabilities.json)
and [`prototypes/accelerated-osr`](../../prototypes/accelerated-osr/README.md).

Runtime tests used an animated local data page, the deterministic WebGL workload,
and an XWayland attempt. All invoked CEF's software `OnPaint` callback at
1280x800; none invoked `OnAcceleratedPaint`, so the importer did not run and no
GPU-to-GPU copy, retained texture, synchronization time, or frame latency was
measured. CEF therefore fell back to a CPU bitmap callback in these runs. The
Wayland run logged that Ozone Wayland is incompatible with Vulkan. The XWayland
run also logged Mesa permission denial opening `/usr/lib/gbm/dri_gbm.so`. The
current blocker is accelerated CEF OSR frame delivery, despite Vulkan DMA-BUF
extension support on the NVIDIA device. No zero-copy claim is made; the
implemented importer explicitly copies into an application-owned texture and
waits for GPU completion when a frame reaches it.

The tested native CEF window opened under Wayland. CEF logged that Ozone
Wayland is incompatible with Vulkan; prior Phase 0.1 evidence showed ANGLE
OpenGL ES hardware WebGL/WebGL2. This does not prove that all compositing paths
or hardware video decoding work.

## Input, scaling, and media checks

The standard native CEF window passed a deterministic local HTML probe:

- Keyboard focus and text input updated the page title.
- Ctrl+C copied `ELANDRA_KEYBOARD_PASS` to the Wayland clipboard; Ctrl+V put it
  back into the focused input.
- Resizing a floating window to 700x500 caused a page resize event; niri
  reported a 700x500 window and the page reported a 700x413 viewport.
- On HDMI-A-1 temporarily set to 1.25 scale, the page reported
  `devicePixelRatio=1.25`. The output was restored to 1.0.

Mouse click and wheel scrolling were not verified. This session had no
unprivileged pointer injection tool; `/dev/uinput` is root-owned. No fcitx or
ibus input-method service was running, so IME was unavailable. The checked-in
[`phase-0.2-interaction-probe.html`](../../tests/workloads/phase-0.2-interaction-probe.html)
provides page-side keyboard, resize, scroll, and click indicators.

Muted VP8/WebM playback passed with a generated 1920x1080, 30fps clip. The page
reported frame callbacks through frame 489 at 8.3 seconds with `readyState=4`.
Separately, `chrome://gpu` reported both “Video Decode: Hardware accelerated”
and “Compositing: Hardware accelerated”; it also reported Direct Rendering
Display Compositor disabled and Vulkan disabled. During the 1080p playback,
ten one-second NVIDIA decoder-engine samples were all 0%. The browser advertises
hardware decode support, but this run did not confirm that the active VP8 stream
used NVDEC. Zero GPU-wide utilization does not prove software decode. A separate
H.264 attempt did not reach playback; the local transfer closed before the page
became ready, so it does not establish codec unavailability. The earlier
hardware WebGL result is independent. Frame synchronization and the actual
active video decoder remain unverified. Raw measurements are in
[`phase-0.2-media.json`](../../benchmarks/phase-0.2-media.json); the deterministic
page and reproduction steps are in [`phase-0.2-video-probe.html`](../../tests/workloads/phase-0.2-video-probe.html)
and [`benchmarks/README.md`](../../benchmarks/README.md).

An ordinary native-window launch with `WAYLAND_DISPLAY` unset and `DISPLAY=:0`
did not map an XWayland window. The CEF process logged that Mesa could not open
`/usr/lib/gbm/dri_gbm.so` because permission was denied, then exited 0. This
matches the GTK4/XWayland and accelerated-OSR failures on this host. XWayland
fallback is therefore unavailable in the current Mesa setup; no permission or
sandbox restriction was relaxed to force it.

## Stripped runtime size experiment

An isolated copy of the CEF 158.0.7 runtime was tested with
`strip --strip-debug` applied only to its copied `libcef.so`. The pinned Cargo
cache and source files were unchanged. Original and stripped bundles each
included the same Elandra release executable, runtime tree, and CEF license.

| Bundle | Installed bytes | Compressed `tar.bz2` bytes |
| --- | ---: | ---: |
| Original | 1,620,163,969 | 342,268,525 |
| Stripped | 609,605,289 | 174,663,081 |

The copied `libcef.so` fell from 1,493,488,856 to 482,930,176 bytes (67.64%).
The complete package fell 62.37% installed and 48.97% compressed. Both variants
opened `about:blank` and closed cleanly in one smoke run. Window mapping took
0.667s original and 0.608s stripped in these single samples; they are not a
performance comparison. This experiment did not test renderer crashes, GPU,
network, security, or long-running behavior. Removing DWARF reduces source-level
crash diagnostics; a release policy would need matching symbols retained
separately. Raw results and reproduction instructions are in
[`phase-0.2-stripped-runtime.json`](../../benchmarks/phase-0.2-stripped-runtime.json)
and [`prototypes/stripped-runtime`](../../prototypes/stripped-runtime/README.md).

## Remaining work and verdict

- Investigate why `OnRenderProcessTerminated` was not observed and test whether
  the crashed URL can be reloaded automatically; new-page recovery is confirmed.
- Diagnose why the CEF Views toolbar and requested window size do not appear;
  no permanent chrome architecture currently passes the demonstration gate.
- Determine why CEF delivers software `OnPaint` frames on Wayland and XWayland;
  once accelerated frames arrive, measure the importer copy, synchronization,
  latency, retained texture, resize, and input behavior.
- Complete mouse, wheel scroll, IME, accessibility, active hardware decoder,
  frame synchronization, and XWayland checks after resolving the Mesa GBM
  permission failure. VP8 playback and the GPU page's
  accelerated video/compositing status passed. Keyboard, clipboard, resize, and
  fractional scale passed on the ordinary CEF path.
- Extend benchmarks to warm startup, idle CPU, first paint, JavaScript,
  scrolling/frame latency, GPU memory, and memory reclamation. The one/five/ten
  page workload and isolated stripped-runtime size experiment are complete; the
  stripped runtime still needs full reliability/security validation before use.
- Run the complete formatting, Clippy, test, and release-build gates before
  each verified milestone commit.

**Phase 0 verdict: incomplete.** Renderer host identities, separate processes,
site isolation for the controlled cross-site iframe, and effective renderer
sandboxing are now demonstrated. The Network Service's unsandboxed Linux mode
is understood as upstream behavior. Stripped runtime size is measured, and
keyboard/clipboard/resize/fractional scale checks passed. Crash notification, a
viable permanent chrome architecture, mouse/IME/accessibility and active
hardware-decoder validation, frame synchronization, XWayland fallback, OSR
accelerated-frame delivery, broader performance metrics, and stripped-runtime
reliability remain open.
