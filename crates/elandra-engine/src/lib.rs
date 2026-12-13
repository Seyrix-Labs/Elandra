//! CEF process startup and browser callbacks.

use cef::{args::Args, *};
use std::{
    cell::RefCell,
    rc::Rc,
    sync::atomic::{AtomicBool, Ordering},
};

static TRACE_ACTIVE: AtomicBool = AtomicBool::new(false);
static TRACE_PATH: std::sync::OnceLock<std::path::PathBuf> = std::sync::OnceLock::new();

#[cfg(feature = "accelerated-osr")]
struct OsrGpuContext {
    _instance: wgpu::Instance,
    device: wgpu::Device,
    queue: wgpu::Queue,
}

#[cfg(feature = "accelerated-osr")]
static OSR_GPU: std::sync::OnceLock<OsrGpuContext> = std::sync::OnceLock::new();
#[cfg(feature = "accelerated-osr")]
static OSR_LAST_TEXTURE: std::sync::Mutex<Option<wgpu::Texture>> = std::sync::Mutex::new(None);
#[cfg(feature = "accelerated-osr")]
static OSR_IMPORT_REPORTED: AtomicBool = AtomicBool::new(false);
#[cfg(feature = "accelerated-osr")]
static OSR_SOFTWARE_PAINT_REPORTED: AtomicBool = AtomicBool::new(false);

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

        fn request_handler(&self) -> Option<RequestHandler> {
            if diagnostics_enabled() {
                eprintln!("ELANDRA_DIAG event=request_handler_attached");
            }
            Some(ElandraRequestHandler::new())
        }

        fn render_handler(&self) -> Option<RenderHandler> {
            #[cfg(feature = "accelerated-osr")]
            if accelerated_osr_enabled() {
                return Some(ElandraOsrRenderHandler::new());
            }
            None
        }
    }
}

#[cfg(feature = "accelerated-osr")]
wrap_render_handler! {
    struct ElandraOsrRenderHandler {}

    impl RenderHandler {
        fn view_rect(&self, _browser: Option<&mut Browser>, rect: Option<&mut Rect>) {
            if let Some(rect) = rect {
                *rect = Rect { x: 0, y: 0, width: 1280, height: 800 };
            }
        }

        fn on_paint(
            &self,
            _browser: Option<&mut Browser>,
            type_: PaintElementType,
            _dirty_rects: Option<&[Rect]>,
            _buffer: *const u8,
            width: i32,
            height: i32,
        ) {
            if type_ == PaintElementType::VIEW
                && !OSR_SOFTWARE_PAINT_REPORTED.swap(true, Ordering::AcqRel)
            {
                eprintln!("ELANDRA_OSR event=software_paint width={width} height={height}");
            }
        }

        fn on_accelerated_paint(
            &self,
            _browser: Option<&mut Browser>,
            type_: PaintElementType,
            _dirty_rects: Option<&[Rect]>,
            info: Option<&AcceleratedPaintInfo>,
        ) {
            if type_ != PaintElementType::VIEW
                || OSR_IMPORT_REPORTED.load(Ordering::Acquire)
            {
                return;
            }
            let Some(info) = info else { return };
            let Some(gpu) = OSR_GPU.get() else { return };
            let size = &info.extra.coded_size;
            let started = std::time::Instant::now();
            let handle = osr_texture_import::SharedTextureHandle::new(info);
            // SAFETY: CEF invokes this callback while the current DMA-BUF frame is
            // valid. The wgpu Vulkan device was selected from the discrete NVIDIA
            // adapter used by CEF. The importer copies into an owned texture and
            // waits for GPU completion before returning, so no borrowed CEF frame
            // resource is retained after this callback.
            match unsafe { handle.import_texture(&gpu.device, &gpu.queue) } {
                Ok(texture) => {
                    let elapsed_us = started.elapsed().as_micros();
                    if let Ok(mut last) = OSR_LAST_TEXTURE.lock() {
                        *last = Some(texture);
                    }
                    if !OSR_IMPORT_REPORTED.swap(true, Ordering::AcqRel) {
                        eprintln!(
                            "ELANDRA_OSR event=dmabuf_imported width={} height={} planes={} copy_wait_us={}",
                            size.width,
                            size.height,
                            info.plane_count,
                            elapsed_us,
                        );
                    }
                }
                Err(error) => {
                    if !OSR_IMPORT_REPORTED.swap(true, Ordering::AcqRel) {
                        eprintln!(
                            "ELANDRA_OSR event=dmabuf_import_failed width={} height={} planes={} error={error}",
                            size.width,
                            size.height,
                            info.plane_count,
                        );
                    }
                }
            }
        }
    }
}

