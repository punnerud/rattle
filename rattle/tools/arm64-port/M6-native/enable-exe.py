#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stage direct native O3 executable output after M6-native/enable.py."""
from pathlib import Path
import sys


def stage(work):
    root = work / 'tree/rattle'
    if (root/'../.git').exists() or root.resolve() != root or str(root) not in (work/'tree.crates').read_text():
        raise SystemExit('expected an isolated, repathed archive')
    if (root/'build/compiler/cli/source-hash/src/lib.rt').exists():
        raise SystemExit('stage before generating compiler_source')
    src = root/'compiler'
    if not (src/'backend/codegen/src/native.rt').is_file():
        raise SystemExit('stage M6-native first')
    files = {}

    def patch(name, old, new):
        path = src/name
        if path.resolve() != path:
            raise SystemExit(f'unexpected symlink: {path}')
        text = files.get(path, path.read_text())
        if text.count(old) != 1:
            raise SystemExit(f'expected one occurrence of {old!r} in {path}')
        files[path] = text.replace(old, new)

    args = 'cli/src/arguments.rt'
    patch(args, 'options of link for aarch64-macos:',
          'options of link or experimental build --unproved -O3 --whole-program for aarch64-macos:')
    patch(args, 'let is_mach_link = matches!(self.step, Step::Link) && self.target == BuildTarget::Arm64Macos;',
          '''let native_build = matches!(self.step, Step::Build)
            && matches!(self.level(), Level::O3) && self.is_whole_program;
        let is_mach_link = (matches!(self.step, Step::Link) || native_build)
            && self.target == BuildTarget::Arm64Macos;''')
    patch(args, 'only `link` for aarch64-macos takes',
          'only `link` or `build -O3 --whole-program` for aarch64-macos takes')
    patch(args, '        if self.writes_executable && self.image.is_some() {',
          '''        if native_build && self.writes_executable && self.native_objects.is_empty() {
            return Err(String::from("error: native O3 executable needs Darwin shims via `--native-object`"));
        }
        if self.writes_executable && self.image.is_some() {''')
    patch('cli/src/steps.rt', '\nfn write_mach_executable(', '\npub fn write_mach_executable(')
    patch('cli/rattle/src/build/whole.rt',
          '''            built.rewrites, built.optimized
        ))?;
        return disk::write_executable(arguments.output, &built.bytes);''',
          '''            built.rewrites, built.optimized
        ))?;
        if arguments.writes_executable {
            return steps::write_mach_executable(arguments, built.bytes, pool);
        }
        return disk::write_executable(arguments.output, &built.bytes);''')
    for path, text in files.items():
        path.write_text(text)


if __name__ == '__main__':
    stage(Path(sys.argv[1]).resolve())
