# ADR-0002: CEF distribution and Rust binding

- Status: Proposed, pinned for the first prototype
- Date: 2026-12-13

## Context

CEF is a large, versioned browser runtime. Bindings need to track CEF's evolving C API and keep reference counting and ABI details maintainable.

## Alternatives

- `tauri-apps/cef-rs` maintained Rust bindings with generated CEF API wrappers.
- Archived `Julusian/rust-cef` and older forks.
- Hand-written CEF FFI or a C++ shim.
- Other CEF bindings with narrower platform or maintenance support.

## Decision

Pin crates.io `cef = 158.1.1+158.0.7` with sandbox support. This maps to official Linux CEF 158.0.7 / Chromium 158.0.8127.108. The upstream project reports Linux x86_64 and ARM64 support and is actively developed. Keep the selection proposed until compile, run, API coverage, sandbox, and packaging checks pass.

## Consequences

The Rust wrapper is Apache-2.0 OR MIT; the bundled CEF runtime has its own BSD-style license and third-party notices. Cargo may download a roughly 340 MB Linux minimal distribution. Update the binding and CEF pair together and retain checksums/build provenance.

## Unresolved risks

- Binding release cadence and full API coverage need continued review.
- This pin is current at initialization only; Chromium security updates can supersede it.
- Review CEF and Chromium stable/security feeds weekly, triage high/critical security fixes immediately, update the CEF binary and Rust binding together, and rerun runtime/sandbox/HTTPS checks before release.
- `cef-rs`'s `sandbox` feature and `no_sandbox = false` do not by themselves prove kernel sandbox activation.
- Linux CEF windowing and accelerated OSR compatibility need host testing.
