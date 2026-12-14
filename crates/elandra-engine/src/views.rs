//! Experimental browser chrome on CEF's UI thread.

use super::{BrowserState, ElandraClient};
use cef::*;

const ADDRESS_ID: i32 = 1;
const CONTENT_ID: i32 = 2;

pub(super) fn display_handler() -> DisplayHandler {
    ShellDisplayHandler::new()
}

fn browser_window(browser: &mut Browser) -> Option<Window> {
    browser_view_get_for_browser(Some(browser))?.window()
}

pub(super) fn show_renderer_stopped(browser: &mut Browser) {
    if let Some(window) = browser_window(browser)
        && window.runtime_style() == RuntimeStyle::ALLOY
    {
        window.set_title(Some(&CefString::from(
            "Page renderer stopped · Reload to recover",
        )));
    }
}

fn content_view(window: &Window) -> Option<BrowserView> {
    window.view_for_id(CONTENT_ID)?.as_browser_view()
}

wrap_display_handler! {
    struct ShellDisplayHandler {}

    impl DisplayHandler {
        fn on_address_change(
            &self,
            browser: Option<&mut Browser>,
            frame: Option<&mut Frame>,
            url: Option<&CefString>,
        ) {
            if let Some(frame) = frame
                && frame.is_main() != 0
                && let Some(address) = browser.and_then(browser_window)
                    .and_then(|window| window.view_for_id(ADDRESS_ID))
                    .and_then(|view| view.as_textfield())
                && address.has_focus() == 0
            {
                address.set_text(url);
            }
        }

        fn on_title_change(&self, browser: Option<&mut Browser>, title: Option<&CefString>) {
            if let Some(window) = browser.and_then(browser_window) {
                window.set_title(title);
            }
        }
    }
}

wrap_browser_view_delegate! {
    struct ShellBrowserViewDelegate {
        style: RuntimeStyle,
    }

    impl ViewDelegate {}

    impl BrowserViewDelegate {
        fn browser_runtime_style(&self) -> RuntimeStyle {
            self.style
        }
    }
}

#[derive(Clone, Copy)]
enum Navigation {
    Back,
    Forward,
    Reload,
}

wrap_button_delegate! {
    struct NavigationButtonDelegate {
        action: Navigation,
    }

    impl ViewDelegate {}

    impl ButtonDelegate {
        fn on_button_pressed(&self, button: Option<&mut Button>) {
            if let Some(view) = button.and_then(|button| button.window())
                .as_ref().and_then(content_view)
                && let Some(browser) = view.browser()
            {
                match self.action {
                    Navigation::Back => browser.go_back(),
                    Navigation::Forward => browser.go_forward(),
                    Navigation::Reload => browser.reload(),
                }
            }
        }
    }
}

wrap_textfield_delegate! {
    struct AddressDelegate {}

    impl ViewDelegate {}

    impl TextfieldDelegate {
        fn on_keyboard_event(&self, field: Option<&mut Textfield>, event: Option<&KeyboardInputEvent>) -> i32 {
            let (Some(field), Some(event)) = (field, event) else { return 0 };
            if event.type_ != KeyEventType::RAWKEYDOWN || event.windows_key_code != 0x0D {
                return 0;
            }

            let text = CefStringUtf16::from(&field.text()).to_string();
            if !text.trim().is_empty()
                && let Some(view) = field.window().as_ref().and_then(content_view)
                && let Some(frame) = view.browser().and_then(|browser| browser.main_frame())
            {
                view.request_focus();
                let url = CefString::from(elandra_core::initial_url(Some(&text)).as_str());
                frame.load_url(Some(&url));
            }
            1
        }
    }
}

wrap_window_delegate! {
    struct ShellWindowDelegate {
        browser_view: BrowserView,
        initial_url: String,
        style: RuntimeStyle,
    }

    impl ViewDelegate {
        fn preferred_size(&self, _view: Option<&mut View>) -> Size {
            Size { width: 1280, height: 800 }
        }
    }

    impl PanelDelegate {}

    impl WindowDelegate {
        fn window_runtime_style(&self) -> RuntimeStyle {
            self.style
        }

        fn on_window_created(&self, window: Option<&mut Window>) {
            let Some(window) = window else { return };
            debug_assert_ne!(currently_on(ThreadId::UI), 0);
            if self.style == RuntimeStyle::ALLOY {
                if let Err(error) = attach_shell(window, &self.browser_view, &self.initial_url) {
                    eprintln!("elandra: could not attach Views browser shell: {error}");
                    quit_message_loop();
                    return;
                }
            } else {
                window.set_to_fill_layout();
                window.add_child_view(Some(&mut View::from(&self.browser_view)));
            }
            window.show();
            self.browser_view.request_focus();
        }

        fn can_resize(&self, _window: Option<&mut Window>) -> i32 {
            1
        }

        fn can_close(&self, _window: Option<&mut Window>) -> i32 {
            self.browser_view.browser().and_then(|browser| browser.host())
                .map_or(1, |host| host.try_close_browser())
        }

        fn on_accelerator(&self, window: Option<&mut Window>, command_id: i32) -> i32 {
            if command_id == ADDRESS_ID
                && let Some(field) = window.and_then(|window| window.view_for_id(ADDRESS_ID))
                    .and_then(|view| view.as_textfield())
            {
                field.request_focus();
                field.select_all(0);
                return 1;
            }
            0
        }
    }
}

