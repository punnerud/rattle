// SPDX-License-Identifier: Apache-2.0
use rattle_build::macho;
use std::{fs, path::Path};

/// What the Rattle object imports, and what catch.c has in its place for `library.sh --catch-panics`. No code changes.
const HOOKS: [(&str, &str); 7] = [
    ("_rattle_library_panic", "_rattle_catch_panic"),
    ("_write", "_rattle_catch_write"),
    ("_pthread_getspecific", "_rattle_catch_getspecific"),
    ("_pthread_key_create", "_rattle_catch_key_create"),
    ("_rattle_darwin_report", "_rattle_catch_report"),
    ("_rattle_darwin_wait", "_rattle_catch_wait"),
    ("___ulock_wait2", "_rattle_catch_ulock_wait2"),
];
/// The program has this only if its crates need it.
const OPTIONAL: [&str; 1] = ["_write"];
/// A wait calls one of these. With the proved encoder it is the second.
const WAITS: [&str; 2] = ["_rattle_darwin_wait", "___ulock_wait2"];

fn hook(object: &[u8]) -> Result<Vec<u8>, String> {
    let symbols = macho::symbols(object)?;
    let imports = |name: &str| symbols.iter().any(|s| s.name == name && s.external && !s.defined);
    if !WAITS.into_iter().any(imports) {
        return Err(format!("the object imports neither {}", WAITS.join(" nor ")));
    }
    let needed = |name: &str| !OPTIONAL.contains(&name) && !WAITS.contains(&name);
    let hooks: Vec<_> = HOOKS.into_iter().filter(|(old, _)| imports(old) || needed(old)).collect();
    if let Some((old, _)) = hooks.iter().find(|(old, _)| !imports(old)) {
        return Err(format!("the object doesn't import {old}"));
    }
    macho::rename(object, &hooks)
}

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().collect();
    if args[1] == "--catch" {
        let object = fs::read(&args[2]).map_err(|e| format!("{}: {e}", args[2]))?;
        let object = hook(&object).map_err(|e| format!("{}: {e}", args[2]))?;
        return fs::write(&args[3], object).map_err(|e| format!("{}: {e}", args[3]));
    }
    let prove = args.get(4).is_some_and(|a| a == "prove");
    let mut config = rattle_build::Config::new().fixed_names().panic_function("rattle_library_panic").out_dir(&args[3]).prove(prove);
    if args[1] == "--crates" {
        let file = Path::new(&args[2]);
        let text = fs::read_to_string(file).map_err(|e| format!("{}: {e}", file.display()))?;
        for (index, line) in text.lines().enumerate() {
            let fields: Vec<_> = line.split('#').next().unwrap().split_whitespace().collect();
            if fields.is_empty() {
                continue;
            }
            let [name, root, deps @ ..] = fields.as_slice() else {
                return Err(format!(
                    "{}:{}: expected NAME ROOT [DEPENDENCY...]",
                    file.display(),
                    index + 1
                ));
            };
            if !root.ends_with(".rt") || root.starts_with("rust:") || root.starts_with("c:") {
                return Err(format!(
                    "{}:{}: expected a Rattle .rt root",
                    file.display(),
                    index + 1
                ));
            }
            config = config
                .crate_(name, file.parent().unwrap().join(root))
                .deps(deps);
            if !prove {
                config = config.unproved();
            }
        }
    } else {
        config = config.crate_(&args[1], &args[2]).deps(&["std"]);
        if !prove {
            config = config.unproved();
        }
    }
    config.try_compile()?;
    Ok(())
}
