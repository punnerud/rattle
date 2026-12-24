# SPDX-License-Identifier: Apache-2.0
"""Check the loaded text placement of two retained Rattle definition batches."""
import argparse
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PORT = HERE.parent


def commands(image):
    if len(image) < 32 or struct.unpack_from('<4I', image) != (0xfeedfacf, 0x100000c, 0, 2):
        raise ValueError('expected an ARM64 Mach-O executable')
    count, size = struct.unpack_from('<II', image, 16)
    end = 32 + size
    if end > len(image):
        raise ValueError('truncated Mach-O commands')
    pos, rows = 32, []
    for _ in range(count):
        if pos+8 > end:
            raise ValueError('truncated load command')
        cmd, n = struct.unpack_from('<II', image, pos)
        if n < 8 or n % 8 or pos+n > end:
            raise ValueError('invalid load command size')
        rows.append((cmd, pos, n))
        pos += n
    if pos != end:
        raise ValueError('inconsistent Mach-O command length')
    return end, rows


def supports(image: bytes, proof: Path, top: dict, child: dict) -> bool:
    """Select only the complete two-batch prefix, independently of proposed PCs."""
    end, rows = commands(image)
    entry = text = None
    for cmd, pos, n in rows:
        if cmd == 0x80000028:
            if entry is not None or n != 24:
                raise ValueError('expected a unique LC_MAIN')
            entry = struct.unpack_from('<Q', image, pos+8)[0]
        elif cmd == 0x19 and image[pos+8:pos+24] == b'__TEXT'.ljust(16, b'\0'):
            if text is not None or n < 152 or image[pos+72:pos+88] != b'__text'.ljust(16, b'\0'):
                raise ValueError('expected __TEXT starting with __text')
            text = struct.unpack_from('<QII', image, pos+112)
    if text is None or entry is None:
        raise ValueError('missing text section or entry')
    length, offset, alignment = text
    if alignment != 14 or offset != (end+16383)//16384*16384 or offset+length > len(image):
        raise ValueError('invalid first text placement')
    if entry % 16 or not offset <= entry <= offset+length-240:
        raise ValueError('missing or unaligned startup in text')
    objects = runpy.run_path(str(PORT/'M7-replay/retained.py'))['objects']
    rows = list(objects(proof)[0])
    leaf = rows.index(child['name'].split('::')[0])
    caller = rows.index(top['name'].split('::')[0])
    if leaf >= caller:
        raise ValueError('expected the leaf before the caller in the manifest')
    caller_words = 19 if top.get('twice') else 16 if 'second' in top else 15
    def slot(n):
        return (4*n+4+15)//16*16
    expected = offset+32+slot(top['leaf_words'])+slot(caller_words)
    if entry < expected:
        raise ValueError('too little text for both compulsory batches')
    return entry == expected


def render(proof, top, child):
    manifest = runpy.run_path(str(PORT/'M7-replay/retained.py'))
    crates, _ = manifest['objects'](Path(proof))
    order = list(crates)

    def numbers(items):
        return '[ ' + ', '.join(map(str, items)) + ' ]'

    module = (HERE/'ObjectLayout.antt').read_text()
    module = module.replace('MANIFEST', numbers(numbers(n.encode()) for n in order))
    module = module.replace('TRAP_PC', str(child['trap']))
    for key, item in [('LEAF', child), ('CALLER', top)]:
        owner, *path = item['name'].split('::')
        if not path:
            raise ValueError('expected crate-qualified path')
        module = module.replace(key+'_FILE', str(order.index(owner)))
        module = module.replace(key+'_TAIL', numbers(numbers(n.encode()) for n in path))
        module = module.replace(key+'_POS', str(item['pos']))
        module = module.replace(key+'_PC', str(item['pc']))
    return {'ObjectLayout': module}


