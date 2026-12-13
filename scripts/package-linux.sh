#!/usr/bin/env bash
set -eu

workspace_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cargo build --workspace --release --manifest-path "$workspace_root/Cargo.toml"
binary="$workspace_root/target/release/elandra"
cef_library="$(find "$workspace_root/target/release/build/cef-dll-sys" -type f -path '*/out/cef_linux_x86_64/libcef.so' -print -quit)"
if [[ ! -x "$binary" || -z "$cef_library" ]]; then
  printf 'The release executable or CEF runtime was not built\n' >&2
  exit 1
fi

cef_dir="$(dirname "$cef_library")"
bundle="$workspace_root/dist/elandra"
cef_archive="$(find "$workspace_root/target/release/build/cef-dll-sys" -type f -name 'cef_binary_*_linux64_minimal.tar.bz2' -print -quit)"
if [[ -z "$cef_archive" ]]; then
  printf 'CEF distribution archive is missing; cannot include its license\n' >&2
  exit 1
fi
license_entry="$(tar -tjf "$cef_archive" | rg '/LICENSE.txt$' | head -n 1)"
if [[ -z "$license_entry" ]]; then
  printf 'CEF distribution license was not found in %s\n' "$cef_archive" >&2
  exit 1
fi
if [[ -e "$bundle" ]]; then
  printf 'Bundle destination already exists: %s\n' "$bundle" >&2
  exit 2
fi
mkdir -p "$bundle/cef"
cp "$binary" "$bundle/elandra"
cp -a "$cef_dir/." "$bundle/cef/"
tar -xjf "$cef_archive" -O "$license_entry" > "$bundle/CEF-LICENSE.txt"
printf 'Bundled Elandra and CEF runtime in %s\n' "$bundle"
printf 'Run with: %s/elandra [URL]\n' "$bundle"
