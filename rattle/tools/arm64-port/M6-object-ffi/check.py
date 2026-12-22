# SPDX-License-Identifier: Apache-2.0
"""Run unproved separate ARM64 objects through the hosted C link boundary."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parents[2]/'compiler/backend/runtime/darwin'
EXPORTS = {'_adjust', '_rattle_fee', '_split_amount', '_total'}


def check(compiler, work, direct_o3=False):
    def run(*args, status=0):
        p = subprocess.run(args, cwd=work, text=True, capture_output=True, timeout=90,
                           env={**os.environ, 'RATTLE_NATIVE_TRACE': '1'}, stdin=subprocess.DEVNULL)
        if (p.returncode <= 0 if status is None else p.returncode != status):
            raise ValueError((args, p.returncode, p.stdout, p.stderr))
        return p

    def step(action, name, out, *args):
        return run(compiler, action, '--target', 'aarch64-macos', '--threads', '1',
                   '--crate-name', name, '--output', out, *args).stderr

    def execute(name, status):
        run('codesign', '-v', name)
        undefined = set(run('nm', '-u', name).stdout.split())
        if undefined & (EXPORTS | {'_price_batch'}):
            raise ValueError(('unresolved fixture import', name, undefined))
        p = run(work/name, status=status)
        if p.stdout or p.stderr:
            raise ValueError((name, p.stdout, p.stderr))

    def linked(label, inputs, client=None, status=42):
        obj = label+'.o'
        step('link', 'app', obj, '--unproved', *inputs)
        symbols = run('nm', '-g', obj).stdout
        if not EXPORTS <= set(re.findall(r' T (\S+)$', symbols, re.M)):
            raise ValueError(('lost C exports', symbols))
        if (' U _price_batch' in symbols) != bool(client):
            raise ValueError(('unexpected import set', symbols))
        if label.startswith('o3-'):
            listing = run('otool', '-tvV', obj).stdout
            if not re.search(r'ledger::fee(?:\.thunk)?:\n(?:[^\n]+\n){7}\w+\s+lsl\s+x0, x0, #4\b', listing):
                raise ValueError('selected export lost its shift')
        objects = ['shim.o', 'threads.o'] + ([client] if client else [])
        run('cc', '-arch', 'arm64', obj, *objects, '-o', label)
        execute(label, status)
        extra = [arg for path in objects for arg in ('--native-object', path)]
        step('link', 'app', label+'-direct', '--unproved', '--executable', *extra, *inputs)
        execute(label+'-direct', status)
        if direct_o3:
            step('link', 'app', label+'-unchecked', '--unproved', '--executable', '--allow-missing-imports',
                 *extra, *inputs)
            if (work/(label+'-direct')).read_bytes() != (work/(label+'-unchecked')).read_bytes():
                raise ValueError(('import checking changed executable', label))

    for name in ['shim', 'threads']:
        run('cc', '-arch', 'arm64', '-O2', '-c', RUNTIME/(name+'.c'), '-o', name+'.o')
    bad = (HERE/'client.c').read_text().replace('callback(-9) != -16', 'callback(-9) != -17')
    (work/'bad.c').write_text(bad)
    for source in [HERE/'client.c', work/'bad.c']:
        run('cc', '-arch', 'arm64', '-O2', '-Wall', '-Werror', '-c', source)
    if not re.search(r'\bblr\s+x\d+', run('otool', '-tvV', 'client.o').stdout):
        raise ValueError('C did not make an indirect callback')

    interface = ['--interface', 'ledger.rti', '--codegen-interface', 'ledger.rtc']
    step('interface', 'ledger', 'ledger.rti', '--codegen-output', 'ledger.rtc', HERE/'lib.rt')
    step('bodies', 'ledger', 'ledger.rtb', '--export-output', 'ledger.rtg', HERE/'lib.rt')
    step('bodies', 'app', 'app.rtb', *interface, HERE/'main.rt')
    for mode in ('baseline', 'dev', 'o3'):
        inputs = [mode+'-ledger.rto', mode+'-app.rto']
        if mode == 'baseline':
            step('object', 'ledger', inputs[0], '--baseline', HERE/'lib.rt')
            step('object', 'app', inputs[1], '--baseline', *interface, HERE/'main.rt')
        else:
            flags = ['-O3'] if mode == 'o3' else []
            log = step('object', 'ledger', inputs[0], *flags, 'ledger.rtb')
            step('object', 'app', inputs[1], *flags, 'app.rtb', 'ledger.rtb' if flags else 'ledger.rtg')
            if flags:
                for reason, name in [('selected', 'fee'), ('selected', 'adjust'),
                                     ('mid', 'split_amount'), ('arity', 'total')]:
                    if f'native-arm64 {reason} ledger::{name}' not in log:
                        raise ValueError(log)
        linked(mode+'-roundtrip', inputs, 'client.o')

    if direct_o3:
        # Exercise the whole-program executable writer directly from source.
        # The only callers of ledger's exports are in the native C object.
        source = [f'ledger={HERE}/lib.rt', f'app={HERE}/main.rt,ledger']
        native = ['--executable', '--native-object', 'shim.o', '--native-object', 'threads.o']
        whole = ['-O3', '--whole-program', *native]
        for output, options in [('whole', []), ('whole-unchecked', ['--allow-missing-imports'])]:
            log = step('build', 'app', output, '--unproved', *whole, *options,
                       '--native-object', 'client.o', *source)
            if 'native-arm64 selected ledger::fee' not in log:
                raise ValueError(('direct O3 did not select ledger::fee', log))
        if (work/'whole').read_bytes() != (work/'whole-unchecked').read_bytes():
            raise ValueError('import checking changed direct O3 output')
        execute('whole', 42)
        # The same build without --executable must leave an Apple-linkable
        # object. Imports are resolved by cc, not during MIR optimization.
        trace = step('build', 'app', 'whole.o', '--unproved', '-O3', '--whole-program', *source)
        if 'native-arm64 selected ledger::fee' not in trace:
            raise ValueError(('missing native fee in hosted object', trace))
        symbols = run('nm', '-g', 'whole.o').stdout
        if ' U _price_batch' not in symbols or not EXPORTS <= set(re.findall(r' T (\S+)$', symbols, re.M)):
            raise ValueError(('wrong hosted object boundary', symbols))
        run('cc', '-arch', 'arm64', 'whole.o', 'shim.o', 'threads.o', 'client.o', '-o', 'whole-apple')
        execute('whole-apple', 42)
        missing = 'refers to `_price_batch`, which no object defines'
        objects = ['o3-ledger.rto', 'o3-app.rto']
        for action, out, flags, inputs, expected in [
            ('link', 'wrong-mode', ['--allow-missing-imports'], objects, '`--allow-missing-imports` needs `--executable`'),
            ('link', 'missing-client', native, objects, missing),
            ('build', 'whole-missing-client', whole, source, missing),
        ]:
            p = run(compiler, action, '--target', 'aarch64-macos', '--threads', '1',
                    '--crate-name', 'app', '--output', out, '--unproved',
                    *flags, *inputs, status=None)
            if expected not in p.stderr or (work/out).exists():
                raise ValueError((out, p.stderr, (work/out).exists()))
        print('Direct O3 C callback passed. Both writers rejected the missing C definition.')

    # The C client must observe the actual callback result.
    linked('o3-bad', ['o3-ledger.rto', 'o3-app.rto'], 'bad.o', 1)
    # Without any C imports, export roots must still force hosted linking.
    (work/'plain.rt').write_text('fn main() -> u8 { 42 }\n')
    step('bodies', 'app', 'plain.rtb', *interface, 'plain.rt')
    step('object', 'app', 'plain.rto', '-O3', 'plain.rtb', 'ledger.rtb')
    linked('o3-exports', ['o3-ledger.rto', 'plain.rto'])
    print('Four C-only roots, indirect callback, ninth argument and division fallback passed')
    print(12 if direct_o3 else 10, 'signed executions including two detected C callback mismatches')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--direct-o3', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.compiler.resolve(strict=True), Path(tmp), args.direct_o3)
