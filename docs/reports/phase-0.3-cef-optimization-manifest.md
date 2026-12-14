# CEF footprint and custom-build feasibility

Date: 2026-12-14

The control is CEF 158.0.7 at `8900448` (Chromium tag `158.0.8127.108`),
with cef-rs and cef-dll-sys `158.1.1+158.0.7` from Cargo.lock. Counts and PSS
below are process-level signals. Services sharing the browser process have
overlapping costs that require allocation or CPU profiling to separate.

| Component | Observed role and requirement | Runtime controls and measured impact | Build and maintenance |
| --- | --- | --- | --- |
| Browser host and Chrome UI services | Owns profiles, navigation, shell, and browser-side coordination. Phase 0.2 trace named WebUI and extension renderers. The Alloy shell needs the browser host and Views, and its custom controls are independent of the Chrome location toolbar. | Comparing the native Chrome-style baseline to the Alloy shell changes UI and browser behavior together. The 1-document median browser PSS fell from 129,246 to 121,191 KiB in the pilot. Allocation-level attribution is open. | CEF already recommends disabling background apps and browser downgrade processing. Chrome profile services are linked through Chromium and their dependencies must be reviewed individually. Removing extension plumbing can affect built-in PDF or MIME handlers. Preserve compatibility and review changes per CEF update. |
| GPU, Viz, ANGLE, Skia, and video | Presents and composites content. Hardware NVIDIA WebGL and WebGL2 passed. GPU process is required. | Native-to-Alloy 1-document GPU median fell from 135,355 to 120,197 KiB in the pilot. Driver and surface geometry, shared buffers and VRAM ownership require separate profiling. Keep GPU acceleration and GPU sandbox policy active. | Preserve the Wayland/Ozone and ANGLE graphics stack. Revisit optional backends only after equivalent driver, fallback, and web-platform validation. |
| Network Service | DNS, HTTP, TLS, and cookies. The tested pinned Linux configuration runs outside the service sandbox. Certificate failures were rejected. | 1-document native median 36,716 KiB. Startup background connections, speculation and producer-level CPU are unmeasured. A broad background-networking toggle also affects unrelated browser services and is unsuitable as a release optimization. | Keep essential networking, certificate verification, security updates, and isolation boundaries. Inventory network requests by Chromium service before changing feature-specific preferences. |
| Blink/V8, renderers, and spare renderer | Required document and JavaScript execution. The tested cross-site pair uses two sandboxed renderer PIDs. Chromium can prewarm a spare process to reduce navigation delay. | Compare the pinned `SpareRendererForSitePerProcess` experiment separately. It controls keeping a warm spare. It is independent of Chromium's site-isolation policy. See [the pinned feature declaration](https://github.com/chromium/chromium/blob/158.0.8127.108/content/public/common/content_features.cc). | Keep Blink, V8, renderer sandbox and site isolation. A default feature override has little build cost but requires regression tests for navigation, memory pressure, and cross-site process boundaries. |
| Storage and profile services | A Phase 0.2 trace showed an approximately 6.3 MiB Storage Service process. Storage semantics are required by websites. | Keep equivalent persistent profiles in release tests. Temporary profiles are appropriate for comparisons. No isolated storage CPU measurement. | Preserve cookies, quotas, IndexedDB and service workers. Removing storage implementations would change web platform behavior. |
| Tracing and diagnostic helpers | The Phase 0.2 traced run included a roughly 14.8 MiB Tracing Service. Opt-in tracing can perturb process and memory measurements. | Standard comparison harnesses leave tracing off. Source, process and navigation evidence is collected separately. | Keep diagnostics available for incident analysis. Re-evaluate linker or trace configuration only against a reproducible build. |
| Packaged resources and ELF debug information | Locale packs, ICU, V8 snapshots and CEF credits remain in the runtime. DWARF is used by external debugging tools. | Split-debug removes DWARF from the shipping ELF while keeping a matching debug file. Package size is measured separately from process PSS. | No Chromium source change. Keep source redistribution, notices and debug-file retention tied to the CEF update workflow. |

Do not promote candidate changes based on component names, source size, or the
memory cost of a single trace. Keep accessibility, required web APIs, media
compatibility and the security update path in the compatibility baseline.

## Custom CEF distribution

A clean reproduction would start with CEF commit `8900448` and Chromium tag
`158.0.8127.108`, as recorded in the CEF compatibility file. Use the upstream
automated CEF checkout with the pinned Chromium DEPS, CEF patches, depot_tools,
Clang/lld/libc++, sysroot, GN and Ninja-compatible tooling. Use a reproducible
Ubuntu 22.04 build environment or equivalent upstream-compatible container.
Record full revisions, tool packages and `args.gn` before running a build.
Compare ABI exports, generated API hashes and resource layout to the official
package, build the pinned Rust workspace, and run the same release matrix.
Changed public header APIs require matching generated bindings and version
checks. See [CEF's pinned compatibility file](https://github.com/chromiumembedded/cef/blob/8900448/CHROMIUM_BUILD_COMPATIBILITY.txt)
and [Chromium's pinned Linux build guide](https://github.com/chromium/chromium/blob/158.0.8127.108/docs/linux/build_instructions.md).

The Chromium guide lists 100 GB free as a starting point, at least 8 GB RAM
and more than 16 GB recommended. For a local CEF release build, budget
200–300 GB of scratch disk, 32–64 GiB RAM and several hours for a clean
non-component release build and tool checkout. These are planning allowances.
The 12-core Ryzen 9 5900X host has 62 GiB usable RAM. Source sync, link peak RAM
and build time have not been measured here.

Start with CEF's prescribed non-component configuration and preserve its
required GN arguments, including `enable_widevine=true` and
`optimize_webui=true`. `symbol_level`, `blink_symbol_level`, and
`v8_symbol_level` can reduce debug output at build time with a diagnostic
fidelity tradeoff. The tested symbol split gives an upstream-equivalent
runtime and keeps matching symbols. CEF's recommended
`enable_background_mode=false` and `enable_downgrade_processing=false` are
already upstream defaults for its generated config. Consider build-time
removal only after runtime profiling identifies a separable optional
component. Capture the official control's feature and license manifest first.
See [CEF's pinned GN argument logic](https://github.com/chromiumembedded/cef/blob/8900448/tools/gn_args.py).

Any custom package needs CEF's BSD license, Chromium's third-party notices and
the applicable source, attribution and redistribution terms for the actual
shipped components. Proprietary codec and CDM changes require separate
review. A custom build would need repeatable weekly upstream tracking,
expedited security fixes, and release revalidation. A full source build
requires owner approval and remains outside this feasibility pass.
