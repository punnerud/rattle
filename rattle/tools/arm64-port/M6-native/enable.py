#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Enable native O3 in a fresh native build archive after M6-mir."""
from pathlib import Path
import runpy
import sys

here = Path(__file__).resolve().parent
work = Path(sys.argv[1]).resolve()
root = work / "tree/rattle"
manifest = work / "tree.crates"
src = root / "compiler/backend/codegen/src"
if (root / "../.git").exists() or root.resolve() != root or str(root) not in manifest.read_text():
    raise SystemExit("expected an isolated, repathed archive")
if (root / "build/compiler/cli/source-hash/src/lib.rt").exists():
    raise SystemExit("stage before generating compiler_source")
if (src / "native.rt").exists():
    raise SystemExit("already enabled")

def patch(path, marker, changes):
    head, suffix = path.read_text().split(marker)
    for old, new in changes:
        if suffix.count(old) != 1:
            raise ValueError((path, old))
        suffix = suffix.replace(old, new)
    path.write_text(head + marker + suffix)

patch(src / "linked.rt", "pub fn mac_beside(", [
    ("(link::Rope, Unlinked)", "(link::Rope, Unlinked, usize)"),
    ("(entry, definitions, first)", "(entry, mut definitions, first)"),
    ("let mut batches", "let selected = crate::native::replace(crates, &mut definitions, limits);\n    let mut batches"),
    ("Ok((executable, unlinked))", "Ok((executable, unlinked, selected))")])
patch(root / "compiler/backend/build/src/generate.rt", "fn mac_object(", [
    ("(bytes, unlinked)", "(bytes, unlinked, selected)"),
    ("count_offered(generator, crates)", "count_offered(Generator::Optimizing, crates)"),
    ("optimized: report.optimized", "optimized: selected")])
patch(root / "compiler/cli/rattle/src/build/whole.rt", "experimental ARM64 O3 MIR:", [
    ('baseline emission, 0 optimized machine functions",\n            built.rewrites',
     'native selection, {} optimized machine functions",\n            built.rewrites, built.optimized')])
patch(src / "lib.rt", "mod callees;", [("mod code;", "mod native;\nmod pairs;\nmod forward;\nmod indexed;\nmod pack;\nmod scalar;\nmod fields;\nmod adapter;\nmod tidy;\nmod select;\nmod code;")])
for name in ("pairs.rt", "forward.rt", "indexed.rt", "scalar.rt", "fields.rt"):
    (src / name).write_bytes((here / name).read_bytes())
(src / "pack.rt").write_bytes((here / "pack.rt").read_bytes())
(src / "native.rt").write_bytes((here / "native.rt").read_bytes())
(src / "select.rt").write_bytes((here / "../M6-o3/select.rt").read_bytes())
(src / "tidy.rt").write_bytes((here / "../M6-tidy/tidy.rt").read_bytes())
adapter = (here / "../M6-abi/adapter.rt").read_text()
(src / "adapter.rt").write_text(adapter.replace(", wrong: bool", "").replace("if wrong { 1 } else { 0 }", "0"))

# Use the same graph for target edits, hash_compiler, both manifests and
# selfbuild. The two helper modules can compile as standalone crate roots.
backend = root / "compiler/backend"
opt = "codegen/optimizing/"


def deps(labels):
    return "".join(f'        "//compiler/backend/{label}",\n' for label in labels)


def helper(name, source, labels):
    crate = backend / opt / name
    (crate / "src").mkdir(parents=True)
    (crate / "src/lib.rt").write_bytes((backend / opt / source).read_bytes())
    (crate / "BUILD.bazel").write_text(
        'load("//bazel:rules.bzl", "rattle_library")\n\n'
        f'rattle_library(\n    name = "{name}",\n    proves_on_build = False,\n'
        '    deps = [\n' + deps(labels) + '        "//library/std",\n    ],\n)\n'
    )


helper("o3_load", "passes/src/load.rt", [
    opt + "ir/ids", opt + "ir/mid", opt + "ir/mid_func", opt + "ir/refusal",
    "codegen/common/graph:o3_graph", "hooks",
])
helper("o3_eval", "passes/simplify/src/values/eval.rt", [
    "x86/machine", opt + "ir/mid", opt + "support",
])
extra = deps([
    opt + "lowering:to_mid", opt + "ir/mid", opt + "ir/mid_func", opt + "ir/ids",
    "x86/machine", "arm64/encode:arm64_encode", opt + "o3_load", opt + "o3_eval",
])
patch(src.parent / "BUILD.bazel", "    deps = [", [
    ('        "//library/std",', '        "//library/std",\n' + extra.rstrip()),
])

