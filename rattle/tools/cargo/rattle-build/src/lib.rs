// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! Build Rattle crates from a Cargo build script, prove them first if asked, and link them into the
//! Rust program, with generated bindings. See `tools/cargo/README.md`.
//!
//! ```no_run
//! // build.rs
//! fn main() {
//!     rattle_build::Config::new()
//!         .crate_("parser", "rattle/parser/src/lib.rt")
//!         .prove(true)
//!         .compile();
//! }
//! ```
//!
//! and in the crate, once: `include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));`
//!
//! What it runs, in order (each step's command goes to `OUT_DIR/rattle/rattle-build.log`):
//!
//! 1. with `.prove(true)`, `tools/prove/rattle-prove --prove-only` over the crates that are proved;
//!    a refusal fails the build with the prover's message;
//! 2. `tools/rattle-mac/crates.py plan` and `tools/arm64-port/W6.3/selfbuild.py build`, as
//!    `tools/rattle-mac/build.sh` runs them: `interface`, `codegen-interface` and `object --baseline`
//!    of every crate, `--target aarch64-macos`, into a content-keyed store shared with build.sh;
//! 3. `rattle link --unproved` of those objects and a generated host crate whose `main` parks, which
//!    gives a Mach-O object with the exports and the runtime; its `_main` is renamed
//!    `_rattle_build_start` (see `macho.rs`);
//! 4. clang of the runtime's C half (`compiler/backend/runtime/darwin`), and one static library;
//! 5. the bindings, from the exports' headers, checked against the object's symbols.

mod bindings;
#[doc(hidden)]
pub mod macho;

use std::collections::BTreeSet;
use std::env;
use std::fmt::Write as _;
use std::fs;
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

const LIBRARY: [&str; 7] = ["core", "os", "access", "heap", "global", "alloc", "std"];
const HOST: &str = "rattle_build_host";
/// The names that Rust and the Rattle object know each other by. Each package adds its own name to them, so that a
/// program can have several, each with a runtime of its own.
const START: &str = "rattle_build_start";
const PARK: &str = "rattle_build_park";
const ARCHIVE: &str = "rattle_build_objects";
const RUNTIME: &str = include_str!("runtime.rs");
const LIBRARY_RUNTIME: &str = include_str!("library_runtime.rs");

/// The host crate: a `main` that hands the thread to Rust, and one import, which also makes the link
/// hosted. (A program that imports nothing is linked standalone, and drops an export that only C calls:
/// BUGS1's `early`.)
const HOST_MAIN: &str = "//! Written by rattle-build: the Rattle program's `main`, which parks its thread in Rust once the\n\
//! runtime is set up (see rattle_runtime in the generated bindings).\n\
\n\
unsafe extern \"C\" {\n    safe fn rattle_build_park();\n}\n\
\n\
fn main() -> u8 {\n    rattle_build_park();\n    0\n}\n";

struct CrateSpec {
    name: String,
    root: PathBuf,
    deps: Vec<String>,
    proved: bool,
}

/// What [`Config::try_compile`] made.
pub struct Built {
    /// The generated Rust file, `OUT_DIR/rattle_bindings.rs`.
    pub bindings: PathBuf,
    /// The static library: the Rattle object and the runtime's C half.
    pub library: PathBuf,
}

/// The Rattle crates of one Rust package. They share a Rattle runtime, so give them all to one `Config`. Another
/// package's have a runtime of their own: don't free or use a handle of one through the other.
pub struct Config {
    crates: Vec<CrateSpec>,
    prove: bool,
    jobs: Option<usize>,
    stack_size: Option<u64>,
    out_dir: Option<PathBuf>,
    fixed_names: bool,
    panic_function: Option<String>,
}

impl Default for Config {
    fn default() -> Self {
        Config::new()
    }
}

impl Config {
    pub fn new() -> Config {
        Config { crates: Vec::new(), prove: false, jobs: None, stack_size: None, out_dir: None, fixed_names: false, panic_function: None }
    }