fn attach_shell(
    window: &Window,
    browser: &BrowserView,
    initial_url: &str,
) -> Result<(), &'static str> {
    let toolbar = panel_create(None).ok_or("toolbar")?;
    let toolbar_layout = toolbar
        .set_to_box_layout(Some(&BoxLayoutSettings {
            horizontal: 1,
            inside_border_horizontal_spacing: 6,
            inside_border_vertical_spacing: 4,
            between_child_spacing: 6,
            ..Default::default()
        }))
        .ok_or("toolbar layout")?;
    for (action, label) in [
        (Navigation::Back, "Back"),
        (Navigation::Forward, "Forward"),
        (Navigation::Reload, "Reload"),
    ] {
        let mut delegate = NavigationButtonDelegate::new(action);
        let button = label_button_create(Some(&mut delegate), Some(&CefString::from(label)))
            .ok_or("navigation button")?;
        toolbar.add_child_view(Some(&mut View::from(&button)));
    }
    let field = textfield_create(Some(&mut AddressDelegate::new())).ok_or("address field")?;
    field.set_id(ADDRESS_ID);
    field.set_text(Some(&CefString::from(initial_url)));
    field.set_accessible_name(Some(&CefString::from("Address")));
    let mut field_view = View::from(&field);
    toolbar.add_child_view(Some(&mut field_view));
    toolbar_layout.set_flex_for_view(Some(&mut field_view), 1);

    let layout = window
        .set_to_box_layout(Some(&BoxLayoutSettings::default()))
        .ok_or("window layout")?;
    window.add_child_view(Some(&mut View::from(&toolbar)));
    browser.set_id(CONTENT_ID);
    let mut browser_view = View::from(browser);
    window.add_child_view(Some(&mut browser_view));
    layout.set_flex_for_view(Some(&mut browser_view), 1);
    window.set_accelerator(ADDRESS_ID, 0x4C, 0, 1, 0, 1);
    Ok(())
}

#[cfg(target_os = "linux")]
unsafe extern "C" fn test_window_properties(
    _delegate: *mut sys::cef_window_delegate_t,
    _window: *mut sys::cef_window_t,
    properties: *mut sys::cef_linux_window_properties_t,
) -> i32 {
    if properties.is_null() {
        return 0;
    }
    let app_id = b"org.elandra.testing";
    // SAFETY: CEF calls this on its UI thread with a writable, initialized
    // properties struct for the duration of this call. The conversion copies
    // the static input into a CEF-owned string that CEF will release.
    unsafe {
        sys::cef_string_utf8_to_utf16(
            app_id.as_ptr().cast(),
            app_id.len(),
            &raw mut (*properties).wayland_app_id,
        )
    }
}

pub(super) fn create_window(initial_url: &str) {
    let style = if std::env::var("ELANDRA_CEF_VIEWS").as_deref() == Ok("chrome") {
        RuntimeStyle::CHROME
    } else {
        RuntimeStyle::ALLOY
    };

    let mut client = ElandraClient::new(BrowserState::new());
    let mut delegate = ShellBrowserViewDelegate::new(style);
    let Some(view) = browser_view_create(
        Some(&mut client),
        Some(&CefString::from(initial_url)),
        Some(&BrowserSettings::default()),
        None,
        None,
        Some(&mut delegate),
    ) else {
        eprintln!("elandra: CEF Views browser creation failed");
        quit_message_loop();
        return;
    };
    let mut delegate = ShellWindowDelegate::new(view, initial_url.to_owned(), style);
    #[cfg(target_os = "linux")]
    if std::env::var_os("ELANDRA_TEST_WINDOW").is_some() {
        // SAFETY: The freshly created ref-counted delegate is still local to
        // this UI thread. Its C callback table can be updated before publishing
        // it to CEF. Bypass cef-rs's mutable string-struct conversion so CEF
        // retains ownership of the output strings.
        unsafe {
            (*ImplWindowDelegate::get_raw(&delegate)).get_linux_window_properties =
                Some(test_window_properties);
        }
    }
    if window_create_top_level(Some(&mut delegate)).is_none() {
        eprintln!("elandra: CEF Views window creation failed");
        quit_message_loop();
    }
}
