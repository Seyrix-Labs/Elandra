fn main() {
    if let Err(error) = elandra_engine::run() {
        eprintln!("elandra: {error}");
        std::process::exit(1);
    }
}
