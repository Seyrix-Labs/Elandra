#include <gtk/gtk.h>
#include <gdk/wayland/gdkwayland.h>
#include <gdk/x11/gdkx.h>
#include <signal.h>
#include <sys/wait.h>

static GPid child_pid = 0;

static void launch_cef_child(Window xid) {
    gchar *parent_value = g_strdup_printf("%lu", (unsigned long)xid);
    gchar *child_argv[] = {
        "scripts/run-elandra.sh",
        "data:text/html,%3Ctitle%3EGTK4%20X11%20child%3C/title%3E%3Ch1%3EGTK4%20and%20CEF%20child%20window%3C/h1%3E",
        NULL,
    };
    gchar **environment = g_get_environ();
    environment = g_environ_unsetenv(environment, "WAYLAND_DISPLAY");
    environment = g_environ_setenv(environment, "ELANDRA_CEF_PARENT_WINDOW",
                                   parent_value, TRUE);
    GError *error = NULL;
    if (!g_spawn_async(NULL, child_argv, environment, G_SPAWN_DO_NOT_REAP_CHILD,
                       NULL, NULL, &child_pid, &error)) {
        g_printerr("Could not launch CEF child: %s\n", error->message);
        g_clear_error(&error);
    } else {
        g_print("GTK4 backend=X11 xid=0x%lx; launched CEF child window\n",
                (unsigned long)xid);
    }
    g_strfreev(environment);
    g_free(parent_value);
}

static void on_realize(GtkWidget *widget, gpointer user_data) {
    (void)user_data;
    GdkSurface *surface = gtk_native_get_surface(GTK_NATIVE(widget));
    if (GDK_IS_WAYLAND_SURFACE(surface)) {
        struct wl_surface *wl_surface =
            gdk_wayland_surface_get_wl_surface(surface);
        g_print("GTK4 backend=Wayland wl_surface=%p\n", (void *)wl_surface);
        g_print("CEF Linux cef_window_handle_t is an unsigned long native window ID; "
                "a wl_surface pointer is not a compatible child-window parent.\n");
        return;
    }
    if (GDK_IS_X11_SURFACE(surface)) {
        launch_cef_child(gdk_x11_surface_get_xid(surface));
        return;
    }
    g_print("GTK4 surface type=%s\n", G_OBJECT_TYPE_NAME(surface));
}

static gboolean on_close_request(GtkWindow *window, gpointer user_data) {
    (void)window;
    (void)user_data;
    if (child_pid != 0) {
        kill(child_pid, SIGTERM);
        waitpid(child_pid, NULL, 0);
        g_spawn_close_pid(child_pid);
        child_pid = 0;
    }
    return FALSE;
}

static void on_activate(GtkApplication *app, gpointer user_data) {
    (void)user_data;
    GtkWidget *window = gtk_application_window_new(app);
    gtk_window_set_title(GTK_WINDOW(window), "GTK4 / CEF surface probe");
    gtk_window_set_default_size(GTK_WINDOW(window), 720, 360);
    gtk_window_set_decorated(GTK_WINDOW(window), FALSE);
    GtkWidget *label = gtk_label_new(
        "GTK4 native surface probe\nSee the terminal for its backend and handle type.");
    gtk_window_set_child(GTK_WINDOW(window), label);
    g_signal_connect(window, "realize", G_CALLBACK(on_realize), NULL);
    g_signal_connect(window, "close-request", G_CALLBACK(on_close_request), NULL);
    gtk_window_present(GTK_WINDOW(window));
}

int main(int argc, char **argv) {
    GtkApplication *app = gtk_application_new(
        "org.elandra.gtk4-cef-surface-probe", G_APPLICATION_DEFAULT_FLAGS);
    g_signal_connect(app, "activate", G_CALLBACK(on_activate), NULL);
    int status = g_application_run(G_APPLICATION(app), argc, argv);
    g_object_unref(app);
    return status;
}
