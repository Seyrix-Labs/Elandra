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

The machine provides both Wayland EGL and X11 GLX paths. This confirms host driver capability only. Native Wayland window creation is verified, but GPU compositing, WebGL/canvas/video, fractional scaling, input beyond tested keyboard navigation, and accelerated OSR interop have not been observed. No zero-copy claim is made.

## Remaining acceptance work

- Identify CEF browser, renderer, and GPU process roles; verify renderer sandboxing and site-isolation behavior.
- Test XWayland fallback and GPU compositing; validate WebGL, canvas, video, hardware decode, clipboard, keyboard focus, IME, fractional scale, resize, and rendering synchronization.
- Prototype native window embedding and accelerated OSR, and inspect whether texture transfer uses CPU readback or repeated uploads.
- Exercise mouse interaction, scrolling, invalid URLs, DNS/network failure, invalid TLS, rapid navigation, renderer crash, repeated resizing, and memory cleanup.
- Measure cold/warm start, visible window/first paint, CPU, GPU memory, scrolling/frame latency, JS, page-count scaling, and shutdown. Compare with at least one available browser under equivalent conditions; current PSS pilot is not a comparative benchmark.
- Run the reliability test matrix, orphan-process checks, and leak observations; repeat graphics/security checks after CEF updates.
- Cross-compile or build on Windows and macOS to validate the future-platform callback types and packaging path.

## Status

Phase 0 is incomplete. The prototype proves a release Rust executable can initialize the pinned CEF build, open a native Wayland window, load a real HTTPS page, run JavaScript, handle keyboard navigation, and shut down without a visible orphan process. The CEF library package script also produced and launched a self-contained local bundle. The renderer security boundary, accelerated graphics path, daily-driver input/resize coverage, comparative performance, and reliability matrix still block acceptance.
