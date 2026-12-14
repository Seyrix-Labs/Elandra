# Stripped CEF runtime experiment

The Phase 0.2 experiment copied the pinned CEF 158.0.7 Linux runtime, applied
`strip --strip-debug` to the copied `libcef.so`, and packaged the original and
stripped copies with the same Elandra release executable and CEF license. The
Cargo cache and source runtime were left untouched.

| Bundle | Installed bytes | `tar.bz2` bytes |
| --- | ---: | ---: |
| Original | 1,620,163,969 | 342,268,525 |
| Stripped | 609,605,289 | 174,663,081 |

The copied library fell from 1,493,488,856 to 482,930,176 bytes. The measured
bundle saved 62.37% installed and 48.97% compressed. Both original and stripped
bundles opened `about:blank` and exited cleanly in one smoke run. Their single
window-mapping samples (0.667 s and 0.608 s) are not a performance comparison.

## Reproduction outline

Build the pinned release first, then locate the CEF output and make a copy of
its runtime directory. Apply `strip --strip-debug` only to the copy:

```sh
cef_dir="$(find target/release/build/cef-dll-sys -type d -name cef_linux_x86_64 -print -quit)"
cp -a "$cef_dir" /tmp/cef-stripped-test
strip --strip-debug /tmp/cef-stripped-test/libcef.so
```

For a launch check, use the release executable with both
`LD_LIBRARY_PATH=/tmp/cef-stripped-test` and
`ELANDRA_CEF_PATH=/tmp/cef-stripped-test`. The resource directory must stay
beside the stripped library because CEF locates ICU and other runtime data
there. Package with the normal release executable and CEF license, and compare
the complete bundles using the same compression settings.

Raw measurements are in
[`phase-0.2-stripped-runtime.json`](../../benchmarks/phase-0.2-stripped-runtime.json).
Removing DWARF makes installed and compressed packages much smaller, but it
also removes source-level debug data from the runtime library. A distribution
decision still needs repeated lifecycle, security, graphics, crash, and
long-running-session validation, plus a policy for retaining matching symbols.

## Phase 0.3 split-debug package

Run `scripts/package-linux.sh --split-debug` with GNU binutils installed.
The script builds the locked release and stages the copies before publishing:

- `dist/elandra-split-debug/runtime/` contains the executable, CEF libraries
  and resources, licensing files, and Chromium third-party credits.
- `dist/elandra-split-debug/symbols/` contains the matching CEF debug ELF,
  manifest, and CEF notices.

The runtime and symbol file carry the same ELF build ID. The runtime's
`.gnu_debuglink` identifies the companion file and includes its CRC. Verify the
SHA-256 values in `CEF-SYMBOLS.txt` before using symbols. For GDB, place
`libcef.so.debug` beside `libcef.so` on a diagnostic copy or install it in the
debug directory under `.build-id/ID_PREFIX/ID_REST.debug`. Keep the symbol
directory outside the distributed runtime archive. The original Cargo CEF
archive and extracted runtime are preserved.

Run `scripts/package-linux.sh` to build an unstripped comparison package.
For byte-reproducible GNU tar and Zstandard archives from the same build
outputs and tool versions, use the same timestamps, archive root, and options:

```sh
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner \
  -cf - -C dist/elandra-split-debug/runtime . | zstd -q -19 -T1 > dist/elandra-runtime.tar.zst
```