def recipe_limitation(image: bytes) -> str | None:
    """Classify a layout-supported image without inspecting the bytes under proof."""
    _, rows = commands(image)
    data = dyld = None
    chained = False
    for cmd, pos, n in rows:
        if cmd == 0x19 and image[pos+8:pos+24] == b'__DATA'.ljust(16, b'\0'):
            if data is not None or n < 152:
                raise ValueError('invalid __DATA segment')
            data = pos
        elif cmd in (0x22, 0x80000022):
            if dyld is not None or n != 48:
                raise ValueError('invalid or duplicate dyld information')
            dyld = pos
        elif cmd == 0x80000034:
            chained = True
    if data is None:
        raise ValueError('missing __DATA')
    if chained:
        return 'chained fixups require another loader profile'
    if dyld is None:
        raise ValueError('missing dyld fixup information')
    if struct.unpack_from('<I', image, dyld)[0] != 0x80000022:
        return 'expected LC_DYLD_INFO_ONLY'
    fields = struct.unpack_from('<10I', image, dyld+8)
    for off, size in zip(fields[::2], fields[1::2]):
        if off+size > len(image):
            raise ValueError('dyld data outside the executable')
    if fields[5] or fields[7]:
        return 'weak or lazy symbol bindings require another loader profile'
    if image[data+72:data+88] != b'__data'.ljust(16, b'\0'):
        return 'expected __DATA to begin with __data'
    n = struct.unpack_from('<Q', image, data+112)[0]
    if n < 32 or fields[1] < 14:
        raise ValueError('missing space for the two descriptor slots or rebases')
    if n != 36:
        return f'expected a 36-byte descriptor and runtime data section, found {n}'
    if (fields[1], fields[3]) != (368, 2728):
        return f'expected 368 rebase and 2728 bind bytes, found {fields[1]} and {fields[3]}'
    return None


def supports_recipes(image: bytes) -> bool:
    return recipe_limitation(image) is None


def render_recipes():
    """Append after ObjectLayout, retaining the existing layout-only API."""
    return {'ObjectWrite': (PORT/'M7-fixups/Lib.antt').read_text(),
            'ObjectRecipes': (HERE/'ObjectRecipes.antt').read_text()}


def check_sources():
    """Source tripwires, distinct from the checked arithmetic."""
    compiler = PORT.parents[1]/'compiler'
    for path, fragments in {
        'cli/src/stored.rt': ('let chosen = choose(inputs, Choice::new(&linkable, vec![main], pool), pool)?;',
                              'objects.push(kept.into_object(batches, imports));'),
        'backend/link/prune/src/choice.rt': (
            'blocks.sort_unstable_by_key(|(number, place)| (*number, place.start(), place.end()));',),
        'backend/link/src/layout/measure.rt': ('let batches = contents::batches(objects);',),
        'backend/object/src/contents.rt': ('Contents::Code(_) => 1,',),
        'backend/object/src/relocation.rt': ('Field::WordLow => distance,',
            'Field::WordHigh => distance.wrapping_add(4) / (1 << 32),'),
        'backend/link/src/section.rt': (
            'Contents::Code(_) => Section::Text,',
            'contents.size() as u128 + Section::slack(contents)',
            'let odd = contents.size() as u64 % 16;',
            'let extra = contents.align().saturating_sub(1);',
            '(extra / 16 * 16) as u128 + ((odd + extra % 16 + 15) / 16 * 16 - odd) as u128'),
        'backend/macho/src/object.rt': ('text.resize(text.len() + after, 0);',),
        'backend/macho/src/executable.rt': (
            'const BASE: u64 = 0x1_0000_0000;', 'const PAGE: u64 = 0x4000;',
            'at += padding_at(at, 1u64 << output.align);'),
    }.items():
        source = ' '.join((compiler/path).read_text().split())
        for fragment in fragments:
            if fragment not in source:
                raise ValueError(f'review layout model against {path}: {fragment}')


def profile_mutations(binary, proof, top, child):
    marker = struct.pack('<II', 0x80000028, 24)
    where = binary.index(marker, 32, 32+struct.unpack_from('<I', binary, 20)[0])
    value = struct.unpack_from('<Q', binary, where+8)[0]
    for delta in (-16, 1, 16):
        bad = bytearray(binary)
        struct.pack_into('<Q', bad, where+8, value+delta)
        try:
            result = supports(bytes(bad), proof, top, child)
        except ValueError:
            if delta == 16:
                raise
        else:
            if delta != 16 or result:
                raise RuntimeError(f'wrong classification after LC_MAIN delta {delta}')


def mutations(root, cmd):
    path = root/'src/ObjectLayout.antt'
    module = path.read_text()
    for label, old, new, goal in [
        ('manifest permutations', 'owners = [ ', 'owners = [ [ 0 ], ', 'order-ok'),
        ('first section one page late', 'text-file = (', 'text-file = 16384 + (', 'forced'),
        ('empty thunk charged a slot', 'room 16 + room 0', 'room 16 + room 1', 'forced'),
        ('caller omitted from prefix', '+ batch caller-object', '+ 0', 'layout-ok'),
        ('nonzero tail', 'length old) 0)', 'length old) 1)', 'layout-ok'),
    ]:
        if old not in module:
            raise RuntimeError('stale mutation: '+label)
        try:
            path.write_text(module.replace(old, new, 1))
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
            if result.returncode != 1 or f'in `{goal}`' not in result.stdout+result.stderr:
                raise RuntimeError(f'unexpected {label} result: {result.stdout} {result.stderr}')
            print('Rejected', label, flush=True)
        finally:
            path.write_text(module)


