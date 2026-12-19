# Elandra development guide

## Architecture

- `elandra-app` owns the executable entry point and top-level lifecycle.
- `elandra-core` owns browser state and policy independent of CEF.
- `elandra-engine` owns CEF initialization, subprocess dispatch, callbacks, and browser lifecycle.
- `elandra-platform` owns operating-system integration. Keep platform APIs out of core.
- Keep CEF types behind `elandra-engine` interfaces where practical.

## Coding standards

- Use Rust 2024, rustfmt, structured errors, and clear resource ownership.
- Prefer bounded channels if cross-thread messaging is introduced; do not block latency-sensitive UI or CEF threads.
- Do not add async runtimes without a documented requirement.
- Keep dependencies exact-pinned or lockfile-pinned; document browser-engine upgrades.
- Do not commit CEF distributions, build output, local profiles, secrets, or machine-specific settings.

## Unsafe Rust and FFI

- Keep unsafe blocks small and adjacent to the foreign call they justify.
- Every unsafe block must state its safety invariants, including pointer validity, thread affinity, lifetime, and CEF reference ownership as applicable.
- Do not pass borrowed Rust data to CEF when CEF may retain it; clone/retain according to cef-rs ownership wrappers.
- CEF callbacks must obey the documented CEF thread model. UI-thread-only operations must be posted to CEF's UI task runner.

## Security

- Never ship `--no-sandbox`, disabled web security, ignored certificate errors, or unrestricted remote debugging.
- Keep TLS verification enabled and use Chromium's process isolation and site isolation defaults.
- Treat renderer content as hostile. Do not expose privileged application APIs without a reviewed origin and capability model.
- Keep profile directories user-owned and use restrictive permissions.
- Track CEF stable releases and Chromium security releases; assess updates promptly and record the pinned CEF/Chromium pair and update date.
- Review CEF and Chromium stable/security release feeds at least weekly; triage high/critical Chromium security fixes as soon as upstream publishes them, and ship a validated CEF/binding update promptly. Re-run sandbox, HTTPS, rendering, and lifecycle checks for each engine update.
- Confirm subprocess roles, sandbox initialization, and sandbox restrictions empirically before calling the browser secure.

## Tests and performance

- Run `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace`, and `cargo build --workspace --release` for changes that affect the workspace.
- Benchmark equivalent websites with clean/equivalent profiles and record hardware, compositor, protocol, browser versions, repetitions, medians, and percentiles.
- Separate Elandra shell overhead from Chromium process-tree memory and label feature differences in comparisons.
- Never report inferred or unmeasured performance as a result.

## Documentation and commits

- Document architecture choices and unresolved risks in ADRs before treating them as settled.
- Keep build, run, security, packaging, and benchmark steps reproducible.
- Use Conventional Commits: `feat:`, `fix:`, `docs:`, `perf:`, `test:`, `build:`, `refactor:`, `chore:`.
- Make commits at independently reviewed milestones; do not commit a failing or unverified milestone.

## Continuous Git synchronization

- Every meaningful code, configuration, documentation, test, or architectural change must be committed and automatically pushed to the official Elandra GitHub repository.
- Do not wait until an entire development phase is complete before pushing.
- Create small, logical, independently verifiable commits and use Conventional Commits.
- Run relevant formatting, linting, compilation, and tests before committing.
- Push immediately after each verified commit.
- Use dedicated development branches for experimental or incomplete implementations. Keep `main` stable and buildable.
- Never commit secrets, credentials, browser profiles, generated binaries, CEF distributions, or machine-specific configurations.
- Never force-push or rewrite published history without explicit approval.
- If a push fails, investigate the cause, preserve local changes, and retry when safe.
- Routine commits and pushes to the official Elandra repository are authorized; do not ask for approval.
- Before ending or pausing a development session, ensure all safe, meaningful changes are committed and pushed.
