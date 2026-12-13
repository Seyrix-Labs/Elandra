# GTK4 / CEF surface probe

Build and run on the current display backend:

```sh
cc $(pkg-config --cflags gtk4) gtk4_host.c -o gtk4-host $(pkg-config --libs gtk4)
./gtk4-host
```

The probe realizes a GTK4 top-level and prints its native surface type. On Wayland it also reads the `wl_surface` pointer through GTK's Wayland API. This is a boundary probe, not an embedding layer: CEF's Linux `cef_window_handle_t` is an `unsigned long` native window ID, so a Wayland surface pointer cannot be passed as a CEF child-window parent. Run with `GDK_BACKEND=x11` to investigate the separate XWayland/X11 embedding path.