    /// A Rattle crate: its name and its root (`src/lib.rt`), relative to the package. It depends on
    /// `core` unless [`Config::deps`] says otherwise. Give crates dependencies first.
    pub fn crate_(mut self, name: &str, root: impl AsRef<Path>) -> Config {
        self.crates.push(CrateSpec {
            name: name.to_string(),
            root: root.as_ref().to_path_buf(),
            deps: vec!["core".to_string()],
            proved: true,
        });
        self
    }

    /// The last crate's dependencies: library crates (`core`, `std`, ...) and crates given before it.
    pub fn deps(mut self, deps: &[&str]) -> Config {
        let last = self.crates.last_mut().expect("rattle-build: deps() comes after a crate_()");
        last.deps = deps.iter().map(|d| d.to_string()).collect();
        self
    }

    /// The last crate is never proved, even with `.prove(true)`. Its wrappers are all `unsafe fn`.
    pub fn unproved(mut self) -> Config {
        self.crates.last_mut().expect("rattle-build: unproved() comes after a crate_()").proved = false;
        self
    }

    /// Run rattle-prove over the crates first, and fail the build if a proof fails.
    pub fn prove(mut self, prove: bool) -> Config {
        self.prove = prove;
        self
    }

    /// Processes for the Rattle steps and threads for the prover (default: cargo's NUM_JOBS, at most 4).
    pub fn jobs(mut self, jobs: usize) -> Config {
        self.jobs = Some(jobs.max(1));
        self
    }

    /// `rattle link --stack-size`: the size of each Rattle stack (default 8 MiB, or `ulimit -s`).
    pub fn stack_size(mut self, bytes: u64) -> Config {
        self.stack_size = Some(bytes);
        self
    }

    /// Where to write (default: OUT_DIR).
    pub fn out_dir(mut self, dir: impl AsRef<Path>) -> Config {
        self.out_dir = Some(dir.as_ref().to_path_buf());
        self
    }

    /// For `library.sh`: its C code calls the start by its plain name, and the bindings start through that code.
    #[doc(hidden)]
    pub fn fixed_names(mut self) -> Config {
        self.fixed_names = true;
        self
    }

    /// For `library.sh`: a C function of its own that a panic jumps to, which mustn't return.
    #[doc(hidden)]
    pub fn panic_function(mut self, name: &str) -> Config {
        self.panic_function = Some(name.to_string());
        self
    }

    /// What this package adds to the names of the start.
    fn own_names(&self) -> String {
        if self.fixed_names {
            return String::new();
        }
        let part = |name| env::var(name).map(|v| format!("_{v}")).unwrap_or_default();
        let own = part("CARGO_PKG_NAME") + &part("CARGO_PKG_VERSION");
        own.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect()
    }

    /// Builds, links and binds, as [`Config::try_compile`], and ends the build script with the error.
    pub fn compile(self) -> Built {
        match self.try_compile() {
            Ok(built) => built,
            Err(error) => {
                eprintln!("{error}");
                std::process::exit(1);
            }
        }
    }

    pub fn try_compile(self) -> Result<Built, String> {
        Build::new(self)?.execute()
    }
}

struct Build {
    config: Config,
    out: PathBuf,
    work: PathBuf,
    rattle: PathBuf,
    tree: PathBuf,
    jobs: usize,
    log: fs::File,
    started: Instant,
}

fn fail<T>(text: impl Into<String>) -> Result<T, String> {
    Err(format!("error: rattle-build: {}", text.into()))
}

fn absolute(path: &Path) -> Result<PathBuf, String> {
    fs::canonicalize(path).or_else(|e| fail(format!("{}: {e}", path.display())))
}

fn on_path(program: &str) -> Option<PathBuf> {
    env::var_os("PATH")?.to_str()?.split(':').map(|d| Path::new(d).join(program)).find(|p| p.is_file())
}

/// Every file of a crate's folder that its steps read, and the folders (so that a new file counts).
fn crate_files(folder: &Path, out: &mut Vec<PathBuf>) {
    for sub in ["src", "specs", "lemmas", "proofs"] {
        walk(&folder.join(sub), out);
    }
    let build = folder.join("BUILD.bazel");
    if build.is_file() {
        out.push(build);
    }
}

