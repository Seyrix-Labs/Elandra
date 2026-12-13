# Phase 0: environment and feasibility report

Date: 2026-12-13
Status: In progress; acceptance criteria not met

## Host inventory

| Area | Observed |
| --- | --- |
| Distribution | Arch Linux rolling |
| Kernel | Linux 7.3.6-arch1-2, x86_64 |
| CPU | AMD Ryzen 9 5900X, 12 cores / 24 threads |
| Memory | 62 GiB RAM, 4 GiB swap; 54 GiB available at capture |
| Disk | 590 GiB free on the workspace filesystem |
| GPU | NVIDIA GeForce RTX 5070 Ti (GB203), proprietary NVIDIA driver 620.85.02 |
| Session | Wayland (`XDG_SESSION_TYPE=wayland`), niri compositor, `wayland-1`; XWayland `:0` is also running |
| Rust | rustc 1.100.0; Cargo 1.100.0 |
| Build tools | GCC 16.2.1, Clang 23.1.5, CMake 4.5.1, Ninja 1.13.2, Meson 1.8.2 |
| Native libraries | GTK4 4.24.2, Wayland client 1.26.0, X11 1.8, EGL 1.5, Vulkan pkg-config 1.4 |
| OpenGL | NVIDIA direct rendering; OpenGL 4.6 and OpenGL ES 3.2 |
| EGL | EGL 1.5; EGL Wayland platform reports NVIDIA OpenGL / OpenGL ES |
| Vulkan tools | `vulkaninfo` not installed; Vulkan runtime development metadata is present |
| CEF runtime | No standalone CEF SDK was preinstalled; the pinned Cargo binding fetched CEF 158.0.7 for the prototype |
| Sandbox | user namespaces enabled (`max_user_namespaces=255875`); `unshare -Ur true` succeeds; Landlock, seccomp, and Yama listed in active LSMs; current shell has `NoNewPrivs=1` |

## CEF binding and runtime

The `tauri-apps/cef-rs` project is actively maintained (1,150 commits and current release automation observed during research), supports Linux x86_64 and ARM64, and wraps generated CEF C API bindings with Rust reference-counted handle types. The crate currently reports 95.21% documented API items. Its Rust wrapper is Apache-2.0 OR MIT; CEF distribution licensing and bundled Chromium third-party notices must also be included in any redistribution.

