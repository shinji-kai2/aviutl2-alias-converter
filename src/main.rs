mod components;

use std::process::ExitCode;

fn main() -> ExitCode {
    components::cli::run()
}