def recipe_mutations(root, cmd, binary):
    # Change the signed-image pages of a disposable project. The theorem
    # must reject the broken bytes, independently of codesign verification.
    from check import pages_source
    path = root/'src/Image.antt'
    original = path.read_text()
    _, rows = commands(binary)
    for tag, p, _ in rows:
        if tag == 0x19 and binary[p+8:p+24] == b'__TEXT'.ljust(16, b'\0'):
            text = struct.unpack_from('<I', binary, p+120)[0]
        if tag == 0x19 and binary[p+8:p+24] == b'__DATA'.ljust(16, b'\0'):
            table = struct.unpack_from('<Q', binary, p+40)[0]
        if tag == 0x80000022:
            info = p
            start, size, binds, length = struct.unpack_from('<4I', binary, p+8)
    different = bytearray(binary)
    struct.pack_into('<I', different, info+20, length-8)
    if supports_recipes(different):
        raise RuntimeError('different binding profile accepted')
    later = binary.index(b'\x73\x24\x90', binds, binds+length)
    last = binary.rindex(b'\x23\x00\x51\x30\x08\x51\x00', start, start+size)
    for label, pos, value in [
        ('recipe low word', text+6, binary[text+6]^4),
        ('recipe high word', text+10, 1),
        ('descriptor target', table+16, binary[table+16]^4),
        ('second dyld rebase', last+4, 0),
        ('rebase after the end', start+size-1, 0x51),
        ('late binding over descriptor', later+1, 16),
    ]:
        try:
            bad = bytearray(binary)
            bad[pos] = value
            if not supports_recipes(bad):
                raise RuntimeError('unexpected profile downgrade: '+label)
            path.write_text(pages_source(bad))
            result = subprocess.run(cmd, cwd=root, text=True, capture_output=True)
            if result.returncode != 1 or 'in `recipes`' not in result.stdout+result.stderr:
                raise RuntimeError(f'unexpected {label} result: {result.stdout} {result.stderr}')
            print('Rejected', label, flush=True)
        finally:
            path.write_text(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--recipes', action='store_true')
    a = parser.parse_args()
    check_sources()
    sys.path.insert(0, str(PORT/'M7-validate'))
    from check import inputs, stage
    exe = a.exe.resolve()
    proof = exe.with_name(exe.name+'.build')/'prove'
    data, binary, groups, selected, top = inputs(exe, [], None, True)
    with TemporaryDirectory(suffix='.noindex') as temp:
        root = a.work.resolve() if a.work else Path(temp)
        root.mkdir(exist_ok=True)
        src = stage(root, data, binary, groups, selected, top)
        child = next(s for s in selected if s['name'] == top['callee'])
        if not supports(binary, proof, top, child):
            raise ValueError('extra occupied text before LC_MAIN is outside this profile')
        objects = runpy.run_path(str(PORT/'M7-rto-call/check.py'))
        modules = objects['render_checked'](proof, top, child)
        modules.update(render(proof, top, child))
        if a.recipes:
            reason = recipe_limitation(binary)
            if reason is not None:
                raise ValueError(reason)
            modules.update(render_recipes())
        for name, module in modules.items():
            (src/(name+'.antt')).write_text(module)
        (src/'Lib.antt').write_text(''.join(f'pub mod {p.stem}\n' for p in sorted(src.glob('*.antt')) if p.stem!='Lib'))
        cmd = [os.environ['ANTT'], 'check', '-j', '1', '--no-advice', 'src/ObjectLayout.antt']
        run = cmd[:-1]+['src/ObjectRecipes.antt'] if a.recipes else cmd
        subprocess.run(run+['--no-cache'], cwd=root, check=True)
        if a.mutations:
            profile_mutations(binary, proof, top, child)
            mutations(root, cmd)
            if a.recipes:
                recipe_mutations(root, run, binary)
        print('Placed', child['name'], 'then', top['name'], flush=True)


if __name__ == '__main__':
    main()