fn walk(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    out.push(dir.to_path_buf());
    let mut entries: Vec<_> = entries.filter_map(|e| e.ok()).map(|e| e.path()).collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            walk(&path, out);
        } else {
            out.push(path);
        }
    }
}

/// The folder of a crate whose root is `FOLDER/src/lib.rt`, else the root's own folder.
fn crate_folder(root: &Path) -> PathBuf {
    let parent = root.parent().unwrap_or(Path::new("."));
    if parent.file_name().is_some_and(|n| n == "src") {
        parent.parent().unwrap_or(parent).to_path_buf()
    } else {
        parent.to_path_buf()
    }
}

/// Writes the file only if its bytes change, so that its time stays.
fn write_if_changed(path: &Path, bytes: &[u8]) -> Result<(), String> {
    if fs::read(path).ok().as_deref() == Some(bytes) {
        return Ok(());
    }
    fs::write(path, bytes).or_else(|e| fail(format!("can't write {}: {e}", path.display())))
}

/// A `mkdir` lock, as build.sh and the build slots take them; removed on drop.
struct Lock(Option<PathBuf>);

impl Lock {
    fn take(path: Option<PathBuf>) -> Lock {
        if let Some(p) = &path {
            while fs::create_dir(p).is_err() {
                std::thread::sleep(std::time::Duration::from_secs(2));
            }
        }
        Lock(path)
    }
}

impl Drop for Lock {
    fn drop(&mut self) {
        if let Some(p) = &self.0 {
            let _ = fs::remove_dir(p);
        }
    }
}

impl Build {
    fn new(config: Config) -> Result<Build, String> {
        if config.crates.is_empty() {
            return fail("no crates: call crate_() first");
        }
        for (var, want) in [("TARGET", "aarch64-apple-darwin"), ("HOST", "aarch64-apple-darwin")] {
            if let Ok(value) = env::var(var) {
                if value != want {
                    return fail(format!("{var} is {value}: Rattle's native backend builds for {want} only"));
                }
            }
        }
        let out = match &config.out_dir {
            Some(d) => d.clone(),
            None => PathBuf::from(env::var_os("OUT_DIR").ok_or("error: rattle-build: no OUT_DIR (run from build.rs)")?),
        };
        let work = out.join("rattle");
        fs::create_dir_all(&work).or_else(|e| fail(format!("{}: {e}", work.display())))?;
        let out = absolute(&out)?;
        let work = absolute(&work)?;

        for var in ["MACOSX_DEPLOYMENT_TARGET", "RATTLE_BIN", "RATTLE_SRC", "RATTLE_STORE", "RATTLE_PROVE", "RATTLE_PROVE_SOURCE", "RATTLE_PROVE_CACHE",
            "RATTLE_PROVE_THREADS", "RATTLE_PROVE_KEY_CACHE", "RATTLE_BUILD_SLOT"]
        {
            println!("cargo:rerun-if-env-changed={var}");
        }
        let rattle = match env::var_os("RATTLE_BIN") {
            Some(p) => PathBuf::from(p),
            None => on_path("rattle").ok_or("error: rattle-build: no rattle: set RATTLE_BIN or put `rattle` on PATH")?,
        };
        let rattle = absolute(&rattle)?;
        println!("cargo:rerun-if-changed={}", rattle.display());
        let src = PathBuf::from(env::var_os("RATTLE_SRC").ok_or(
            "error: rattle-build: set RATTLE_SRC to Rattle's source tree (its rattle/ folder, with library/ and tools/)",
        )?);
        let tree = if src.join("library/core").is_dir() { src } else { src.join("rattle") };
        if !tree.join("library/core").is_dir() || !tree.join("tools/rattle-mac/crates.py").is_file() {
            return fail(format!("RATTLE_SRC: {} has no library/core and tools/rattle-mac", tree.display()));
        }
        let tree = absolute(&tree)?;
        let jobs = config.jobs.unwrap_or_else(|| {
            env::var("NUM_JOBS").ok().and_then(|j| j.parse().ok()).unwrap_or(2usize).clamp(1, 4)
        });
        let log = fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(work.join("rattle-build.log"))
            .or_else(|e| fail(format!("rattle-build.log: {e}")))?;
        Ok(Build { config, out, work, rattle, tree, jobs, log, started: Instant::now() })
    }

