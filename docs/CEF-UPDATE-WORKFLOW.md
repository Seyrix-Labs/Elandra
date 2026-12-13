# CEF and Chromium update workflow

CEF updates are browser security updates and must be handled as a paired runtime and binding change.

## Monitoring and triage

1. Weekly, review the CEF project release/download feed and Chromium stable and security release announcements. Record the check date, release numbers, advisory links, severity, and whether the selected CEF pair includes each fix.
2. Triage high and critical Chromium fixes as soon as upstream publishes them. Check CEF release notes and binary availability; do not assume a Chromium fix is present until CEF's embedded Chromium revision is confirmed.
3. For an emergency fix, open an update branch immediately, record the affected Chromium issue/CVE and exposure, and prioritize a compatible CEF binary and `cef` binding release. Do not ship an unverified local CEF rebuild as a normal update.

## Pinning and provenance

1. Select a CEF stable/security package and its exact cef-rs crate version. Confirm the crate's `cef` and `cef-dll-sys` versions support the same CEF C API and platform ABI.
2. Update the exact version in `[workspace.dependencies]`, then regenerate `Cargo.lock` with the reviewed toolchain. Keep the CEF and Chromium versions, CEF commit, archive URL, archive checksum, and update date in the Phase 0 report and ADR-0002.
3. Preserve the upstream CEF license, Chromium third-party notices, and bundled resource set. Review package contents before any size reduction.

## Build and regression gate

For Linux, build debug and release, then run the documented launcher with a clean profile. Record the full process family, executable paths, argv, PID namespaces, `NoNewPrivs`, `Seccomp`, `Seccomp_filters`, open device nodes, and GPU process evidence. Confirm the renderer and utility roles from reliable process instrumentation rather than a potentially stale process title.

Re-run valid HTTPS and expired, self-signed, and hostname-mismatched certificate cases; site-isolation checks using controlled cross-site pages; WebGL/WebGL2, canvas, compositing, media decode, input, resize, crash recovery, and repeated shutdown checks. Never pass `--no-sandbox`, ignore certificate errors, weaken web security, or disable the GPU sandbox to make a check pass.

Run `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace`, and `cargo build --workspace --release`. Record toolchain, kernel, compositor/protocol, driver, profiles, raw samples, medians and percentiles. Run the lifecycle and comparative benchmark scripts after each update. Keep unresolved failures as release blockers.

## Packaging and release

Rebuild the Linux package from the pinned archive, preserve licensing/notices and required locale/resource data, test with CEF environment variables unset, and verify runtime dependencies with `ldd`/`readelf`. Keep generated bundles outside Git. Publish the CEF/Chromium pair, update date, archive checksum, test evidence, known limitations, and rollback instructions with the release. For emergency updates, maintain a rollback package only when it does not reintroduce an actively exploited vulnerability; otherwise hold the affected release until a fixed, validated pair is available.
