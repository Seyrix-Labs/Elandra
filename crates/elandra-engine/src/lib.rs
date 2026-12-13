//! CEF process startup and browser callbacks.

use cef::{args::Args, *};
use std::{cell::RefCell, rc::Rc};

fn parse_user_url(arguments: impl IntoIterator<Item = String>) -> Result<Option<String>, String> {
    let arguments: Vec<_> = arguments.into_iter().collect();
    if arguments.iter().any(|argument| argument.starts_with('-')) {
        return Err(
            "Chromium command-line switches are not accepted; pass one URL only".to_owned(),
        );
    }
    if arguments.len() > 1 {
        return Err("usage: elandra [URL]".to_owned());
    }
    Ok(arguments.into_iter().next())
}

#[cfg(target_os = "linux")]
fn runtime_resource_dirs() -> Option<(String, String)> {
    let cef_dir = std::env::var_os("ELANDRA_CEF_PATH")
        .map(std::path::PathBuf::from)
        .or_else(|| {
            let path = std::env::current_exe().ok()?.parent()?.join("cef");
            path.is_dir().then_some(path)
        })?;
    let locales_dir = cef_dir.join("locales");
    Some((
        cef_dir.to_string_lossy().into_owned(),
        locales_dir.to_string_lossy().into_owned(),
    ))
}

#[cfg(test)]
mod tests {
    use super::parse_user_url;

    #[test]
    fn accepts_a_single_url() {
        assert_eq!(
            parse_user_url(["https://example.org".to_owned()]),
            Ok(Some("https://example.org".to_owned()))
        );
    }

    #[test]
    fn rejects_chromium_switches() {
        assert!(parse_user_url(["--no-sandbox".to_owned()]).is_err());
        assert!(parse_user_url(["--remote-debugging-port=9222".to_owned()]).is_err());
    }

    #[test]
    fn rejects_extra_arguments() {
        assert!(parse_user_url(["https://example.org".to_owned(), "another".to_owned()]).is_err());
    }
}

struct BrowserState {
    browser: Option<Browser>,
}

impl BrowserState {
    fn new() -> Rc<RefCell<Self>> {
        Rc::new(RefCell::new(Self { browser: None }))
    }
}

wrap_client! {
    struct ElandraClient {
        state: Rc<RefCell<BrowserState>>,
    }

    impl Client {
        fn life_span_handler(&self) -> Option<LifeSpanHandler> {
            Some(ElandraLifeSpanHandler::new(self.state.clone()))
        }

        fn keyboard_handler(&self) -> Option<KeyboardHandler> {
            Some(ElandraKeyboardHandler::new(self.state.clone()))
        }
    }
}

wrap_life_span_handler! {
    struct ElandraLifeSpanHandler {
        state: Rc<RefCell<BrowserState>>,
    }

    impl LifeSpanHandler {
        fn on_after_created(&self, browser: Option<&mut Browser>) {
            self.state.borrow_mut().browser = browser.cloned();
        }

        fn do_close(&self, _browser: Option<&mut Browser>) -> i32 {
            false.into()
        }

        fn on_before_close(&self, _browser: Option<&mut Browser>) {
            self.state.borrow_mut().browser = None;
            quit_message_loop();
        }
    }
}

macro_rules! define_keyboard_handler {
    ($os_event_type:ty) => {
        wrap_keyboard_handler! {
            struct ElandraKeyboardHandler {
                state: Rc<RefCell<BrowserState>>,
            }

            impl KeyboardHandler {
                fn on_pre_key_event(
                    &self,
                    _browser: Option<&mut Browser>,
                    event: Option<&KeyEvent>,
                    _os_event: $os_event_type,
                    _is_keyboard_shortcut: Option<&mut ::std::os::raw::c_int>,
                ) -> ::std::os::raw::c_int {
            let Some(event) = event else { return false.into() };
            if event.type_ != KeyEventType::KEYUP {
                return false.into();
            }

            let control = event.modifiers & sys::cef_event_flags_t::CEF_EVENTFLAG_CONTROL_DOWN.0 != 0;
            let alt = event.modifiers & sys::cef_event_flags_t::CEF_EVENTFLAG_ALT_DOWN.0 != 0;
            let browser = self.state.borrow().browser.clone();
            let Some(browser) = browser else { return false.into() };

            if alt && event.windows_key_code == 0x25 {
                browser.go_back();
                return true.into();
            }
            if alt && event.windows_key_code == 0x27 {
                browser.go_forward();
                return true.into();
            }
            if control && event.windows_key_code == 0x52 {
                browser.reload();
                return true.into();
            }
                    false.into()
                }
            }
        }
    }
}