    fn note(&mut self, text: &str) {
        let _ = writeln!(self.log, "[{:7.1}s] {text}", self.started.elapsed().as_secs_f64());
    }

    /// Runs a command, with its output in `WORK/NAME.out` and `NAME.err`; fails with `what` and the
    /// last lines of its standard error.
    fn run(&mut self, name: &str, command: &mut Command) -> Result<String, String> {
        let line = format!("{:?}", command).replace('"', "");
        self.note(&format!("run {name}: {line}"));
        let t = Instant::now();
        let output = command.output().or_else(|e| fail(format!("{name}: can't run it: {e}")))?;
        let _ = fs::write(self.work.join(format!("{name}.out")), &output.stdout);
        let _ = fs::write(self.work.join(format!("{name}.err")), &output.stderr);
        self.note(&format!("    {name}: {} in {:.1}s", output.status, t.elapsed().as_secs_f64()));
        let stdout = String::from_utf8_lossy(&output.stdout).into_owned();
        if !output.status.success() {
            let err = String::from_utf8_lossy(&output.stderr);
            let lines: Vec<&str> = err.lines().collect();
            let shown = lines[lines.len().saturating_sub(60)..].join("\n");
            return fail(format!(
                "{name} failed ({}); the last lines of {}:\n{shown}\n{}",
                output.status,
                self.work.join(format!("{name}.err")).display(),
                stdout.lines().rev().take(20).collect::<Vec<_>>().into_iter().rev().collect::<Vec<_>>().join("\n")
            ));
        }
        Ok(stdout)
    }

