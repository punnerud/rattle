// SPDX-License-Identifier: Apache-2.0
mod redirect;

use std::{fs, path::Path};

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().collect();
    if args[1] == "--panic" || args[1] == "--catch" {
        let object = fs::read(&args[2]).map_err(|e| format!("{}: {e}", args[2]))?;
        let object = redirect::redirect(&object, args[1] == "--catch").map_err(|e| format!("{}: {e}", args[2]))?;
        return fs::write(&args[3], object).map_err(|e| format!("{}: {e}", args[3]));
    }
    let prove = args.get(4).is_some_and(|a| a == "prove");
    let mut config = rattle_build::Config::new().fixed_names().out_dir(&args[3]).prove(prove);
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
