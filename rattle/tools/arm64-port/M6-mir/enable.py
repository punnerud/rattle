# SPDX-License-Identifier: Apache-2.0
"""Stage a separate, unproved whole-program MIR optimizer for macOS."""
from pathlib import Path
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
    raise SystemExit("expected a native build archive")
root = tree / "rattle/compiler"
changes = {}


def read(file):
    if file not in changes:
        changes[file] = (root / file).read_text()
    return changes[file]


def replace(file, old, new):
    text = read(file)
    if text.count(old) != 1:
        raise ValueError(f"review {file}: {old}")
    changes[file] = text.replace(old, new)


def variant(file, start, name, transform):
    # Keep the original ELF functions and their proof contracts intact.
    # Reuse their preparation and validation steps in an unproved sibling.
    text = read(file)
    i = text.index(start)
    j = text.index("\nwhere\n" if "<level" in start else "\n    ensures ", i)
    k = text.index("\n{\n", j)
    end = text.index("\n}\n", k) + 2
    signature = text[i:j].replace(start, name, 1)
    changes[file] = text + "\n" + signature + transform(text[k:end]) + "\n"


program = "backend/codegen/src/program.rt"
changes[program] = read(program) + """
pub(crate) fn mac_runtime(
    main: Declaration, calls: &Calls, fills: &Fills, limits: CompilationConfig,
    config: RuntimeConfig,
) -> Vec<Object> {
    unproved_runtime(main, Starter::MacosArm64, calls, fills, limits, config, tables::stack_reserve())
}
"""

linked = "backend/codegen/src/linked.rt"
variant(linked, "fn with_runtime(", "fn with_mac_runtime(", lambda s: s.replace(
    "runtime_objects(main, calls, &found, limits, config)?",
    "crate::program::mac_runtime(main, calls, &found, limits, config)"))
variant(linked, "pub fn executable_beside<level l>(", "pub fn mac_beside(", lambda s: s.replace(
    "with_runtime(", "with_mac_runtime(").replace("link::link(all, pool)", "macho::link_macho_object(all, pool)"))
replace("backend/codegen/BUILD.bazel", '        "//compiler/backend/link",\n',
        '        "//compiler/backend/link",\n        "//compiler/backend/macho",\n')
replace("backend/codegen/src/lib.rt", "pub use linked::{", "pub use linked::{mac_beside, ")

gen = "backend/build/src/generate.rt"
variant(gen, "pub(crate) fn executable<level l>(", "pub(crate) fn mac_object(", lambda s: s.replace(
    "let generator = config.generator();", "let generator = Generator::Baseline;").replace(
    "executable_beside(", "codegen::mac_beside("))
for file, required in [(linked, "macho::link_macho_object(all, pool)"), (linked, "crate::program::mac_runtime("),
                       (gen, "let generator = Generator::Baseline;"), (gen, "codegen::mac_beside(")]:
    if read(file).count(required) != 1:
        raise ValueError(f"review {file}: {required}")

backend = "backend/build/src/lib.rt"
changes[backend] = read(backend) + """
pub fn mac_mir(
    program: Program<'_>, mut config: Config, pool: &Pool,
) -> Result<Built, BuildError> {
    let units = passes::run(config.passes(), program, pool)?;
    let mut workers = Vec::new();
    let profile = Worker::profile_of(&workers);
    let optimized = optimize::run(
        units, config.optimizer_mut(), program, &profile, &Outgrown::none(), pool,
    )?;
    generate::mac_object(&optimized, config, program, &mut workers, pool)
}
"""

args = "cli/src/arguments.rt"
replace(args, "if is_o3 && self.target == BuildTarget::Arm64Macos && writes_code(self.step, self.writes_mir) {",
        """if is_o3 && self.target == BuildTarget::Arm64Macos && writes_code(self.step, self.writes_mir)
            && !(matches!(self.step, Step::Build) && self.is_whole_program
                && self.profile.is_none() && !self.refuses_fallback)
        {""")
whole = "cli/rattle/src/build/whole.rt"
text = read(whole)
replace(whole, text[text.index("    // This whole-program writer"):text.index("    let (mut crates")], "")
anchor = "    let message = match proved::build(arguments, program, config::of(arguments), pool) {"
replace(whole, anchor, """    if arguments.target == BuildTarget::Arm64Macos {
        let config = config::of(arguments).keeping_atomics();
        let built = proved::worded(arguments, backend::mac_mir(program, config, pool))?;
        crate::notes::of_build(&built, arguments.wants_notes())?;
        disk::note(&format!(
            "experimental ARM64 O3 MIR: {} rewrite runs, baseline emission, 0 optimized machine functions",
            built.rewrites
        ))?;
        return disk::write_executable(arguments.output, &built.bytes);
    }
""" + anchor)
for file, text in changes.items():
    (root / file).write_text(text)
