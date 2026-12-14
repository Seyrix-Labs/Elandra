#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  "") bundle_name=elandra ;;
  --split-debug) bundle_name=elandra-split-debug ;;
  *) printf 'Usage: %s [--split-debug]\n' "$0" >&2; exit 2 ;;
esac
if (( $# > 1 )); then
  printf 'Usage: %s [--split-debug]\n' "$0" >&2
  exit 2
fi

workspace_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bundle="$workspace_root/dist/$bundle_name"
artifacts="$(
  cargo build --locked --workspace --release --message-format=json \
    --manifest-path "$workspace_root/Cargo.toml" |
  python3 -c '
import json
import pathlib
import sys

binaries = set()
cef_libraries = set()
for line in sys.stdin:
    message = json.loads(line)
    if message["reason"] == "compiler-artifact" and message.get("executable"):
        if message["target"]["name"] == "elandra":
            binaries.add(message["executable"])
    if message["reason"] == "build-script-executed" and "#cef-dll-sys@" in message["package_id"]:
        for link in message["linked_paths"]:
            library = pathlib.Path(link.removeprefix("native=")) / "libcef.so"
            if library.is_file():
                cef_libraries.add(str(library))
if len(binaries) != 1 or len(cef_libraries) != 1:
    sys.exit("Cargo did not report exactly one Elandra release binary and CEF library")
print(binaries.pop())
print(cef_libraries.pop())
'
)"
mapfile -t selected_artifacts <<< "$artifacts"
binary="${selected_artifacts[0]}"
cef_library="${selected_artifacts[1]}"
cef_dir="$(dirname "$cef_library")"

if [[ -e "$bundle" ]]; then
  printf 'Bundle destination already exists: %s\n' "$bundle" >&2
  exit 2
fi
cef_archive="$(find "$(dirname "$cef_dir")" -maxdepth 1 -type f -name 'cef_binary_*_linux64_minimal.tar.bz2' -print -quit)"
if [[ -z "$cef_archive" ]]; then
  printf 'CEF distribution archive is missing; cannot include its license\n' >&2
  exit 1
fi
archive_root="$(basename "$cef_archive" .tar.bz2)"
mkdir -p "$(dirname "$bundle")"
staging="$(mktemp -d "$(dirname "$bundle")/.package.XXXXXX")"
trap 'rm -rf -- "$staging"' EXIT
runtime="$staging/runtime"
mkdir -p "$runtime/cef"
cp "$binary" "$runtime/elandra"
cp -a "$cef_dir/." "$runtime/cef/"
tar --extract --bzip2 --occurrence --file "$cef_archive" --directory "$runtime" \
  --strip-components=1 "$archive_root/LICENSE.txt" "$archive_root/CREDITS.html"
mv "$runtime/LICENSE.txt" "$runtime/CEF-LICENSE.txt"
mv "$runtime/CREDITS.html" "$runtime/CEF-CREDITS.html"
cp "$workspace_root/LICENSE" "$runtime/ELANDRA-LICENSE.txt"

if [[ "$bundle_name" == elandra-split-debug ]]; then
  symbols="$staging/symbols"
  mkdir "$symbols"
  build_id() {
    LC_ALL=C readelf -n "$1" | awk '/Build ID:/ { print $3 }'
  }

  original_id="$(build_id "$cef_library")"
  original_sha="$(sha256sum < "$cef_library")"
  objcopy --only-keep-debug "$cef_library" "$symbols/libcef.so.debug"
  strip --strip-debug "$runtime/cef/libcef.so"
  objcopy --add-gnu-debuglink="$symbols/libcef.so.debug" "$runtime/cef/libcef.so"

  if [[ ! "$original_id" =~ ^[0-9a-f]+$ ||
        "$(build_id "$runtime/cef/libcef.so")" != "$original_id" ||
        "$(build_id "$symbols/libcef.so.debug")" != "$original_id" ]]; then
    printf 'CEF runtime and debug-file build IDs do not match\n' >&2
    exit 1
  fi

  {
    printf 'CEF distribution: %s\n' "$(basename "$cef_archive")"
    printf 'Elandra build ID: %s\n' "$(build_id "$runtime/elandra")"
    printf 'libcef.so build ID: %s\n' "$original_id"
    printf 'Original libcef.so SHA-256: %s\n' "${original_sha%% *}"
    printf 'Runtime and debug-file SHA-256:\n'
    printf '%s  cef/libcef.so\n' "$(sha256sum < "$runtime/cef/libcef.so" | cut -d ' ' -f 1)"
    printf '%s  libcef.so.debug\n' "$(sha256sum < "$symbols/libcef.so.debug" | cut -d ' ' -f 1)"
  } > "$runtime/CEF-SYMBOLS.txt"
  cp "$runtime/CEF-SYMBOLS.txt" "$symbols/CEF-SYMBOLS.txt"
  cp "$runtime/CEF-LICENSE.txt" "$runtime/CEF-CREDITS.html" "$symbols/"
  # Publish both directories together so a failed run leaves neither behind.
  mv -T --no-clobber "$staging" "$bundle"
  if [[ -d "$staging" ]]; then
    printf 'Bundle destination already exists: %s\n' "$bundle" >&2
    exit 2
  fi
  printf 'Runtime: %s/runtime\nDebug symbols: %s/symbols\n' "$bundle" "$bundle"
else
  mv -T --no-clobber "$runtime" "$bundle"
  if [[ -d "$runtime" ]]; then
    printf 'Bundle destination already exists: %s\n' "$bundle" >&2
    exit 2
  fi
  printf 'Bundled Elandra and CEF runtime in %s\n' "$bundle"
fi
