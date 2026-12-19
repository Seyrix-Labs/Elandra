fn main() {
    #[cfg(target_os = "linux")]
    println!("cargo:rustc-link-arg-bin=elandra=-Wl,-rpath,$ORIGIN/cef");
}