#[cfg(target_os = "linux")]
define_keyboard_handler!(Option<&mut sys::XEvent>);
#[cfg(target_os = "windows")]
define_keyboard_handler!(Option<&mut sys::MSG>);
#[cfg(target_os = "macos")]
define_keyboard_handler!(*mut u8);

wrap_app! {
    struct ElandraApp {
        state: Rc<RefCell<BrowserState>>,
        initial_url: String,
    }

    impl App {
        fn browser_process_handler(&self) -> Option<BrowserProcessHandler> {
            Some(ElandraBrowserProcessHandler::new(
                self.state.clone(),
                self.initial_url.clone(),
            ))
        }
    }
}

wrap_browser_process_handler! {
    struct ElandraBrowserProcessHandler {
        state: Rc<RefCell<BrowserState>>,
        initial_url: String,
    }

    impl BrowserProcessHandler {
        fn on_context_initialized(&self) {
            debug_assert_ne!(currently_on(ThreadId::UI), 0);
            let url = CefString::from(self.initial_url.as_str());
            let window_info = WindowInfo::default();
            let browser_settings = BrowserSettings::default();
            let mut client = ElandraClient::new(self.state.clone());
            let created = browser_host_create_browser(
                Some(&window_info),
                Some(&mut client),
                Some(&url),
                Some(&browser_settings),
                None,
                None,
            );
            if created == 0 {
                eprintln!("elandra: CEF rejected browser creation");
                quit_message_loop();
            }
        }
    }
}

/// Starts CEF in this executable, including renderer and GPU subprocess roles.
pub fn run() -> Result<(), String> {
    let args = Args::new();
    // SAFETY: `api_hash` initializes cef-rs's generated C API version handshake
    // before any other CEF entry point is called, as required by cef-rs.
    let _ = api_hash(sys::CEF_API_VERSION_LAST, 0);

    let command_line = args
        .as_cmd_line()
        .ok_or_else(|| "CEF could not parse process arguments".to_owned())?;
    let process_type = CefString::from("type");
    let is_subprocess = command_line.has_switch(Some(&process_type)) != 0;
    let initial_url = if is_subprocess {
        "https://example.com/".to_owned()
    } else {
        let mut user_arguments = std::env::args().skip(1);
        let first = user_arguments.next().into_iter();
        let extra = user_arguments.collect::<Vec<_>>();
        parse_user_url(first.chain(extra))?
            .map(|url| elandra_core::initial_url(Some(&url)))
            .unwrap_or_else(|| "https://example.com/".to_owned())
    };
    let state = BrowserState::new();
    let mut app = ElandraApp::new(state, initial_url);
    let process_result = execute_process(
        Some(args.as_main_args()),
        Some(&mut app),
        std::ptr::null_mut(),
    );
    if process_result >= 0 {
        return Ok(());
    }

    let profile_dir = elandra_platform::profile_dir()
        .map_err(|error| format!("cannot prepare private browser profile: {error}"))?;
    let cache_dir = elandra_platform::cache_dir()
        .map_err(|error| format!("cannot prepare browser cache directory: {error}"))?;
    let root_cache_path = CefString::from(profile_dir.to_string_lossy().as_ref());
    let cache_path = CefString::from(cache_dir.to_string_lossy().as_ref());
    #[cfg(target_os = "linux")]
    let resource_paths = runtime_resource_dirs();
    #[cfg(not(target_os = "linux"))]
    let resource_paths: Option<(String, String)> = None;
    let (resources_dir_path, locales_dir_path) = resource_paths
        .map(|(resources, locales)| {
            (
                CefString::from(resources.as_str()),
                CefString::from(locales.as_str()),
            )
        })
        .unwrap_or_default();
    let settings = Settings {
        no_sandbox: false as _,
        cache_path,
        root_cache_path,
        resources_dir_path,
        locales_dir_path,
        ..Default::default()
    };

    let initialized = initialize(
        Some(args.as_main_args()),
        Some(&settings),
        Some(&mut app),
        std::ptr::null_mut(),
    );
    if initialized == 0 {
        return Err("CEF initialization failed (sandbox remains enabled)".to_owned());
    }

    run_message_loop();
    shutdown();
    Ok(())
}
