#!/usr/bin/env bash
set -eu

printf '%s\n' '== OS and kernel =='
uname -a
cat /etc/os-release
printf '%s\n' '== CPU and memory =='
lscpu
free -h
df -h .
printf '%s\n' '== Rust and build tools =='
rustc --version
cargo --version
cc --version | head -n 1
c++ --version | head -n 1
clang --version | head -n 1 || true
cmake --version | head -n 1
ninja --version
printf '%s\n' '== Session and graphics =='
printf 'XDG_SESSION_TYPE=%s WAYLAND_DISPLAY=%s DISPLAY=%s\n' "${XDG_SESSION_TYPE-}" "${WAYLAND_DISPLAY-}" "${DISPLAY-}"
ps -e -o pid,comm,args | rg 'niri|kwin_wayland|gnome-shell|sway|Hyprland|weston|Xwayland' || true
lspci -nnk | rg -A3 -i 'vga|3d|display' || true
nvidia-smi || true
glxinfo -B || true
eglinfo -B || true
vulkaninfo --summary || true
printf '%s\n' '== Linux sandbox capabilities =='
cat /proc/sys/user/max_user_namespaces || true
unshare -Ur true && printf '%s\n' 'unprivileged_user_namespace=available' || true
grep -E 'NoNewPrivs|Seccomp' /proc/self/status || true
cat /sys/kernel/security/lsm 2>/dev/null || true