Selected provisional pair: Rust crate `cef 158.1.1+158.0.7` and CEF `158.0.7+g8900448` / Chromium `158.0.8127.108`. The official Linux minimal package is approximately 340 MB compressed. The crate feature `sandbox` is enabled and runtime settings explicitly keep `no_sandbox` false. The pinned binding builds and runs on this host; effective renderer sandboxing remains unverified. Research references: [cef-rs](https://github.com/tauri-apps/cef-rs), [CEF general usage](https://chromiumembedded.github.io/cef/general_usage), [CEF sandbox setup](https://chromiumembedded.github.io/cef/sandbox_setup).

Archived alternatives such as `Julusian/rust-cef` are rejected: its repository was archived in 2023 and its README only tested CEF 75. C++ CEF remains upstream's primary integration API; Rust bindings are community-maintained.

## Implemented and observed

- Initialized a Git repository and four-crate Cargo workspace with the intended ownership boundaries.
- Built the `elandra` executable against the pinned CEF binding.
- Launched `https://example.com`; CEF created a browser window titled `Example Domain - Chromium`.
- Loaded a local `data:` page with HTML, CSS, and JavaScript. Its script changed the native window title to `ELANDRA_JS_OK`.
- CEF created its native window under the active niri Wayland session (`wayland-1`); the CEF log identified the Wayland Ozone platform. An XWayland diagnostic was also attempted. This confirms the observed window protocol path for this run.
- CEF launched browser, zygote, and network utility process roles. A zygote descendant showed `NoNewPrivs=1`, `Seccomp=2`, and one seccomp filter, with PID namespace mapping visible in `NSpid`. This demonstrates active isolation for that process only; a distinct renderer process was not identified in the process listing, and renderer site isolation remains unverified.
- Closing the browser window returned the application cleanly; an immediate process search found no remaining Elandra process.
- Keyboard interaction test: Tab then Enter followed an HTTPS link from a local HTML page, Alt+Left returned to the page, Alt+Right returned to the HTTPS page, and Ctrl+R reloaded it. The app has no address field yet; navigation was via a link and keyboard shortcuts.
- Elandra profile root and cache are under `$XDG_CONFIG_HOME/elandra/profile` (or `~/.config/elandra/profile`) with Unix mode `0700`. The earlier throwaway run used CEF's default `~/.config/cef_user_data`; that default profile is outside the repository and was not used by later runs.
- The Linux packaging script produced a 1.6 GiB local bundle with `$ORIGIN/cef` runtime path and CEF license. Running the bundled executable with `LD_LIBRARY_PATH`, `CEF_PATH`, and `ELANDRA_CEF_PATH` unset opened `https://example.com` and reported the page title. The generated bundle was removed after validation and is not committed.
- The CLI rejects Chromium switches; `scripts/run-elandra.sh --no-sandbox` exited with a clear error before starting CEF.
- The browser loaded a valid HTTPS site with default certificate behavior. Invalid-certificate rejection was not tested.
- `cargo fmt --all -- --check`, Clippy, tests, and release build passed after adding platform-specific CEF keyboard event callback types. Only the Linux target was compiled; Windows and macOS remain unvalidated.

## Security and graphics observations

| Check | Result |
| --- | --- |
| `no_sandbox` setting | Explicitly false; sandbox feature enabled |
| Effective sandbox | Partially observed: a zygote descendant had a seccomp filter and namespace PID mapping; renderer sandbox not confirmed |
| Browser / renderer separation | Browser and zygote / network utility processes observed; a renderer role could not be identified, so acceptance is blocked |
| Site isolation | Not measured |
| TLS validation | Valid HTTPS loaded; invalid certificate behavior not tested |
| Privileged app API surface | No JavaScript-to-native bridge is exposed |
| Remote debugging | Not enabled |
| Wayland | Native Wayland window created under niri; CEF logged the Wayland Ozone backend |
| Vulkan / GPU | CEF reported Wayland Ozone is incompatible with Vulkan. No Elandra GPU process was visible in `nvidia-smi`; acceleration is not verified |
| XWayland diagnostic | Window opened, but Mesa reported GBM driver access denied in the sandbox; hardware compositing remains unverified |
| Canvas, WebGL, video / hardware decode | Not tested |
| Fractional scale, resize, clipboard, IME, focus, synchronization | Not tested |

No security feature was weakened. The one X11 backend attempt only changed display selection; the temporary command-line diagnostic code was removed after the attempt.

## Performance pilot

The repeatable helper in `scripts/benchmark-browser.py` was used for three fresh launches of the release executable with `about:blank`, a 3-second warmup, and 8 one-second process-tree PSS samples per run. It observed:

| Metric | Result |
| --- | --- |
| Median process-tree PSS per run | 500,580 KiB; 499,734 KiB; 497,379 KiB |
| Median of the three run medians | 499,734 KiB (about 488 MiB) |
| P90 across 24 warm samples | 500,584 KiB (about 489 MiB) |
| Maximum warm sample | 500,602 KiB (about 489 MiB) |
| Process spawn call latency | about 0.3–0.4 ms; this only measures Python process creation and is not browser startup |

This is a blank-page, single-host PSS pilot for the limited prototype. It exceeds the provisional 250 MB process-tree PSS goal. No competitor, CPU, first-window, first-paint, GPU-memory, scrolling, frame-latency, JavaScript benchmark, multipage, or reclamation measurements were made. The raw samples are in `benchmarks/linux-niri-pilot.json`.

## Workspace validation

On this host, `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, and `cargo test --workspace` passed. The unit suite had six tests (three URL policy and three CLI/security argument parsing). `cargo build --workspace --release` succeeded. These checks validate the current Rust workspace, not the untested graphics and security acceptance criteria.

## UI and graphics feasibility

ADR-0003 compares Iced, Slint, egui, GTK4, custom winit/wgpu, and CEF native rendering. No UI framework has been permanently selected. GTK4 is the leading candidate for native browser chrome because it brings mature Linux accessibility and input support, subject to verifying its surface model with CEF. Accelerated CEF OSR into wgpu is the leading rendering experiment for native Wayland, subject to demonstrating DMA-BUF/external-memory import and synchronization without CPU readback or repeated uploads. The implemented prototype uses CEF's native windowed path only; it is not an OSR or zero-copy test.

The host provides NVIDIA Wayland EGL and X11 GLX paths. Native Wayland window creation and hardware WebGL/WebGL2 through ANGLE OpenGL ES are now verified by the live GPU probe below. Full GPU compositing, hardware video decode, fractional scaling, input beyond tested keyboard navigation, and accelerated OSR interop remain unverified. No zero-copy claim is made.

## Remaining acceptance work

- Identify CEF renderer process roles; verify renderer sandboxing and site-isolation behavior. GPU process evidence is now available from thread signatures, NVIDIA accounting, and render-node access.
- Test XWayland fallback, GPU compositing, video playback/hardware decode, clipboard, keyboard focus, IME, fractional scale, resize, and rendering synchronization. Canvas2D and WebGL/WebGL2 are verified on native Wayland.
- Prototype native window embedding and accelerated OSR, and inspect whether texture transfer uses CPU readback or repeated uploads.
- Exercise mouse interaction, scrolling, invalid URLs, DNS/network failure, invalid TLS, rapid navigation, renderer crash, repeated resizing, and memory cleanup.
- Measure warm start, first rendered page, idle CPU, scrolling/frame latency, JS, page-count scaling, GPU memory over time, and memory reclamation. A limited fresh-profile window/PSS comparison now exists; expand it to matched feature workloads.
- Run the reliability test matrix, orphan-process checks, and leak observations; repeat graphics/security checks after CEF updates.
- Cross-compile or build on Windows and macOS to validate the future-platform callback types and packaging path.

## Status

Phase 0 is incomplete. The prototype proves a release Rust executable can initialize the pinned CEF build, open a native Wayland window, load a real HTTPS page, run JavaScript, handle keyboard navigation, and shut down without a visible orphan process. The CEF library package script also produced and launched a self-contained local bundle. The renderer security boundary, accelerated graphics path, daily-driver input/resize coverage, comparative performance, and reliability matrix still block acceptance.

## Phase 0.1 live investigation (2026-12-13)

This section records a fresh blank-page run on the same host using the release binary, a clean temporary `XDG_CONFIG_HOME`, Wayland (`wayland-1`), and the pinned CEF 158.0.7 / Chromium 158.0.8127.108 runtime. The browser stayed open for 10 seconds before sampling. The process family was read from `/proc`, including argv, executable, PPID, `NSpid`, namespace inode links, `NoNewPrivs`, seccomp state, and `smaps_rollup`; GPU accounting came from `nvidia-smi`.

### Process and sandbox evidence

- The blank-page family had 12 processes and a summed snapshot PSS of 484,160 KiB (about 473 MiB). The browser process was 130,787 KiB PSS; the Network Service was 36,704 KiB. One zygote process was 14,732 KiB. Ten of the remaining process entries had `--type=zygote` or inherited zygote argv, including entries with PID namespace `NSpid` nesting and `Seccomp: 2`, `Seccomp_filters: 1`. Chromium process-title behavior makes argv unreliable for classifying forked renderer/GPU children; the snapshot script now labels these as ambiguous rather than calling them renderers.
- The host browser process had no seccomp filter (`Seccomp: 0`); the network utility also reported `Seccomp: 0` and explicitly carried `--service-sandbox-type=none`. Several descendants had active seccomp filters and nested PID namespaces. This is evidence of partial process isolation, not evidence that the renderer is effectively sandboxed. The privileged boundary is not accepted until renderer identity and restrictions are proven.
- No process in the observed family had a reliable `--type=renderer` or `--type=gpu-process` role string. `NoNewPrivs: 1` appeared on all observed processes. All retained the same Elandra executable path. The zygote process carries `--no-zygote-sandbox`; this is a Chromium process model detail and must not be mistaken for renderer sandbox state.
- We have not proven site isolation with controlled cross-site documents or renderer crash recovery. Effective renderer sandboxing remains a mandatory security blocker.

### GPU and OSR evidence

- Host-level `glxinfo -B` and `eglinfo -B` report NVIDIA GeForce RTX 5070 Ti / driver 620.85.02 for GLX, EGL GBM, EGL Wayland, and EGL X11, with OpenGL 4.6 and OpenGL ES 3.2. This proves host driver capability only.
- An initial Elandra process was visible in `nvidia-smi` with 28 MiB of GPU memory, but its argv was zygote-shaped and its role was not clear from that snapshot. A later controlled WebGL probe identified the sandboxed GPU process and confirms hardware WebGL; see the Phase 0.1 GPU evidence below. CEF emitted `--ozone-platform=wayland is not compatible with Vulkan`. The earlier XWayland experiment reported GBM access denied; the XWayland-specific cause is unresolved.
- The pinned CEF headers expose Linux accelerated OSR `OnAcceleratedPaint` with up to four native pixmap planes, file descriptors (usually DMA-BUF), pixel format and modifier. The CEF header says the frame handles may change and are valid only during the callback; the client must reopen them during the callback and copy their contents to a client-owned texture before the callback returns. This rules out assuming a persistent imported handle or demonstrated zero-copy. No OSR callback/import experiment has been built yet.
- Only direct CEF native window creation is demonstrated. GTK4 embedding, GTK chrome, and winit/wgpu interop have not been prototyped. The current native window is a viable Phase 0 display path, but not a browser-chrome integration result. Do not settle a permanent UI architecture yet. Next compare GTK4 chrome with the native CEF surface where the platform permits, and accelerated OSR with explicit per-frame GPU import/copy and synchronization measurements.

### Memory, package, and artifacts

- A process snapshot added `scripts/inspect-process-tree.py`, which captures command lines and executable paths, namespace identities, `NSpid`, UID/GID, `NoNewPrivs`, seccomp/filter count, per-process PSS/private/shared memory, and role hints. This snapshot's PSS sum is lower than the prior three-run median of 499,734 KiB; workloads/warmup/sample timing differed, so treat the difference as variation and do not claim a memory reduction.
- The snapshot confirms the prior PSS sum is a useful attribution measure: adding per-process proportional set sizes does not count a shared mapped page once per process. It allocates each page proportionally across all system mappings; therefore the process-family sum assigns its share without double-counting within the family. The prior pilot lacks per-process raw samples and did not meet the five-run requirement.
- The pinned official minimal archive is 339,832,832 bytes compressed and 1,612,952,405 bytes uncompressed. `Release/libcef.so` alone is 1,493,488,856 bytes (about 92.6% of uncompressed file bytes); `Resources/resources.pak` is 26,322,500 bytes; SwiftShader Vulkan is 14,945,712 bytes; ICU data is 10,824,576 bytes; locales and `CREDITS.html` account for further required runtime/licensing content. `libcef.so` is an unstripped ELF with substantial debug sections, including `.debug_line` (257.8 MB), `.debug_gnu_pubnames` (446.8 MB), `.debug_ranges` (146.6 MB), `.debug_addr` (95.8 MB), and `.debug_frame` (55.9 MB). Stripping is a plausible size experiment, but no stripped artifact was built or runtime-validated. The archive has two `.so` files with distinct names, so no same-name shared-library duplicates were found. `ldd` resolved the library on this host; its external runtime dependencies include GLib/GObject, NSS/NSPR, GIO, ATK/AT-SPI, D-Bus, CUPS, X11, GBM/DRM, Cairo/Pango, udev, ALSA, and standard system libraries. No resources were removed. The archive includes headers and build files, so the shipping bundle script currently copies more than the runtime minimum; a future allowlist requires runtime dependency and licensing validation first.
- Added `tests/workloads/phase-0-rendering.html` as a local deterministic canvas/WebGL2, scrolling, editable text, focus, and resize workload. It has not been run through the browser UI yet. Added `docs/CEF-UPDATE-WORKFLOW.md` for weekly upstream monitoring, urgent triage, pair pinning/provenance, security regression, and packaging steps.

### Reliability and acceptance status

The first 30-cycle launch/close, five-run competitor, and TLS certificate checks were added after this initial live investigation. Still not run: controlled site-isolation suite, multipage instance harness, crash recovery, first-rendered-page timing, JS/scroll/frame benchmark, GPU-memory baseline, reclamation test, or complete input matrix. After the Phase 0.1 changes, `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace` (6 unit tests passed), and `cargo build --workspace --release` all passed. Python syntax compilation passed for the benchmark and process inspection scripts. Firefox 161.0.1 and Google Chrome 158.0.8127.36 are installed.

### TLS certificate rejection

`scripts/tls-smoke.py` ran against fresh temporary profiles and recorded `benchmarks/phase-0.1-tls.json`. CEF/Chromium showed `Privacy error - Chromium` for `expired.badssl.com` (`net_error -201`, certificate date invalid), `self-signed.badssl.com` (`-202`, authority invalid), and `wrong.host.badssl.com` (`-200`, common-name/hostname mismatch). The valid `https://example.com/` control loaded `Example Domain - Chromium` with no TLS error. All four windows closed normally and profile-process checks passed. No certificate bypass flags were present. This verifies rejection for these cases on this host, not the full TLS policy surface.

### GPU hardware rendering probe

`tests/workloads/gpu-probe.html` and `scripts/gpu-smoke.py` exercise a 2D canvas readback plus WebGL and WebGL2 clear/readback and capture the unmasked renderer string. The run recorded in `benchmarks/phase-0.1-gpu.json` passed all three rendering checks. WebGL and WebGL2 both reported `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5070 Ti/PCIe/SSE2, OpenGL ES 3.2)`. `nvidia-smi` attributed 31 MiB to the live Elandra GPU process in the recorded run.

Chromium's argv still displayed the inherited zygote title, but independent role evidence identified the GPU process: it had `VizCompositorThread` and `GpuWatchdog` threads, NVIDIA GL/EGL driver mappings, open `/dev/dri/renderD128` descriptors, and matching NVIDIA process accounting. That process had `NoNewPrivs: 1`, `Seccomp: 2`, and one seccomp filter; no `--disable-gpu-sandbox` switch was present. Its PSS in the captured sample was 133,622 KiB (130.5 MiB), private memory 93,152 KiB, and shared memory 178,200 KiB. This demonstrates the sandboxed CEF GPU process can access the NVIDIA render node on the native Wayland path.

The Wayland Vulkan warning and successful ANGLE OpenGL ES path show Vulkan is not required for hardware WebGL here. The probe does not prove every GPU compositing path or hardware video decode, and it does not resolve why the earlier XWayland GBM access failed. Scrolling/frame synchronization, video playback/decode, and compositor-level GPU diagnostics remain outstanding.

**Phase 0.1 verdict: blocked.** Renderer sandboxing and site isolation, viable integrated chrome, input verification, broader comparative benchmark coverage, full renderer/utility memory attribution, and reliability checks beyond launch/close remain open. TLS rejection for the three tested invalid certificate types and hardware WebGL/WebGL2 are demonstrated. Continue executable work against remaining Phase 0 gates; do not enter Phase 1. Reproduce the current process snapshot with:

```sh
XDG_CONFIG_HOME="$(mktemp -d)/config" scripts/run-elandra.sh about:blank
# In another terminal, while the window remains open:
python3 scripts/inspect-process-tree.py <browser-pid> --output /tmp/elandra-process.json
nvidia-smi
```

### Automated lifecycle and comparative startup/PSS sample

An automated harness was added at `scripts/lifecycle-smoke.py`. It locates each browser's mapped top-level niri window by PID, closes that exact window through niri, waits for graceful process exit, samples process-family PSS after a fixed interval, and checks for remaining processes using the per-run profile. Results are in `benchmarks/phase-0.1-lifecycle.json` and `benchmarks/phase-0.1-chrome-lifecycle.json`.

Both runs used the same Arch/niri Wayland session (niri 26.04, build `8ed0da4`), Linux 7.3.6-arch1-2, NVIDIA RTX 5070 Ti / driver 620.85.02, `about:blank`, one browser at a time, a fresh temporary profile per run, a 1-second settle before PSS, native window mapping as the startup endpoint, and graceful niri close. Elandra used CEF 158.0.7 / Chromium 158.0.8127.108 (30 runs); the competitor was Google Chrome 158.0.8127.36 (5 runs), with `--no-first-run`, `--no-default-browser-check`, and explicit Wayland Ozone. OS page cache was not flushed, so these are fresh-profile launches rather than fully cold system starts. Chrome includes production browser chrome and its identifiable GPU/renderer children; Elandra is a minimal CEF window with no browser chrome, and Elandra GPU acceleration was not established. Treat the result as an explicitly limited comparative baseline, not an equivalent-feature performance ranking.

| Metric | Elandra | Google Chrome |
| --- | ---: | ---: |
| Runs | 30 | 5 |
| Process start to niri window median | 0.599 s | 0.661 s |
| P90 process start to niri window | 0.603 s | 0.663 s |
| Process-family PSS median, 1 second after window map | 489,857 KiB (478.4 MiB) | 360,539 KiB (352.1 MiB) |
| P90 process-family PSS | 492,693 KiB (481.1 MiB) | 362,552 KiB (354.1 MiB) |
| Close request to browser process exit median | 0.072 s | 0.072 s |
| Runs with profile processes remaining after close | 0/30 | 0/5 |

Elandra's role-hint median PSS was 127.1 MiB in the browser/launcher process, 35.8 MiB in the identified Network Service, and 315.4 MiB across ten ambiguous zygote-shaped/forked-child processes. Those ten are not a verified renderer/GPU split. Chrome showed medians of 108.8 MiB in a GPU process, 92.2 MiB across six renderer-hinted processes, 25.1 MiB in Network Service, and 20.6 MiB in three zygote-shaped children. The raw JSON contains per-run role counts and PSS/private/shared totals.

These runs verify 30/30 Elandra and 5/5 Chrome niri launch/close cycles, with no profile-related orphan detected. They do not exercise crash recovery or prove all descendants are gone when a process loses its profile argument. PSS is a single sample after one second, so the measurements are not warm idle steady-state memory. The 250 MiB exploratory target remains unmet by Elandra in this workload.
