# Elandra

Elandra is a native Rust browser project using Chromium Embedded Framework (CEF). The initial Linux prototype is deliberately small while CEF's Linux windowing, sandbox, and accelerated rendering paths are validated.

## Current state

The repository currently has a minimal four-crate Cargo workspace. `elandra` starts CEF with its Linux sandbox enabled and opens one browser window. The initial prototype accepts an optional URL (`scripts/run-elandra.sh https://example.org`); Alt+Left, Alt+Right, and Ctrl+R provide basic navigation. Chromium command-line switches are rejected by the application entry point. It is not yet a daily-driver browser.

The binding is pinned to `cef = 158.1.1+158.0.7`, corresponding to CEF 158.0.7 and Chromium 158.0.8127.108. CEF artifacts are fetched by Cargo into its build cache and are not checked into Git. See [ADR-0002](docs/adr/ADR-0002-cef-distribution-and-binding.md).

## Build and run

Requirements depend on the selected CEF release. On Linux this needs Rust/Cargo, a C/C++ toolchain, CMake, Ninja, pkg-config, GTK3/GTK4-related CEF runtime libraries, and graphics drivers. No system packages are installed by this repository.

```sh
cargo build --workspace
scripts/run-elandra.sh https://example.org
```

`scripts/run-elandra.sh` adds Cargo's pinned CEF runtime directory to `LD_LIBRARY_PATH`. `scripts/package-linux.sh` creates an ignored `dist/elandra` bundle containing the executable and the matching CEF runtime. CEF binaries are large; do not put them in Git. The observed CEF window used native Wayland under niri, though its GPU path still needs work.

## Workspace

- `crates/elandra-app`: `elandra` entry point.
- `crates/elandra-core`: engine-independent URL policy and browser state.
- `crates/elandra-engine`: CEF lifecycle and callbacks.
- `crates/elandra-platform`: future OS integration.
- `docs/adr`: architecture decisions and unresolved risks.
- `docs/reports`: environment and validation records.
- `scripts`: environment and benchmark helpers.

## Security status

The prototype does not disable CEF's sandbox or TLS certificate verification. That is configuration intent, not proof that the sandbox actually initialized or that renderer restrictions are active. Do not treat this prototype as security-validated until the checks in the Phase 0 report pass.

The experimental CEF Views window can be enabled for a single run with
`ELANDRA_CEF_VIEWS=1 scripts/run-elandra.sh https://example.org`. The GTK4
surface and XWayland child-window probe is documented in
[`prototypes/gtk4-cef-host`](prototypes/gtk4-cef-host/README.md).

The accelerated OSR diagnostic path is optional and requires its build feature:

```sh
cargo build -p elandra-app --release --features elandra-engine/accelerated-osr
ELANDRA_ACCELERATED_OSR=1 scripts/run-elandra.sh file:///absolute/path/to/page.html
```

The current probe reports a software paint fallback on this Wayland/XWayland
setup; see [`prototypes/accelerated-osr`](prototypes/accelerated-osr/README.md).
