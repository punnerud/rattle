# SPDX-License-Identifier: Apache-2.0
"""Propose startup symbol rows and check the signed native image with AnTT."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def render(binary, top, symbols):
    """Return the Validate.Startup module. Each proposed symbol is rechecked."""
    table = symbols(binary)
    cmd = 32
    for _ in range(struct.unpack_from('<I', binary, 16)[0]):
        tag, size = struct.unpack_from('<II', binary, cmd)
        if tag == 2:
            break
        cmd += size
    else:
        raise ValueError('no symbol table')
    base, count, strings, size = struct.unpack_from('<IIII', binary, cmd + 8)
    names = (b'_settings', b'_input_bounds', b'rattle.PointersStart', b'rattle.PointersEnd')
    for i in range(count):
        index, _, _, _, pc = struct.unpack_from('<IBBHQ', binary, base + 16*i)
        name = binary[strings+index:binary.index(0, strings+index, strings+size)]
        if name in names:
            table[name.decode()] = pc, i
    src = (HERE / 'Startup.antt').read_text()
    for marker, name in [('MAIN', '_main'), ('DARWIN', '_rattle_darwin_start'),
                         ('OVERFLOW', '_overflow'), ('BOUNDS', '_input_bounds'),
                         ('SETTINGS', '_settings'), ('FIRST', 'rattle.PointersStart'),
                         ('LAST', 'rattle.PointersEnd'), ('THUNK', top['name'] + '.thunk')]:
        pc, i = table[name]
        if marker == 'THUNK' and pc != top['pc']:
            raise ValueError('entry PC differs from thunk')
        spelling = '[ ' + ', '.join(map(str, name.encode())) + ' ]'
        src = src.replace(marker + '_NAME', spelling)
        src = src.replace(marker + '_PC', str(pc)).replace(marker + '_ROW', str(i))
    return src


def preserve(top, child):
    """Restrict register writes to the complete caller and leaf bodies."""
    pair = 'second' in top
    expected = 33 if 'select' in child else 21 + int(bool(child.get('logical'))) if pair else 17
    bindings = {'CALLER_PC': top['pc'], 'CALLER_N': 19 if top.get('twice') else 16 if pair else 15,
                'LEAF_PC': child['pc'], 'LEAF_N': top.get('leaf_words', expected)}
    n = bindings['CALLER_N']
    leaf = [i for i in range(bindings['LEAF_N']) if i != 5]
    if 'select' in child:
        a, b = top['argument'], top['second']
        left = a > b if child['select'] else a < b
        skip = (27, 28) if left else (23, 24, 25, 26)
        leaf = [i for i in leaf if i not in skip]
    sites = (8, 12) if top.get('twice') else (n - 7,)
    route = []
    for i in range(n):
        if i != 5:  # taken stack guard skips the overflow branch
            route.append(i)
        if i in sites:
            route.extend(n + j for j in leaf)
    bindings['PATH_INDICES'] = '[ ' + ', '.join(map(str, route)) + ' ]'
    src = (HERE / 'Preserve.antt').read_text()
    for marker, value in bindings.items():
        src = src.replace(marker, str(value))
    return src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    a = parser.parse_args()
    sys.path.insert(0, str(HERE.parent/'M7-validate'))
    from check import inputs, stage, symbols, pages_source
    data, binary, groups, selected, top = inputs(a.exe.resolve(), [], None, True)
    with TemporaryDirectory(suffix='.noindex') as temp:
        root = a.work.resolve() if a.work else Path(temp)
        root.mkdir(exist_ok=True)
        src = stage(root, data, binary, groups, selected, top)
        module = render(binary, top, symbols)
        (src/'Startup.antt').write_text(module)
        child = next(s for s in selected if s['name'] == top['callee'])
        (src/'Preserve.antt').write_text(preserve(top, child))
        (src/'Lib.antt').write_text(''.join(f'pub mod {path.stem}\n'
            for path in sorted(src.glob('*.antt')) if path.stem != 'Lib'))
        command = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/Startup.antt']
        full = command[:-1] + ['src/Preserve.antt']
        subprocess.run(full + ['--no-cache'], cwd=root, check=True)
        print('Checked startup through', top['name'], hex(top['pc']), flush=True)
        if a.mutations:
            # Only the staged pages change. The signed binary and the proposal
            # stay intact, so the negative checks must fail inside the kernel.
            cmd = 32
            while struct.unpack_from('<I', binary, cmd)[0] != 0x80000028:
                cmd += struct.unpack_from('<I', binary, cmd+4)[0]
            start = struct.unpack_from('<Q', binary, cmd+8)[0]
            vm = symbols(binary)['_main'][0] - start
            for label, pos, bit, proof in (
                ('entry offset', cmd+8, 4, 'header'),
                ('bounds one page off', start+47, 32, 'arguments'),
                ('C helper BL', start+96, 1, 'arguments'),
                ('stack failure B', start+104, 1, 'failed'),
                ('pointer table eight pages off', start+164, 64, 'setup'),
                ('pointer table bypass', start+184, 32, 'shape'),
                ('main BL', start+216, 1, 'call'),
                ('status register', start+220, 32, 'shape'),
                ('Q8 saved elsewhere', start+30, 1, 'shape'),
                ('Q8 restored to another register', start+248, 1, 'shape'),
                ('frame restore', start+264, 1, 'shape'),
                ('caller writes X22', top['pc']-vm+28, 22, 'clean'),
                ('callee writes X22', child['pc']-vm+28, 6 ^ 22, 'clean'),
            ):
                changed = bytearray(binary)
                changed[pos] ^= bit
                (src/'Image.antt').write_text(pages_source(changed))
                result = subprocess.run(full if proof == 'clean' else command, cwd=root,
                                        text=True, capture_output=True)
                log = result.stdout + result.stderr
                if result.returncode != 1 or f'in `{proof}`' not in log:
                    raise ValueError(label, log[:800])
                print('Rejected', label, 'in', proof, flush=True)
            (src/'Image.antt').write_text(pages_source(binary))
            file = src/'Preserve.antt'
            original = file.read_text()
            try:
                probes = [
                    ('route = [ 0, 1,', 'route = [ 0, 2,', 'edges-checked', 'skipped caller instruction'),
                    ('frameBytes = fill 28', 'frameBytes = fill 27', 'frameSaved', 'missing C slot'),
                ]
                if top.get('twice'):
                    # All remaining adjacent PCs are legal. Only tracking the
                    # saved link address detects this premature return.
                    trace = original.split('route = [ ', 1)[1].split(' ]', 1)[0]
                    pcs = trace.split(', ')
                    skip = ', '.join(pcs[:pcs.index('9')] + pcs[pcs.index('13'):])
                    probes.append((trace, skip, 'edges-checked', 'return to the other call site'))
                for old, new, proof, message in probes:
                    if original.count(old) != 1:
                        raise ValueError('missing or ambiguous control', message)
                    file.write_text(original.replace(old, new))
                    result = subprocess.run(full, cwd=root, text=True, capture_output=True)
                    if result.returncode != 1 or f'in `{proof}`' not in result.stdout + result.stderr:
                        raise ValueError(message, (result.stdout + result.stderr)[:800])
                    print('Rejected', message, flush=True)
            finally:
                file.write_text(original)


if __name__ == '__main__':
    main()