runpy.run_path(str(here / "../M6-bool/enable.py"))["enable"](backend)
runpy.run_path(str(here / "enable-exe.py"))["stage"](work)
runpy.run_path(str(here / "enable-object.py"))["stage"](work)
# Local rewrites may still apply after whole-function selection declines.
patch(root / "compiler/cli/rattle/src/notes.rt", "pub fn of_build(", [
    ("O3 declined {} of {} functions, which aren't optimized",
     "O3 declined {} of {} functions for whole-function selection")])
runpy.run_path(str(here / "enable-whole.py"))["stage"](work)
runpy.run_path(str(here / "enable-report.py"))["stage"](work)

# Give only the experimental object route a lane context with native
# Boolean results. Leave compile_crate_noting and its contracts untouched.
steps = backend / "build/src/steps.rt"
source = steps.read_text()
original = source.split("pub fn compile_crate_noting<level l>(", 1)[1]
body = original.split("\n{\n", 1)[1].split("\n}\n", 1)[0]
context = "    let mut context = context::of_bodies(crates, rewrite.limits(), pool);"
if body.count(context) != 1 or not body.endswith("    Ok(Pieces::new(pieces))"):
    raise ValueError("review object lane setup")
body = body.replace(context, context + "\n    context.native_bools = true;")
steps.write_text(source + """

// Experimental unproved ARM64 object emission only.
pub fn compile_mac_pieces(
    crates: &[Bodies],
    rewrite: &Rewrite,
    fallbacks: &mut Vec<Fallback>,
    workers: &mut Vec<Worker>,
    pool: &Pool,
) -> Result<Pieces, BuildError> {
    let uses_copies = true;
""" + body + "\n}\n")
patch(backend / "build/src/lib.rt", "pub use steps::{", [
    ("compile_crate, compile_crate_noting,", "compile_crate, compile_crate_noting, compile_mac_pieces,")])
patch(backend / "build/objects/src/optimize.rt", "let rewrite = rewrite.ok_or", [
    ("let pieces = compile_crate_noting(crates, &rewrite, true, &mut fallbacks, workers, pool)?;",
     """let pieces = if native_mac {
        backend::compile_mac_pieces(crates, &rewrite, &mut fallbacks, workers, pool)?
    } else {
        compile_crate_noting(crates, &rewrite, true, &mut fallbacks, workers, pool)?
    };""")])
runpy.run_path(str(here / "enable-stride.py"))["stage"](work)

# Reuse the merged object path for unproved native Mach-O builds
# with C crossings. Keep all version, item and foreign-ID checks.
cli = root / "compiler/cli"
app = cli / "rattle/src"
patch(app/"build.rt", "steps::check_versions(&build.versions)?;", [
    ("whole::write_executable(arguments, &build.bodies, pool)?;",
     "whole::write_executable(arguments, build.bodies, pool)?;")])
patch(app/"build/whole.rt", "pub fn write_executable(", [
    ("bodies: &[Bodies],", "mut bodies: Vec<Bodies>,"),
    ("for it in bodies {", "for it in &bodies {"),
    ("hints: bodies,", "hints: &bodies,"),
    ("Bodies::undefined(bodies, main)", "Bodies::undefined(&bodies, main)"),
    ("    let program = Program {", """    if arguments.target == BuildTarget::Arm64Macos {
        let roots = driver::mac_roots(&mut bodies, main);
        if roots.len() > 1 {
            let merged = Bodies::program(bodies, roots).map_err(
                |name| format!("error: two items have the id of `{}`", name.as_str()),
            )?;
            let object = crate::bodies::compile(arguments, vec![merged], pool)?;
            return steps::link_hosted_mach_object(arguments, vec![object], pool);
        }
    }
    let program = Program {""")])
patch(app/"bodies.rt", "pub fn object(", [
    ("\nfn compile(arguments:", "\npub(crate) fn compile(arguments:")])
