# Browser benchmarks

`../scripts/benchmark-browser.py` samples process-tree PSS for repeated manual sessions. It does not claim first-paint time, idle CPU, GPU memory, frame latency, or a complete competitor comparison.

For automated niri lifecycle samples, run `../scripts/lifecycle-smoke.py`. It starts one instance at a time with a new temporary profile, measures process start to niri window mapping and graceful close to process exit, samples process-family PSS after a fixed settle interval, and checks for surviving processes that retain the profile path. A command may use `{profile}` as a placeholder for its run-specific temporary directory. For example:

```sh
../scripts/lifecycle-smoke.py --runs 5 --output chrome.json -- \
  google-chrome-stable '--user-data-dir={profile}/chrome' \
  --no-first-run --no-default-browser-check --ozone-platform=wayland about:blank
```

Window mapping is a visible native window milestone, not first rendered content. The runner does not measure warm startup, JS, video decode, GPU memory, or frame latency. The JSON stores every raw run and labels process roles from `/proc` command-line hints; Chromium's zygote title behavior can leave renderer/GPU children ambiguous. Do not compare browsers without noting UI, process, GPU, and feature differences. Record browser versions, profile state, page workload, protocol, driver, run count, median, and percentile values alongside each dataset.

For live invalid-certificate checks, `../scripts/tls-smoke.py` tests expired, self-signed, and hostname-mismatched certificates plus a valid HTTPS control. It records visible Chromium titles and CEF TLS net errors in `../benchmarks/phase-0.1-tls.json`; it does not bypass certificate validation.

For a hardware rendering probe, `../scripts/gpu-smoke.py` opens `../tests/workloads/gpu-probe.html`, captures Canvas2D/WebGL/WebGL2 results, Chromium thread/namespace/seccomp evidence, mapped graphics libraries, render-node descriptors, and per-process NVIDIA memory accounting. It writes `../benchmarks/phase-0.1-gpu.json`. It does not test video decoding, full compositor acceleration, or frame latency.

Phase 0.2 lifecycle snapshots now include each process's argv, thread names,
namespace/security state, PSS, private dirty, anonymous, and shared-memory
figures. Role labels that depend on inherited zygote argv remain explicitly
ambiguous; compositor-thread and render-node evidence is included. The five-run
blank-page comparison is in `phase-0.2-elandra-blank.json` and
`phase-0.2-chrome-blank.json`, with methodology and patch-version limits in the
Phase 0.2 investigation report.

For matched one, five, and ten document workloads, run
`../scripts/page-count-benchmark.py --runs 5 --settle-seconds 1.5`. It serves a
top-level page and cross-origin loopback frames, waits for every page to load,
then records mapped-window/page-ready timing and raw process-role memory. Each
run gets a fresh Elandra or Chrome profile; profiles are removed after clean
shutdown. The saved dataset is `phase-0.2-page-count.json`. This still does not
measure first paint, CPU idle, JavaScript, frame latency, GPU VRAM, or memory
reclamation.

For a local VP8 playback check, copy
`../tests/workloads/phase-0.2-video-probe.html` beside a generated clip outside
the repository:

```sh
mkdir -p /tmp/elandra-video
cp ../tests/workloads/phase-0.2-video-probe.html /tmp/elandra-video/
ffmpeg -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 12 \
  -c:v libvpx -deadline realtime -cpu-used 8 -b:v 1200k \
  -y /tmp/elandra-video/clip.webm
python3 -m http.server 8770 --bind 127.0.0.1 --directory /tmp/elandra-video
```

In another terminal, open
`http://127.0.0.1:8770/phase-0.2-video-probe.html?src=clip.webm` with Elandra.
The page title reports video-frame callbacks and dimensions. Check
`chrome://gpu` for Chromium's advertised Video Decode status and sample
`nvidia-smi dmon -s u -d 1` during playback; capability status alone does not
prove that a given clip used hardware decode. The Phase 0.2 observations are in
`phase-0.2-media.json`.

## Phase 0.3 configuration comparisons

After installing the Niri rules in [the test guide](../tests/README.md), compare
the native window to the Alloy shell, then the unstripped and split-debug
distributions using the same native window:

```sh
python scripts/page-count-benchmark.py --compare alloy --runs 5 --settle-seconds 1.5 --output alloy.json
python scripts/page-count-benchmark.py --compare split-debug --elandra dist/elandra/elandra --runs 5 --settle-seconds 1.5 --output package.json
```

The workspace stays in the background. Window mapping is Niri's first
registered window and page readiness is the all-documents title marker. The
page also publishes Chromium Paint Timing when available. Missing paint
samples are recorded explicitly. Idle CPU sums user and system ticks from
processes present at both boundaries and uses one logical core as 100%.
Document counts refer to the top-level page and its cross-site frames.

### Nested presentation and reclamation probes

The Phase 0.3 report also records paired trials in a private 1280×800 Niri
window running over Xvfb. CEF used Wayland with Mesa EGL in this test setup.
The output is a nested display and remains independent of the physical
monitor.

- For scrolling, open
  `tests/workloads/phase-0.3-scroll-probe.html` in each native-window bundle.
  Move the pointer to (400, 300) in the private Xvfb display. Send one XTest
  wheel-down step and sample the (20, 300) output pixel until it changes
  from red to green. Record the time before input injection and the time
  after the first changed sample. The title reports document scroll distance
  and scroll-handler-to-rAF time.
- For reclamation, serve a copy of `page-count-root.html` alongside
  `page-count-child.html`. Add a same-origin `fetch('/reclaim')` to the root's
  script. Hold that response until the all-documents marker appears, 0.8 s
  of settling elapses, and the initial process snapshot is saved. Return HTTP
  204, remove all `iframe` nodes when the fetch completes, and sample family
  PSS again 2.5 s after the root title reports completion. The one-document
  case controls for the extra request and timer cost. Record Paint Timing
  before releasing the response.
