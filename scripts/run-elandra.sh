#!/usr/bin/env bash
set -eu

workspace_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build_profile="${ELANDRA_BUILD_PROFILE:-release}"
case "$build_profile" in
  debug|release) ;;
  *) printf 'ELANDRA_BUILD_PROFILE must be debug or release\n' >&2; exit 2 ;;
esac

binary="$workspace_root/target/$build_profile/elandra"
cef_library="$(find "$workspace_root/target/$build_profile/build/cef-dll-sys" -type f -path '*/out/cef_linux_x86_64/libcef.so' -print -quit)"
if [[ ! -x "$binary" || -z "$cef_library" ]]; then
  printf 'Build Elandra first with cargo build --workspace --%s\n' "$build_profile" >&2
  exit 2
fi
cef_dir="$(dirname "$cef_library")"
export LD_LIBRARY_PATH="$cef_dir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ELANDRA_CEF_PATH="$cef_dir"
exec "$binary" "$@"