wrap_request_handler! {
    struct ElandraRequestHandler {}

    impl RequestHandler {
        fn on_render_process_terminated(
            &self,
            browser: Option<&mut Browser>,
            status: TerminationStatus,
            error_code: i32,
            _error_string: Option<&CefString>,
        ) {
            if diagnostics_enabled()
                && let Some(browser) = browser
            {
                eprintln!(
                    "ELANDRA_DIAG event=renderer_terminated browser_id={} status={} error_code={}",
                    browser.identifier(),
                    status.get_raw(),
                    error_code,
                );
            }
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
            if TRACE_ACTIVE.swap(false, Ordering::AcqRel)
                && let Some(path) = TRACE_PATH.get()
            {
                let trace_path = CefString::from(path.to_string_lossy().as_ref());
                let mut callback = ElandraTraceEndCallback::new();
                if end_tracing(Some(&trace_path), Some(&mut callback)) != 0 {
                    return;
                }
                eprintln!("elandra: CEF tracing export did not start");
            }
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

        fn render_process_handler(&self) -> Option<RenderProcessHandler> {
            Some(ElandraRenderProcessHandler::new(renderer_instance_id()))
        }
    }
}

// Emits renderer identity from CEF callbacks when explicitly requested. These
// callbacks run in the renderer process and expose no page-facing API.
wrap_render_process_handler! {
    struct ElandraRenderProcessHandler {
        process_instance: &'static str,
    }

    impl RenderProcessHandler {
        fn on_browser_created(
            &self,
            browser: Option<&mut Browser>,
            _extra_info: Option<&mut DictionaryValue>,
        ) {
            if diagnostics_enabled()
                && let Some(browser) = browser
            {
                let trace_time_us = now_from_system_trace_time();
                eprintln!(
                    "ELANDRA_DIAG event=renderer_browser_created trace_time_us={} renderer_instance={} namespace_pid={} browser_id={}",
                    trace_time_us,
                    self.process_instance,
                    std::process::id(),
                    browser.identifier(),
                );
            }
        }

        fn on_browser_destroyed(&self, browser: Option<&mut Browser>) {
            if diagnostics_enabled()
                && let Some(browser) = browser
            {
                let trace_time_us = now_from_system_trace_time();
                eprintln!(
                    "ELANDRA_DIAG event=renderer_browser_destroyed trace_time_us={} renderer_instance={} namespace_pid={} browser_id={}",
                    trace_time_us,
                    self.process_instance,
                    std::process::id(),
                    browser.identifier(),
                );
            }
        }

        fn on_context_created(
            &self,
            browser: Option<&mut Browser>,
            frame: Option<&mut Frame>,
            _context: Option<&mut V8Context>,
        ) {
            if diagnostics_enabled()
                && let (Some(browser), Some(frame)) = (browser, frame)
            {
                let frame_id = CefStringUtf16::from(&frame.identifier()).to_string();
                let url = CefStringUtf16::from(&frame.url()).to_string();
                let trace_time_us = now_from_system_trace_time();
                eprintln!(
                    "ELANDRA_DIAG event=renderer_context_created trace_time_us={} renderer_instance={} namespace_pid={} browser_id={} frame_id={} main_frame={} url={:?}",
                    trace_time_us,
                    self.process_instance,
                    std::process::id(),
                    browser.identifier(),
                    frame_id,
                    frame.is_main() != 0,
                    url,
                );
            }
        }
    }
}

wrap_browser_view_delegate! {
    struct ElandraBrowserViewDelegate {}

    impl ViewDelegate {}

    impl BrowserViewDelegate {
        fn chrome_toolbar_type(&self, _browser_view: Option<&mut BrowserView>) -> ChromeToolbarType {
            ChromeToolbarType::LOCATION
        }

        fn browser_runtime_style(&self) -> RuntimeStyle {
            RuntimeStyle::CHROME
        }
    }
}

wrap_window_delegate! {
    struct ElandraWindowDelegate {}

    impl ViewDelegate {}

    impl PanelDelegate {}

    impl WindowDelegate {
        fn on_window_destroyed(&self, _window: Option<&mut Window>) {
            quit_message_loop();
        }
    }
}

wrap_end_tracing_callback! {
    struct ElandraTraceEndCallback {}

    impl EndTracingCallback {
        fn on_end_tracing_complete(&self, tracing_file: Option<&CefString>) {
            eprintln!("elandra: CEF trace saved to {tracing_file:?}");
            quit_message_loop();
        }
    }
}

fn renderer_instance_id() -> &'static str {
    static INSTANCE_ID: std::sync::OnceLock<String> = std::sync::OnceLock::new();
    INSTANCE_ID
        .get_or_init(|| {
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
                .to_string()
        })
        .as_str()
}