    fn execute(mut self) -> Result<Built, String> {
        self.note(&format!("rattle-build: rattle {}, tree {}, {} jobs", self.rattle.display(), self.tree.display(), self.jobs));
        // The crates, with absolute roots; and every file of theirs, for cargo.
        let mut specs = Vec::new();
        let mut names = BTreeSet::new();
        for c in &self.config.crates {
            let valid = !c.name.is_empty() && !c.name.starts_with(|ch: char| ch.is_ascii_digit())
                && c.name.chars().all(|ch| ch.is_ascii_alphanumeric() || ch == '_');
            if !valid || LIBRARY.contains(&c.name.as_str()) || c.name == HOST || !names.insert(c.name.clone()) {
                return fail(format!("`{}` can't name a crate (an identifier, not a library crate's, once)", c.name));
            }
            for d in &c.deps {
                if !LIBRARY.contains(&d.as_str()) && !specs.iter().any(|s: &CrateSpec| &s.name == d) {
                    return fail(format!("{} depends on {d}, which is neither a library crate nor given before it", c.name));
                }
            }
            let root = absolute(&c.root).map_err(|e| format!("{e} (the root of crate {})", c.name))?;
            specs.push(CrateSpec { name: c.name.clone(), root, deps: c.deps.clone(), proved: c.proved });
        }
        let mut files = Vec::new();
        for s in &specs {
            crate_files(&crate_folder(&s.root), &mut files);
        }
        for f in &files {
            println!("cargo:rerun-if-changed={}", f.display());
        }
        let slot = env::var_os("RATTLE_BUILD_SLOT").map(PathBuf::from);

        // 1. Proofs.
        let proved: Vec<&CrateSpec> = specs.iter().filter(|s| self.config.prove && s.proved).collect();
        if !proved.is_empty() {
            self.prove(&proved, slot.clone())?;
        }

        // 2. The Rattle steps, as build.sh's phases 1 and 2.
        let host_dir = self.work.join("host/src");
        fs::create_dir_all(&host_dir).or_else(|e| fail(format!("{}: {e}", host_dir.display())))?;
        write_if_changed(&host_dir.join("main.rt"), HOST_MAIN.as_bytes())?;
        let mut host_deps: Vec<String> = Vec::new();
        for s in &specs {
            for d in s.deps.iter().filter(|d| LIBRARY.contains(&d.as_str())).chain(std::iter::once(&s.name)) {
                if !host_deps.contains(d) {
                    host_deps.push(d.clone());
                }
            }
        }
        let mut crates_file = String::from("# Written by rattle-build.\n");
        for s in &specs {
            let _ = writeln!(crates_file, "{} {} {}", s.name, s.root.display(), s.deps.join(" "));
        }
        let _ = writeln!(crates_file, "{HOST} {} {}", host_dir.join("main.rt").display(), host_deps.join(" "));
        let crates_path = self.work.join("rattle-build.crates");
        write_if_changed(&crates_path, crates_file.as_bytes())?;
        let mac = self.tree.join("tools/rattle-mac");
        let plan_dir = self.work.join("plan");
        fs::create_dir_all(&plan_dir).or_else(|e| fail(format!("{}: {e}", plan_dir.display())))?;
        let program = self.run(
            "plan",
            Command::new("python3").arg(mac.join("crates.py")).arg("plan").arg(&crates_path).arg(self.tree.join("library")).arg(&plan_dir),
        )?;
        if program.trim() != HOST {
            return fail(format!("crates.py made {} the program, not {HOST}", program.trim()));
        }
        let store = self.store()?;
        let objects = {
            let _slot = Lock::take(slot.clone());
            let _store_lock = Lock::take(Some(PathBuf::from(format!("{}.lock", store.display()))));
            let _ = fs::remove_file(store.join("last-build.json"));
            let built = self.run(
                "selfbuild",
                Command::new("python3")
                    .arg(self.tree.join("tools/arm64-port/W6.3/selfbuild.py"))
                    .arg("build")
                    .arg("--rattle")
                    .arg(&self.tree)
                    .arg("--crates")
                    .arg(plan_dir.join("rattle.crates"))
                    .arg("--stage1")
                    .arg(&self.rattle)
                    .arg("--store")
                    .arg(&store)
                    .args(["--compile-target", "aarch64-macos", "--jobs", &self.jobs.to_string()]),
            );
            let _ = fs::copy(store.join("last-build.json"), self.work.join("last-build.json"));
            let built = match built {
                Ok(text) => text,
                Err(e) => {
                let problems = Command::new("python3")
                    .arg("-c")
                    .arg("import json,sys\nfor p in json.load(open(sys.argv[1]))['problems']:\n print('--- %s %s:' % (p['crate'], p['step']))\n print('\\n'.join(p['text'].rstrip().splitlines()[-40:]))")
                    .arg(self.work.join("last-build.json"))
                    .output()
                    .map(|o| String::from_utf8_lossy(&o.stdout).into_owned())
                    .unwrap_or_default();
                return Err(format!("{e}\n{problems}"));
                }
            };
            self.note(&format!("    selfbuild: {}", built.lines().filter(|l| l.starts_with("ok ")).collect::<Vec<_>>().join("; ")));
            let names = self.run(
                "names",
                Command::new("python3")
                    .arg("-c")
                    .arg("import json,sys\nprint(' '.join(sorted((r['name'] for r in json.load(open(sys.argv[1]))['rattle']), key=lambda n: n + '.object')))")
                    .arg(plan_dir.join("plan.json")),
            )?;
            let mut objects = Vec::new();
            for name in names.split_whitespace() {
                let path = self.run(
                    "keys",
                    Command::new("python3").arg(mac.join("crates.py")).arg("keys").arg(self.work.join("last-build.json")).arg(&store).arg(name).arg("object"),
                )?;
                objects.push(PathBuf::from(path.trim()));
            }
            objects
        };

        // 3. rattle link, and the start renamed.
        let linked = self.work.join("host.linked.o");
        let _ = fs::remove_file(&linked);
        let mut link = Command::new(&self.rattle);
        link.args(["link", "--library-crates", &LIBRARY.join(","), "--crate-name", HOST, "--output"])
            .arg(&linked)
            .args(["--unproved", "--target", "aarch64-macos"]);
        if let Some(bytes) = self.config.stack_size {
            link.args(["--stack-size", &bytes.to_string()]);
        }
        if let Some(name) = &self.config.panic_function {
            link.args(["--panic-function", name]);
        }
        link.args(&objects);
        self.run("link", &mut link)?;
        let object = fs::read(&linked).or_else(|e| fail(format!("{}: {e}", linked.display())))?;
        let symbols = macho::symbols(&object).map_err(|e| format!("error: rattle-build: {}: {e}", linked.display()))?;
        let own = self.config.own_names();
        let (start, park) = (format!("_{START}{own}"), format!("_{PARK}{own}"));
        let renamed = macho::rename(&object, &[("_main", &start), (&format!("_{PARK}"), &park)])
            .map_err(|e| format!("error: rattle-build: {}: {e}", linked.display()))?;
        let rattle_o = self.work.join("rattle.o");
        write_if_changed(&rattle_o, &renamed)?;

        // 4. The runtime's C half, and the archive.
        let darwin = self.tree.join("compiler/backend/runtime/darwin");
        let mut members = vec![rattle_o];
        // The program's header says what cargo asks rustc for. The C half needs 13.0, so its objects never say less.
        let asked = env::var("MACOSX_DEPLOYMENT_TARGET").unwrap_or_default();
        let major = asked.split('.').next().and_then(|n| n.parse::<u32>().ok()).unwrap_or(0);
        let oldest = format!("-mmacosx-version-min={}", if major < 13 { "13.0" } else { &asked });
        for part in ["shim", "threads"] {
            let o = self.work.join(format!("{part}.o"));
            self.run(
                &format!("clang-{part}"),
                Command::new("clang").args(["-arch", "arm64", "-Wall", "-Werror", "-Werror=unguarded-availability-new", "-O2", &oldest, "-c"]).arg(darwin.join(format!("{part}.c"))).arg("-o").arg(&o),
            )?;
            members.push(o);
        }
        let library = self.out.join(format!("lib{ARCHIVE}.a"));
        let _ = fs::remove_file(&library);
        self.run("ar", Command::new("ar").arg("crs").arg(&library).args(&members))?;

        // 5. The bindings.
        let mut crates = Vec::new();
        for s in &specs {
            let mut krate = bindings::Crate::default();
            let mut rt = Vec::new();
            walk(&s.root.parent().unwrap_or(Path::new(".")).to_path_buf(), &mut rt);
            for f in rt.iter().filter(|f| f.extension().is_some_and(|e| e == "rt")) {
                let text = fs::read_to_string(f).or_else(|e| fail(format!("{}: {e}", f.display())))?;
                let shown = f.strip_prefix(crate_folder(&s.root).parent().unwrap_or(Path::new("/"))).unwrap_or(f);
                bindings::scan(&text, &shown.display().to_string(), &mut krate).map_err(|e| format!("error: rattle-build: {e}"))?;
            }
            crates.push((s.name.clone(), krate));
        }
        bindings::check_symbols(&crates, &symbols, &["main", START]).map_err(|e| format!("error: rattle-build: the bindings and the object differ:\n{e}"))?;
        let mut rust = String::from("// Generated by rattle-build. Include it once per program:\n// include!(concat!(env!(\"OUT_DIR\"), \"/rattle_bindings.rs\"));\n\n");
        for ((name, krate), s) in crates.iter().zip(&specs) {
            rust.push_str(&bindings::generate(name, krate, self.config.prove && s.proved).map_err(|e| format!("error: rattle-build: crate {name}: {e}"))?);
            rust.push('\n');
        }
        if self.config.fixed_names {
            rust.push_str(LIBRARY_RUNTIME);
        } else {
            rust.push_str(&RUNTIME.replace(START, &format!("{START}{own}")).replace(PARK, &format!("{PARK}{own}")));
        }
        let bindings_path = self.out.join("rattle_bindings.rs");
        write_if_changed(&bindings_path, rust.as_bytes())?;

        println!("cargo:rustc-link-search=native={}", self.out.display());
        println!("cargo:rustc-link-lib=static={ARCHIVE}");
        // `ld` crashes on 1 GiB of data without an option, which Cargo gives to this package's programs and tests only.
        // The script is compiled in, since an installed tree may be older than it.
        let script = include_str!("../../../rattle-mac/large-link.sh");
        let option = self.run("large-link", Command::new("bash").args(["-c", script, "large-link.sh"]).arg(&library))?;
        if !option.is_empty() {
            let option = option.trim();
            println!("cargo:rustc-link-arg={option}");
            println!(
                "cargo:warning=Apple's ld crashes on 1 GiB of data without {option}. This package's programs get it; \
                 a program in another package needs `-C link-arg={option}` in its RUSTFLAGS"
            );
        }
        let summary: Vec<String> = crates.iter().map(|(n, k)| format!("{n}: {} exports", k.exports.len())).collect();
        self.note(&format!("done: {} ({:.1}s)", summary.join(", "), self.started.elapsed().as_secs_f64()));
        Ok(Built { bindings: bindings_path, library })
    }

