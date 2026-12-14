# Accelerated OSR prototype

The opt-in CEF path builds with the pinned DMA-BUF importer and captures
`OnPaint` / `OnAcceleratedPaint` callbacks:

```sh
cargo build -p elandra-app --release --features elandra-engine/accelerated-osr
ELANDRA_ACCELERATED_OSR=1 scripts/run-elandra.sh file:///absolute/path/to/page.html
```

It initializes a Vulkan `wgpu` device on the high-performance adapter. If CEF
calls `OnAcceleratedPaint`, the pinned `cef::osr_texture_import` helper copies
the transient frame into an application-owned texture and waits for GPU
completion. The prototype logs one callback result and retains the latest owned
texture. It does not present a window or forward input.

To inspect Vulkan DMA-BUF extension support:

```sh
python3 prototypes/accelerated-osr/probe_vulkan_dma_buf.py
```

Runtime callback results and limitations are recorded in the Phase 0.2
investigation report.

## Phase 0.3 shared-texture result

The windowless browser settings enabled OSR globally and for the browser, but
the window-info struct left `shared_texture_enabled` at its default. The
pinned CEF platform delegate selects its DMA-BUF capture path only when that
per-browser flag is set. Enabling it, with the graphics switches unchanged,
delivered a 1280×800 single-plane DMA-BUF on physical Niri/Wayland. The
NVIDIA Vulkan importer completed one copy and wait in 3,901 microseconds in
that run. The diagnostic deliberately stops importing after its first frame.

The measured interval covers consumer import and copy completion. Frame
contents, resize ordering, producer fences, and display latency remain
unmeasured. Chromium's Ozone Wayland/Vulkan warning concerns the Chromium GPU
process; the Vulkan consumer ran in Elandra. The pinned Linux path uses native
handle shared images. See [the CEF implementation](https://github.com/chromiumembedded/cef/blob/8900448/libcef/browser/osr/video_consumer_osr.cc)
and [the NVIDIA synchronization issue](https://github.com/chromiumembedded/cef/issues/4313).
