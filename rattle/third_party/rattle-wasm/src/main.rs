// Modified for Rattle MPE: the module host_calls. See README.md.
mod call;
mod casts;
mod census;
mod classes;
mod compiler;
mod driver;
mod host_calls;
mod image;
mod intrinsic;
mod numbers;
mod operand;
mod parts;
mod place;
mod program;
mod report;
mod resume;
mod runtime;
mod rvalue;
mod show;
mod statement;
mod statics;
mod vector;
mod wasm;
mod wide;

use base::{ItemId, Name};
use crate::compiler::{Compiler, Options};
use crate::program::Program;
use encoding::{Decoder, Encode};
use file_header::Header;
use limits::CompilationConfig;
use mir::{PackedDeclaration, PackedFunction};
use std::io::Write;
use std::process::ExitCode;

const USAGE: &str =
    "usage: rattle-wasm --crate-name NAME --output FILE.wasm [--census FILE] [--show WORD] [--stack-size BYTES] MIR...";

struct Unit {
    functions: Vec<(ItemId, Name, PackedFunction)>,
    declarations: Vec<(ItemId, Name, PackedDeclaration)>,
    foreign: Vec<Name>,
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(report) => {
            let _ = std::io::stderr().write_all(format!("{}\n", report).as_bytes());
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), String> {
    let Ok(given) = std::env::try_args() else {
        return Err(String::from("error: can't read the arguments as UTF-8"));
    };
    let mut words: Vec<String> = Vec::new();
    for word in given.skip(1) {
        words.push(word);
    }
    let mut crate_name = String::new();
    let mut output = String::new();
    let mut census = String::new();
    let mut shown = String::new();
    let mut stack = String::new();
    let mut inputs: Vec<String> = Vec::new();
    let mut at = 0;
    while at < words.len() {
        let word = words[at].as_str();
        let takes_a_value = word == "--crate-name"
            || word == "--output"
            || word == "--census"
            || word == "--show"
            || word == "--stack-size";
        if takes_a_value {
            if at + 1 >= words.len() {
                return Err(String::from(USAGE));
            }
            if word == "--crate-name" {
                crate_name = words[at + 1].clone();
            } else if word == "--output" {
                output = words[at + 1].clone();
            } else if word == "--census" {
                census = words[at + 1].clone();
            } else if word == "--show" {
                shown = words[at + 1].clone();
            } else {
                stack = words[at + 1].clone();
            }
            at += 2;
        } else {
            inputs.push(words[at].clone());
            at += 1;
        }
    }
    if crate_name.is_empty() || output.is_empty() || inputs.is_empty() {
        return Err(String::from(USAGE));
    }

    let mut limits = CompilationConfig::default();
    let mut units: Vec<Unit> = Vec::new();
    for path in &inputs {
        let (found, unit) = read_unit(path.as_str())?;
        limits = found;
        units.push(unit);
    }

    let main = ItemId::root(crate_name.as_str()).child("main");
    let mut program = Program::new(limits);
    let mut has_main = false;
    for unit in &units {
        for function in &unit.functions {
            if function.0 == main && can_be_main(&function.2.get()) {
                has_main = true;
            }
            if !shown.is_empty() && function.1.as_str().contains(shown.as_str()) {
                let text = show::function(function.1.as_str(), &function.2.get());
                let _ = std::io::stderr().write_all(text.as_bytes());
            }
            program.add_function(function.0, function.1.as_str(), function.2.clone());
        }
        for declaration in &unit.declarations {
            program.add_declaration(declaration.0, declaration.1.as_str(), declaration.2.clone());
        }
        // Each foreign function's symbol comes before its adapter's name. A C function still traps.
        let mut at = 0;
        while at + 1 < unit.foreign.len() {
            let symbol = unit.foreign[at].as_str();
            if symbol.starts_with("rattle_shim_") {
                program.add_shim(unit.foreign[at + 1].as_str(), symbol);
            }
            at += 2;
        }
    }

    if !has_main {
        return Err(format!(
            "error: {}::main is not a function with no parameters that returns a u8",
            crate_name
        ));
    }

    let mut options = Options::new();
    if !stack.is_empty() {
        let bytes = match stack.parse::<u32>() {
            Ok(bytes) => bytes,
            Err(_) => return Err(String::from(USAGE)),
        };
        if bytes < 0x10000 || bytes > 0x4000_0000 {
            return Err(String::from("error: the stack size is from 65536 to 1073741824 bytes"));
        }
        options.stack_bytes = (bytes + 0xffff) / 0x10000 * 0x10000;
    }
    let mut compiler = Compiler::new(&program, options);
    let output_module = match compiler.build(main) {
        Ok(built) => built,
        Err(reason) => return Err(format!("error: {}", reason)),
    };
    let text = report::summary(&compiler, &output_module);
    let _ = std::io::stderr().write_all(text.as_bytes());
    if !census.is_empty() {
        let counts = report::census(&compiler);
        if std::fs::write(census.as_str(), counts.as_bytes()).is_err() {
            return Err(format!("error: can't write {}", census));
        }
    }
    match std::fs::write(output.as_str(), output_module.wasm.as_slice()) {
        Ok(()) => Ok(()),
        Err(_) => Err(format!("error: can't write {}", output)),
    }
}

fn read_unit(path: &str) -> Result<(CompilationConfig, Unit), String> {
    let Ok(file) = std::fs::read(path) else {
        return Err(format!("error: can't read {}", path));
    };
    let Some((header, rest)) = Header::split(file.as_slice()) else {
        return Err(damaged(path));
    };
    if header.kind != "mir".as_bytes() {
        return Err(format!("error: {} is not a MIR file, as `rattle mir` writes", path));
    }
    let Some((_, rest)) = file_header::split_versions(rest) else {
        return Err(damaged(path));
    };
    let size = encoding::to_bytes(&CompilationConfig::default()).len();
    let Some((first, rest)) = rest.split_at_checked(size) else {
        return Err(damaged(path));
    };
    let Ok(limits) = encoding::from_bytes::<CompilationConfig>(first) else {
        return Err(damaged(path));
    };
    let Ok(payload) = encoding::strip_checksum(rest) else {
        return Err(damaged(path));
    };
    let mut input = Decoder::new(payload);
    match decode_unit(&mut input) {
        Some(unit) => Ok((limits, unit)),
        None => Err(damaged(path)),
    }
}

fn decode_unit(input: &mut Decoder<'_>) -> Option<Unit> {
    let mut functions: Vec<(ItemId, Name, PackedFunction)> = Vec::new();
    let count = input.read_count().ok()?;
    let mut index = 0;
    while index < count {
        let id = ItemId::decode(input).ok()?;
        let name = Name::decode(input).ok()?;
        let item = PackedFunction::decode(input).ok()?;
        functions.push((id, name, item));
        index += 1;
    }
    let mut declarations: Vec<(ItemId, Name, PackedDeclaration)> = Vec::new();
    let count = input.read_count().ok()?;
    let mut index = 0;
    while index < count {
        let id = ItemId::decode(input).ok()?;
        let name = Name::decode(input).ok()?;
        let item = PackedDeclaration::decode(input).ok()?;
        declarations.push((id, name, item));
        index += 1;
    }
    let mut foreign: Vec<Name> = Vec::new();
    let count = input.read_count().ok()?;
    let mut index = 0;
    while index < count {
        foreign.push(Name::decode(input).ok()?);
        index += 1;
    }
    Some(Unit {
        functions,
        declarations,
        foreign,
    })
}

fn damaged(path: &str) -> String {
    format!("error: {} is damaged or was written by another version of the compiler", path)
}

fn can_be_main(function: &mir::Function<'_>) -> bool {
    function.generics.parameter_count == 0
        && function.parameters.len() == 0
        && matches!(function.result, mir::Ty::Int(mir::IntTy::U8))
}
