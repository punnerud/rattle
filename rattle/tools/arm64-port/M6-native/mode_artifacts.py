# SPDX-License-Identifier: Apache-2.0
"""Check actual outputs, code selection, linking and mode refusals for two crates."""
from pathlib import Path
import os
import re
import struct
import runpy
import subprocess

RUNTIME = Path(__file__).resolve().parents[3]/'compiler/backend/runtime/darwin'
TARGET = ['--target', 'aarch64-macos']
O3 = ['-O3', '--whole-program']


def artifacts(compiler, work, require_direct, require_object, require_merged=False):
    work.mkdir()
    (work/'lib.rt').write_text('''#[inline(never)]
pub fn scale(x: u64) -> u64 { x * 16 }
#[inline(never)]
pub fn quotient(x: u64, y: u64) -> u64 { x / y }
''')
    (work/'app.rt').write_text('''fn main() -> u8 {
    if helper::quotient(helper::scale(21), 8) == 42 { 42 } else { 1 }
}
''')
    env = {**os.environ, 'RATTLE_NATIVE_TRACE': '1'}
    rejected = executed = 0

    def run(*args, status=0):
        p = subprocess.run(args, cwd=work, text=True, capture_output=True, timeout=60,
                           env=env, stdin=subprocess.DEVNULL)
        if p.returncode != status:
            raise ValueError((args, p.returncode, p.stdout, p.stderr))
        return p

    def step(action, crate, out, *args, reject=None, target=True):
        nonlocal rejected
        cmd = [compiler, action, '--crate-name', crate, '--output', out, '--threads', '1']
        if target:
            cmd += TARGET
        if action in ('build', 'link'):
            cmd.append('--unproved')
        if (work/out).exists():
            raise ValueError('output collision: ' + out)
        p = run(*cmd, *args, status=1 if reject else 0)
        if reject:
            if reject not in p.stderr or (work/out).exists():
                raise ValueError((cmd, args, reject, p.stderr))
            rejected += 1
        elif not (work/out).stat().st_size:
            raise ValueError('empty ' + out)
        return p.stderr

    def macho(name, kind):
        data = (work/name).read_bytes()
        magic, cpu, _, form = struct.unpack_from('<4I', data)
        if (magic, cpu, form) != (0xfeedfacf, 0x100000c, kind):
            raise ValueError((name, magic, cpu, form))
        return data

    def execute(exe):
        nonlocal executed
        macho(exe, 2)
        run('codesign', '-v', exe)
        p = run(work/exe, status=42)
        if p.stdout or p.stderr:
            raise ValueError((exe, p.stdout, p.stderr))
        executed += 1

    def apple(obj):
        macho(obj, 1)
        exe = obj[:-2]
        run('cc', '-arch', 'arm64', obj, *shims, '-o', exe)
        execute(exe)

    help_text = run(compiler, '--help')
    direct = 'experimental build --unproved -O3 --whole-program' in help_text.stdout + help_text.stderr
    objects = 'experimental object -O3 for aarch64-macos' in help_text.stdout + help_text.stderr
    merged = 'or --whole-program bodies' in help_text.stdout + help_text.stderr
    if require_merged and not (objects and merged):
        raise ValueError('compiler lacks merged native O3 object staging')
    if require_object and not objects:
        raise ValueError('compiler lacks native O3 object staging')
    if require_direct and not direct:
        raise ValueError('compiler lacks native O3 direct executable staging')
    shims = ['shim.o', 'threads.o']
    for obj in shims:
        run('cc', '-arch', 'arm64', '-O2', '-c', RUNTIME/(obj[:-2]+'.c'), '-o', obj)
    source = ['helper=lib.rt', 'app=app.rt,helper']
    prebuilt = ['helper=helper.rti', source[1]]
    interface = ['--interface', 'helper.rti', '--codegen-interface', 'helper.rtc']
    step('interface', 'helper', 'helper.rti', '--codegen-output', 'helper.rtc', 'lib.rt')
    step('bodies', 'helper', 'helper.rtb', '--export-output', 'helper.rtg', 'lib.rt')
    step('bodies', 'app', 'app.rtb', *interface, 'app.rt')

    # Whole-program O3 accepts prebuilt MIR without an object or export file.
    (work/'helper.rtg').rename(work/'saved.rtg')
    for mode, flags, crates in [
        ('baseline', ['--baseline'], source), ('dev', [], source),
        ('native', O3, source), ('implicit', O3[::-1], source), ('prebuilt', O3, prebuilt),
    ]:
        obj = mode+'.o'
        log = step('build', 'app', obj, '--notes', *flags, *crates, target=mode != 'implicit')
        if '-O3' in flags:
            if ('native-arm64 selected helper::scale' not in log or
                    'native-arm64 mid helper::quotient' not in log or
                    'native selection, 1 optimized machine functions' not in log):
                raise ValueError((mode, log))
            asm = run('otool', '-tvV', obj).stdout
            if not re.search(r'helper::scale(?:\.thunk)?:\n(?:[^\n]+\n){7}[0-9a-f]+\s+lsl\s+x0, x0, #4\b', asm):
                raise ValueError('missing cross-crate scale shift in ' + mode)
            if (work/obj).read_bytes() != (work/'native.o').read_bytes():
                raise ValueError('native object differs for ' + mode)
        elif 'native-arm64' in log or 'experimental ARM64 O3' in log:
            raise ValueError(log)
        apple(obj)
    if direct:
        native = ['--executable', '--native-object', shims[0], '--native-object', shims[1]]
        section = runpy.run_path(str(Path(__file__).resolve().parent.parent/'M7-writes/measure.py'))['section']
        original = section((work/'native.o').read_bytes())
        symbols = run('nm', '-n', 'native.o').stdout
        name, = re.findall(r'^([0-9a-f]+) [Tt] helper::scale$', symbols, re.M)
        offset = int(name, 16)
        end = bytes(original).index(bytes.fromhex('c0035fd6'), offset, offset+256)+4
        for name, crates in [('native', source), ('prebuilt', prebuilt)]:
            out = name+'-direct'
            log = step('build', 'app', out, *O3, '--notes', *native, *crates, target=name == 'native')
            if 'native-arm64 selected helper::scale' not in log or 'native-arm64 mid helper::quotient' not in log:
                raise ValueError(log)
            execute(out)
            # Rattle's executable writer can omit local symbols. Find the exact
            # optimized body, including guard displacement, inside signed text.
            final = bytes(section((work/out).read_bytes()))
            if final.count(bytes(original[offset:end])) != 1:
                raise ValueError('missing or duplicated selected leaf in native executable')
            if (work/out).read_bytes() != (work/'native-direct').read_bytes():
                raise ValueError('signed executable differs with prebuilt dependency')
        for flags in ([], ['--baseline']):
            step('build', 'app', 'blocked', '--executable', *flags, *source, reject='only `link`')
        for shim in shims:
            step('build', 'app', 'blocked', *O3, '--executable', '--native-object', shim, *source,
                 reject='refers to `_rattle_')
        step('build', 'app', 'blocked', *O3, '--executable', '--native-object', 'absent.o',
             *source, reject='absent.o')
        step('build', 'app', 'blocked', *O3, '--executable', '--native-object', 'lib.rt',
             *source, reject='lib.rt')
        step('build', 'app', 'blocked', *O3, *native, '--profile', 'native.o', *source,
             reject='native -O3 is unavailable')
    for suffix in ['rtb', 'rtc']:
        path = work/('helper.'+suffix)
        saved = work/('saved.'+suffix)
        path.rename(saved)
        step('build', 'app', 'blocked.o', *O3, *prebuilt, reject="can't read "+path.name)
        saved.rename(path)
    (work/'saved.rtg').rename(work/'helper.rtg')

    # Separate object mode writes Rattle containers, not clang inputs.
    for mode in ('dev', 'baseline'):
        helper, app = mode+'-helper.rto', mode+'-app.rto'
        if mode == 'dev':
            step('object', 'helper', helper, 'helper.rtb')
            step('object', 'app', app, *interface[2:], 'app.rtb', 'helper.rtg')
        else:
            step('object', 'helper', helper, '--baseline', 'lib.rt')
            step('object', 'app', app, '--baseline', *interface, 'app.rt')
        step('link', 'app', mode+'-link.o', helper, app)
        apple(mode+'-link.o')
        step('link', 'app', mode+'-direct', '--executable', '--native-object', shims[0],
             '--native-object', shims[1], helper, app)
        execute(mode+'-direct')

    if objects:
        log = step('object', 'helper', 'opt-helper.rto', '-O3', '--notes', 'helper.rtb')
        if 'native-arm64 selected helper::scale' not in log or 'native-arm64 mid helper::quotient' not in log:
            raise ValueError(('missing separate object selection or fallback', log))
        step('object', 'app', 'opt-app.rto', '-O3', 'app.rtb', 'helper.rtb', target=False)
        # An O3 caller consumed full bodies. Its linker requires that hash,
        # absent from a source-only baseline dependency even with the same ABI.
        for lower, upper in [('opt','opt'), ('opt','dev'), ('opt','baseline'),
                             ('dev','opt')]:
            prefix = lower+'-'+upper
            inputs = [lower+'-helper.rto', upper+'-app.rto']
            obj = prefix+'.o'
            step('link', 'app', obj, *inputs)
            if lower == 'opt':
                asm = run('otool', '-tvV', obj).stdout
                if not re.search(r'helper::scale(?:\.thunk)?:\n(?:[^\n]+\n){7}[0-9a-f]+\s+lsl\s+x0, x0, #4\b', asm):
                    raise ValueError('separately selected shift missing in ' + prefix)
            apple(obj)
            step('link', 'app', prefix+'-signed', '--executable', '--native-object', shims[0],
                 '--native-object', shims[1], *inputs)
            execute(prefix+'-signed')
        (work/'variant.rt').write_text((work/'lib.rt').read_text().replace('x * 16', 'x * 8'))
        step('bodies', 'helper', 'variant.rtb', 'variant.rt')
        step('object', 'helper', 'variant.rto', '-O3', 'variant.rtb')
        for bad in ('baseline-helper.rto', 'variant.rto'):
            for flags in ([], ['--executable', '--native-object', shims[0], '--native-object', shims[1]]):
                step('link', 'app', 'blocked', *flags, bad, 'opt-app.rto',
                     reject='compiled against another version of `helper`')
        step('object', 'helper', 'blocked.rto', '-O3', 'lib.rt', reject='takes what `bodies` writes')
        # Upstream object BODIES EXPORT... also accepts exported dependencies.
        step('object', 'app', 'export-app.rto', '-O3', 'app.rtb', 'helper.rtg')
        step('link', 'app', 'export.o', 'opt-helper.rto', 'export-app.rto')
        apple('export.o')
        step('object', 'app', 'blocked.rto', '-O3', 'app.rtb', 'dev-helper.rto', reject='dev-helper.rto')
        step('object', 'app', 'blocked.rto', '-O3', 'app.rtb', 'missing.rtb', reject='missing.rtb')
        step('object', 'helper', 'blocked.rto', '-O3', '--executable', 'helper.rtb', reject='only `link`')
        for extra in (['--no-fallback'], ['--profile', 'helper.rtg']):
            step('object', 'helper', 'blocked.rto', '-O3', *extra, 'helper.rtb',
                 reject='native -O3 is unavailable')
    if merged:
        log = step('object', 'app', 'merged.rto', *O3, '--notes', 'app.rtb', 'helper.rtb')
        if 'native-arm64 selected helper::scale' not in log:
            raise ValueError(('merged helper not selected', log))
        step('object', 'app', 'auto.rto', *reversed(O3), 'app.rtb', 'helper.rtb', target=False)
        if (work/'merged.rto').read_bytes() != (work/'auto.rto').read_bytes():
            raise ValueError('merged object differs with implicit target')
        step('link', 'app', 'merged.o', 'merged.rto')
        apple('merged.o')
        step('link', 'app', 'merged-signed', '--executable', '--native-object', shims[0],
             '--native-object', shims[1], 'merged.rto')
        execute('merged-signed')
        step('object', 'app', 'blocked.rto', *O3, 'app.rtb', 'helper.rtb', 'helper.rtb',
             reject='two crates are named `helper`')
        for extra in (['--no-fallback'], ['--profile', 'helper.rtg']):
            step('object', 'app', 'blocked.rto', *O3, *extra, 'app.rtb', 'helper.rtb',
                 reject='native -O3 is unavailable')
    for flags in ([] if merged else [O3] if objects else [['-O3'], O3]):
        step('object', 'helper', 'blocked.rto', *flags, 'helper.rtb',
             reject='native -O3 is unavailable')
    step('link', 'app', 'blocked.o', *O3, 'dev-helper.rto', 'dev-app.rto',
         reject='only `build`, `object` and `verdict`')
    step('link', 'app', 'blocked', '--executable', 'native.o', reject='wrong kind of file')
    step('build', 'helper', 'blocked.o', *O3, source[0], reject='fn helper::main')
    for opts, message in [
        (['--executable'], 'needs Darwin shims' if direct else 'only `link`'),
        (['--native-object', shims[0]], 'needs `--executable`' if direct else 'only `link`'),
        (['--tests'], "doesn't take `--tests`"), (['--sliced'], "doesn't take `--sliced`"),
        (['--image', 'native.o'], 'only `link` and `verdict`'),
        (['--no-fallback'], 'native -O3 is unavailable'),
        (['--profile', 'native.o'], 'native -O3 is unavailable'),
    ]:
        step('build', 'app', 'blocked.o', *O3, *opts, *source, reject=message)
    print(f'{executed} signed ARM64 executions, {rejected} real-input refusals, '
          'source/implicit/prebuilt O3 objects identical')
