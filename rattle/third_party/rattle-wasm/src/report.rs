use crate::compiler::Compiler;
use crate::driver::Output;

pub fn summary(compiler: &Compiler<'_>, output: &Output) -> String {
    let mut text = String::new();
    text.push_str(&format!(
        "wasm bytes: {}\nfunctions: {}\npasses: {}\nwitnesses: {}\ndispatch rows: {}\n",
        output.wasm.len(),
        output.functions,
        output.passes,
        output.witnesses,
        output.keys
    ));
    text.push_str("imports:\n");
    let mut index = 0;
    while index < compiler.carried.imports.len() {
        let import = &compiler.carried.imports[index];
        let from = if import.shape == crate::compiler::SHAPE_SYSTEM {
            "sys"
        } else if import.shape == crate::compiler::SHAPE_FOREIGN {
            "foreign"
        } else {
            "rattle"
        };
        text.push_str(&format!("  {}.{} ({} arguments)\n", from, import.name, import.arity));
        index += 1;
    }
    text.push_str(&format!(
        "statements compiled to traps: {}\n",
        compiler.unsupported.len()
    ));
    index = 0;
    while index < compiler.unsupported.len() {
        let entry = &compiler.unsupported[index];
        text.push_str(&format!("  {}: {}\n", entry.function, entry.reason));
        index += 1;
    }
    text
}

pub fn census(compiler: &Compiler<'_>) -> String {
    let mut names: Vec<&String> = Vec::new();
    for name in compiler.census.keys() {
        names.push(name);
    }
    names.sort();
    let mut text = String::new();
    for name in names {
        let count = match compiler.census.get(name) {
            Some(count) => *count,
            None => 0,
        };
        text.push_str(&format!("{}\t{}\n", name, count));
    }
    text
}