fn diagnostics_enabled() -> bool {
    std::env::var_os("ELANDRA_DIAGNOSTICS").is_some()
}

wrap_browser_process_handler! {
    struct ElandraBrowserProcessHandler {
        state: Rc<RefCell<BrowserState>>,
        initial_url: String,
    }

    impl BrowserProcessHandler {
        fn on_context_initialized(&self) {
            debug_assert_ne!(currently_on(ThreadId::UI), 0);
            start_tracing_if_requested();
            if cef_views_enabled() {
                create_cef_views_window(&self.initial_url);
                return;
            }
            if accelerated_osr_enabled() {
                #[cfg(feature = "accelerated-osr")]
                create_accelerated_osr_browser(&self.initial_url);
                #[cfg(not(feature = "accelerated-osr"))]
                eprintln!("elandra: accelerated OSR needs the accelerated-osr build feature");
                return;
            }
            let url = CefString::from(self.initial_url.as_str());
            let mut window_info = WindowInfo::default();
            if let Some(parent) = std::env::var("ELANDRA_CEF_PARENT_WINDOW")
                .ok()
                .and_then(|value| value.parse::<std::os::raw::c_ulong>().ok())
            {
                window_info.parent_window = parent;
                window_info.bounds = Rect {
                    x: 0,
                    y: 0,
                    width: 720,
                    height: 360,
                };
                eprintln!("elandra: creating CEF child window in GTK4 X11 host");
            }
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

fn cef_views_enabled() -> bool {
    std::env::var_os("ELANDRA_CEF_VIEWS").is_some()
}

fn accelerated_osr_enabled() -> bool {
    std::env::var_os("ELANDRA_ACCELERATED_OSR").is_some()
}

fn create_cef_views_window(initial_url: &str) {
    let url = CefString::from(initial_url);
    let settings = BrowserSettings::default();
    let mut client = ElandraClient::new(BrowserState::new());
    let mut view_delegate = ElandraBrowserViewDelegate::new();
    let Some(browser_view) = browser_view_create(
        Some(&mut client),
        Some(&url),
        Some(&settings),
        None,
        None,
        Some(&mut view_delegate),
    ) else {
        eprintln!("elandra: CEF Views browser creation failed");
        quit_message_loop();
        return;
    };
    let mut window_delegate = ElandraWindowDelegate::new();
    let Some(window) = window_create_top_level(Some(&mut window_delegate)) else {
        eprintln!("elandra: CEF Views window creation failed");
        quit_message_loop();
        return;
    };
    window.set_to_fill_layout();
    let mut browser_view_as_view = View::from(&browser_view);
    window.add_child_view(Some(&mut browser_view_as_view));
    window.center_window(Some(&Size {
        width: 1280,
        height: 800,
    }));
    window.show();
    eprintln!("elandra: CEF Views prototype enabled (location toolbar)");
}

#[cfg(feature = "accelerated-osr")]
fn create_accelerated_osr_browser(initial_url: &str) {
    let url = CefString::from(initial_url);
    let settings = BrowserSettings::default();
    let window_info = WindowInfo {
        windowless_rendering_enabled: true.into(),
        ..Default::default()
    };
    let mut client = ElandraClient::new(BrowserState::new());
    let created = browser_host_create_browser(
        Some(&window_info),
        Some(&mut client),
        Some(&url),
        Some(&settings),
        None,
        None,
    );
    if created == 0 {
        eprintln!("elandra: CEF rejected accelerated OSR browser creation");
        quit_message_loop();
    } else {
        eprintln!("elandra: accelerated OSR diagnostic browser started (1280x800)");
    }
}

#[cfg(feature = "accelerated-osr")]
fn initialize_osr_gpu() -> Result<(), String> {
    let instance = wgpu::Instance::new(wgpu::InstanceDescriptor {
        backends: wgpu::Backends::VULKAN,
        ..wgpu::InstanceDescriptor::new_without_display_handle()
    });
    let adapter = block_on(instance.request_adapter(&wgpu::RequestAdapterOptions {
        power_preference: wgpu::PowerPreference::HighPerformance,
        force_fallback_adapter: false,
        compatible_surface: None,
        apply_limit_buckets: false,
    }))
    .map_err(|error| format!("no Vulkan adapter available for OSR: {error}"))?;
    let adapter_info = adapter.get_info();
    let required_features = wgpu::Features::VULKAN_EXTERNAL_MEMORY_DMA_BUF;
    if !adapter.features().contains(required_features) {
        return Err(format!(
            "Vulkan adapter {} lacks VULKAN_EXTERNAL_MEMORY_DMA_BUF",
            adapter_info.name
        ));
    }
    eprintln!(
        "ELANDRA_OSR adapter name={:?} vendor_id={:#06x} device_type={:?}",
        adapter_info.name, adapter_info.vendor, adapter_info.device_type
    );
    let descriptor = wgpu::DeviceDescriptor {
        label: Some("Elandra accelerated OSR importer"),
        required_features,
        ..Default::default()
    };
    let (device, queue) = block_on(adapter.request_device(&descriptor))
        .map_err(|error| format!("could not create OSR Vulkan device: {error}"))?;
    OSR_GPU
        .set(OsrGpuContext {
            _instance: instance,
            device,
            queue,
        })
        .map_err(|_| "OSR Vulkan device was initialized more than once".to_owned())
}

#[cfg(feature = "accelerated-osr")]
fn block_on<F: std::future::Future>(future: F) -> F::Output {
    struct ThreadWake(std::thread::Thread);
    impl std::task::Wake for ThreadWake {
        fn wake(self: std::sync::Arc<Self>) {
            self.0.unpark();
        }

        fn wake_by_ref(self: &std::sync::Arc<Self>) {
            self.0.unpark();
        }
    }

    let waker = std::task::Waker::from(std::sync::Arc::new(ThreadWake(std::thread::current())));
    let mut context = std::task::Context::from_waker(&waker);
    let mut future = std::pin::pin!(future);
    loop {
        match future.as_mut().poll(&mut context) {
            std::task::Poll::Ready(value) => return value,
            std::task::Poll::Pending => std::thread::park(),
        }
    }
}

fn start_tracing_if_requested() {
    let Some(path) = std::env::var_os("ELANDRA_TRACE_PATH").map(std::path::PathBuf::from) else {
        return;
    };
    let categories = CefString::from("*");
    if begin_tracing(Some(&categories), None) != 0 {
        let _ = TRACE_PATH.set(path.clone());
        TRACE_ACTIVE.store(true, Ordering::Release);
        eprintln!(
            "elandra: CEF tracing started; export path={}",
            path.display()
        );
    } else {
        eprintln!("elandra: CEF tracing failed to start");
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

    if accelerated_osr_enabled() {
        #[cfg(feature = "accelerated-osr")]
        initialize_osr_gpu()?;
        #[cfg(not(feature = "accelerated-osr"))]
        return Err(
            "accelerated OSR requires building with --features elandra-engine/accelerated-osr"
                .to_owned(),
        );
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
        windowless_rendering_enabled: accelerated_osr_enabled().into(),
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
