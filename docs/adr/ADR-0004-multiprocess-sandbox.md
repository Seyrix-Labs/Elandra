# ADR-0004: Multiprocess architecture and sandboxing

- Status: Proposed
- Date: 2026-12-13

## Context

Untrusted web content must run outside the browser's privileged application process. CEF/Chromium uses separate browser, renderer, GPU, and service processes and offers Linux namespace/seccomp sandboxing.

## Alternatives

- CEF's Chromium sandbox with user namespaces and seccomp.
- CEF's setuid sandbox helper where distribution policy permits.
- Disable the sandbox (rejected for shipping).
- Additional OS-level containment around CEF (defense in depth, not a CEF sandbox substitute).

## Decision

Keep CEF sandbox enabled, dispatch subprocess command lines through the same executable, and preserve Chromium defaults for process/site isolation and TLS. No `--no-sandbox`, web-security weakening, certificate bypass, or remote debugging is accepted. Verify process roles and effective sandbox restrictions empirically.

## Consequences

Sandbox availability varies by kernel, container, distribution, and packaging. Startup must fail closed or clearly report when required isolation cannot be established.

## Unresolved risks

- Whether user namespaces and seccomp are active for each CEF child process.
- Chromium site-isolation behavior and process locking require runtime inspection.
- Crash reporting and safe profile directory policies are not yet implemented.