patch(cli/"src/steps.rt", "pub fn write_mach_executable(", [
    ("\nfn link_hosted_mach_object(", "\npub fn link_hosted_mach_object(")])
runpy.run_path(str(here / "enable-powers.py"))["stage"](work)

# Match the caller's naming-hint policy without dropping linked or foreign items.
bodies_src = backend / "bodies/src/bodies.rt"
patch(bodies_src, "impl Bodies {", [
    ("    fn summarized(&self) -> Bodies {", """    pub fn mac_reached(crates: &[Bodies], mut roots: Vec<ItemId>) -> HashSet<ItemId> {
        for it in crates {
            for declared in &it.declarations {
                if let Declaration::Static(_) = declared.declaration.get() {
                    roots.push(declared.id);
                }
            }
        }
        reached_in(crates, roots, Visible::All)
    }

    pub fn remove_mac_metadata(
        &mut self, unused: &HashSet<ItemId>, dropped: &HashSet<ItemId>, kept: &HashSet<ItemId>,
    ) {
        // Imports with different Rust paths may share the same external symbol.
        self.foreign.retain(|name| {
            let id = object::foreign_id(name.as_str());
            !dropped.contains(&id) || kept.contains(&id)
        });
        self.declarations.retain(|it| !unused.contains(&it.id));
    }

    pub fn refresh_mac_summaries(&mut self) {
        for function in &mut self.functions {
            if let Some(source) = &mut function.source {
                source.summary = Summary::of(&source.function.get(), source.summary.hint);
            }
        }
    }

    fn summarized(&self) -> Bodies {""")])

driver = root / "compiler/driver/src"
patch(driver/"lib.rt", "pub use bodies::{", [("add_crossings};", "add_crossings, mac_roots};")])
with (driver/"bodies.rt").open("a") as stream:
    stream.write("""

// Crossing metadata includes imports as well as exports. Retaining
// every import as an entry point would pull unused Darwin symbols in.
pub fn mac_roots(crates: &mut Vec<Bodies>, main: ItemId) -> Vec<ItemId> {
    let mut roots = vec![main];
    let mut crossings = Vec::new();
    for it in crates.as_slice() {
        for item in it.declarations() {
            if let mir::Declaration::Static(data) = item.declaration.get()
                && let mir::Constant::Aggregate(_, _, fields) = &data.initial
                && let Some(bytes) = fields.as_bytes()
                && Crossing::is_in(item.id, bytes)
                && let Some(crossing) = Crossing::from_bytes(bytes)
            {
                if matches!(crossing.role(), foreign::Role::Entry) && crossing.symbol().is_some() {
                    roots.push(crossing.function());
                }
                crossings.push(crossing);
            }
        }
    }
    if crossings.is_empty() { return roots; }
    for it in crates.as_mut_slice() {
        it.refresh_mac_summaries();
    }
    let reached = Bodies::mac_reached(crates.as_slice(), roots.clone());
    // Thread cleanup belongs to a hosted image. Include its dependencies
    // before discarding metadata for otherwise unreachable imports.
    let mut hosted = roots.len() > 1;
    for crossing in &crossings {
        if reached.contains(&crossing.function()) {
            hosted = true;
        }
    }
    if !hosted { return roots; }
    for crossing in &crossings {
        if matches!(crossing.role(), foreign::Role::ThreadEnd) {
            roots.push(crossing.function());
        }
    }
    let live = Bodies::mac_reached(crates.as_slice(), roots.clone());
    let mut unused = HashSet::new();
    let mut dropped = HashSet::new();
    let mut kept = HashSet::new();
    for crossing in crossings {
        let id = crossing.function();
        let constant = Crossing::constant_of(id);
        if matches!(crossing.role(), foreign::Role::Import | foreign::Role::ShimImport)
            && let Some(name) = crossing.symbol()
        {
            let adapter = foreign::adapter_name(crossing.name().as_str());
            let set = if live.contains(&id) { &mut kept } else { &mut dropped };
            set.insert(object::foreign_id(name.as_str()));
            set.insert(object::foreign_id(adapter.as_str()));
        }
        if live.contains(&id) {
            roots.push(id);
            roots.push(constant);
        } else {
            unused.insert(constant);
        }
    }
    for it in crates.as_mut_slice() {
        it.remove_mac_metadata(&unused, &dropped, &kept);
    }
    roots
}
""")
