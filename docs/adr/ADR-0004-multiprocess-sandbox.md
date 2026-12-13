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

## Threat model and unresolved risks

The browser process and utility services handle renderer requests; the Network Service is unsandboxed on this Linux configuration. A Network Service compromise therefore has broader same-user access than a compromised renderer. Renderer and GPU processes have active seccomp filters and Chromium namespace restrictions in the observed run. A `chrome://crash` renderer failure left the browser window alive and a subsequent local navigation created a working renderer context. The registered `OnRenderProcessTerminated` callback was not observed, so crash notification and automatic retry remain unverified. Crash reporting and safe profile directory policies are not yet implemented.

## Phase 0.2 evidence

CEF renderer callbacks and Chromium trace timestamps were correlated with host
`/proc` records. A controlled `localhost` page and `127.0.0.1` cross-site iframe
ran in distinct host renderer PIDs and distinct PID namespace inodes. Both
reported `NoNewPrivs: 1`, `Seccomp: 2`, one filter, zero effective capabilities,
and a single-entry UID/GID map for host ID 1000. The renderer callbacks report
namespace-local PID 1; CEF trace process metadata provides host PIDs for joining
to `/proc`. Do not infer role from zygote-shaped argv alone.

Chromium's Linux zygote bootstrap temporarily has `CAP_SYS_ADMIN` in an
unprivileged user namespace whose only UID/GID mapping is host ID 1000. The
observed renderer children have no effective capabilities and active seccomp
filters. This is distinct from granting host-level capability to page code.

The Network Service reports `--service-sandbox-type=none` and `Seccomp: 0`.
Chromium's published process sandbox matrix lists its Linux Network Service as
unsandboxed, so this is expected upstream behavior for the pinned platform, not
evidence of a CEF integration bug. This leaves the network service less isolated
than renderers and the GPU process. Track this upstream behavior and preserve
renderer isolation and TLS validation. Do not enable unsupported sandbox modes
or claim the Network Service is sandboxed.
