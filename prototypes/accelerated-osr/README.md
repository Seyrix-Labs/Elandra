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
