# ADR-0005: Performance measurement methodology

- Status: Proposed
- Date: 2026-12-13

## Context

Browser performance depends on hardware, driver, compositor, workload, profile, feature set, cache state, and background processes. A shell-only prototype is not comparable to a fully configured browser without qualification.

## Alternatives

- One-off stopwatch and RSS observations.
- Repeated launches with synchronized workloads and process-tree PSS collection.
- Browser benchmarks alone without startup or memory workload measurements.

## Decision

Record machine/software/backend details, use identical URLs and profile conditions, repeat cold and warm runs, and report medians plus p90/p95 where sample size allows. Measure first window, first rendered content, idle CPU, process-tree PSS, GPU memory where measurable, interaction/frame latency, workload scaling, reclamation, and shutdown. Separate Elandra shell overhead from CEF child processes. Compare other browsers only with their exact versions/configuration and disclose feature differences.

## Consequences

Results are reproducible only when scripts, workloads, versions, and environment are saved with each report. Wayland/XWayland and GPU backends must be recorded.

## Unresolved risks

- GPU memory accounting and frame-latency tools vary by driver and compositor.
- Cold-cache control is difficult without privileged cache dropping; use fresh profiles and state the limits.
- Provisional targets need realistic product baselines.
