# ADR-0001: Rust and CEF architecture

- Status: Proposed
- Date: 2026-12-13

## Context

Elandra needs a native, maintainable, multiprocess browser using Rust while retaining current Chromium web compatibility. An engine-independent core is needed to keep policy and browser state testable without CEF types.

## Alternatives

- Rust application with Chromium Embedded Framework.
- Rust application embedding a system WebView or using Electron/Tauri.
- Implement or adopt another browser engine.

## Decision

Use Rust for the application and CEF for rendering. Keep application entry, engine-independent core, CEF integration, and OS integration in separate workspace crates. This is a proposed architecture until a runnable browser and lifecycle are verified.

## Consequences

CEF provides Chromium multiprocess rendering and GPU capabilities, but adds a large binary distribution, C/C++ ABI boundaries, licensing and redistribution duties, and a security-update obligation. Rust improves application-side memory safety but does not make unsafe FFI or CEF callbacks safe automatically.

## Unresolved risks

- Whether the selected Linux CEF build supports native Wayland or only X11/XWayland.
- Whether Linux sandboxing initializes and remains effective under target deployment conditions.
- Whether accelerated OSR is usable without CPU readbacks on NVIDIA and other supported GPUs.
- Packaging and update ownership for CEF binaries.