    fn store(&mut self) -> Result<PathBuf, String> {
        let store = match env::var_os("RATTLE_STORE") {
            Some(s) => PathBuf::from(s),
            None => {
                // build.sh's default, so that the two share the library's objects.
                let sum = self.run("sha256", Command::new("shasum").args(["-a", "256"]).arg(&self.rattle))?;
                let home = env::var_os("HOME").ok_or("error: rattle-build: no HOME; set RATTLE_STORE")?;
                Path::new(&home).join("Library/Caches/rattle-mac").join(format!("store-{}", &sum[..12]))
            }
        };
        fs::create_dir_all(&store).or_else(|e| fail(format!("{}: {e}", store.display())))?;
        absolute(&store)
    }

    fn prove(&mut self, crates: &[&CrateSpec], slot: Option<PathBuf>) -> Result<(), String> {
        let driver = match env::var_os("RATTLE_PROVE") {
            Some(p) => PathBuf::from(p),
            None => self.tree.join("tools/prove/rattle-prove"),
        };
        if !driver.is_file() {
            return fail(format!(".prove(true): no proof driver at {} (set RATTLE_PROVE)", driver.display()));
        }
        let source = env::var_os("RATTLE_PROVE_SOURCE").map(PathBuf::from).unwrap_or_else(|| self.tree.clone());
        let threads = env::var("RATTLE_PROVE_THREADS").unwrap_or_else(|_| self.jobs.to_string());
        let mut command = Command::new("bash");
        command
            .arg(&driver)
            .arg("--rattle")
            .arg(&self.rattle)
            .arg("--source")
            .arg(&source)
            .arg("--work")
            .arg(self.work.join("prove"))
            .args(["--threads", &threads, "--target", "aarch64-macos", "--prove-only"]);
        for c in crates {
            let folder = crate_folder(&c.root);
            if c.root.parent().and_then(|p| p.file_name()).is_none_or(|n| n != "src") {
                return fail(format!("{}: a proved crate's root is FOLDER/src/lib.rt, with proofs/ beside src/", c.name));
            }
            let mut word = format!("{}={}", c.name, folder.display());
            for d in &c.deps {
                word.push(',');
                word.push_str(d);
            }
            command.arg(word);
        }
        let _slot = Lock::take(slot);
        match self.run("prove", &mut command) {
            Ok(_) => {
                let log = fs::read_to_string(self.work.join("prove.err")).unwrap_or_default();
                for line in log.lines().filter(|l| l.contains("proved already") || l.contains(": typing")) {
                    self.note(&format!("    {line}"));
                }
                Ok(())
            }
            Err(_) => {
                let log = fs::read_to_string(self.work.join("prove.err")).unwrap_or_default();
                let lines: Vec<&str> = log.lines().collect();
                let shown = if lines.len() > 300 { lines[..300].join("\n") + "\n..." } else { lines.join("\n") };
                fail(format!(
                    "a proof failed, so the build stops. rattle-prove said ({}):\n{shown}",
                    self.work.join("prove.err").display()
                ))
            }
        }
    }
}
