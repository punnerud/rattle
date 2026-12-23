# SPDX-License-Identifier: Apache-2.0
"""Check the tagged field of an object relocation in an isolated AnTT project."""
import argparse
import json
import re
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

import codec

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OBJECT = ROOT / 'compiler/backend/object'
ENCODING = ROOT / 'compiler/encoding'
NAMES = ('Near FarLow FarHigh WordLow WordHigh Address NearOrStub AddressOrStub '
         'Branch26 Cond19 AdrpAdd AdrpLdr MovWide Abs64 Branch26OrStub Cond19OrStub NearWord').split()
WIDTH = {5: 8, 6: 32, 7: 32, 14: 32, 15: 32}
UNFOLD = 'unfolding one_of little_endian raw_bytes ◌>>=◌ return fail'


def source():
    original = (OBJECT / 'specs/Formats/RelocationField.antt').read_text()
    extended = original.split('format = one_of ')[1].strip()
    # What upstream's format has. The ARM64 fields come after it, so its tags stay the same.
    prefix, arm64, _ = extended.partition(', return Branch26,')
    if not extended.endswith(']') or not arm64 or extended.count('return') != len(NAMES):
        raise ValueError('review new relocation format')
    text = (HERE / 'Field.antt').read_text().replace('PREFIX', prefix + ' ]').replace('EXTENDED', extended)
    for tag, name in enumerate(NAMES):
        bits = WIDTH.get(tag)
        arg = f'(x : ℕ) → x < {1 << bits} → ' if bits else ''
        wire = f'{tag} ∷ ' + (f'(to_le_bytes w{bits} x ++ rest)' if bits else 'rest')
        val = f'{name} x' if bits else name
        word = 'register' if bits == 8 else 'gap'
        proof = (f'x fits rest = rw (byte-next {tag} (to_le_bytes w{bits} x ++ rest), {word}-next x fits rest)'
                 if bits else f'rest = rw (byte-next {tag} rest)')
        for decoder in (['legacy', 'format'] if tag < 8 else ['format']):
            text += f"""
pub read-{decoder}-{tag} : {arg}(rest : Bytes) →
    {decoder}.read ({wire}) ≡ some ({val}, rest)
unfolding one_of ◌>>=◌ return fail
read-{decoder}-{tag} {proof}
"""
        if bits == 32:
            text += f"""
pub short-{tag} : (rest : Bytes) → length rest < 4 → format.read ({tag} ∷ rest) ≡ none
unfolding one_of ◌>>=◌ return fail
short-{tag} rest short = rw (byte-next {tag} rest, short-gap rest short)
"""
        elif bits == 8:
            text += f"""
pub short-{tag} : format.read [ {tag} ] ≡ none
{UNFOLD}
short-{tag} = refl
"""
    examples = (HERE / 'Examples.antt').read_text()
    for key, name in [('SYMBOL_RUNTIME', 'SymbolRuntime'), ('SYMBOL_MARKER', 'SymbolMarker'),
                      ('SYMBOL_FORMAT', 'Symbol'), ('RELOCATION_FORMAT', 'Relocation')]:
        spec = (OBJECT / f'specs/Formats/{name}.antt').read_text()
        examples = examples.replace(key, spec.split('format = ')[1].strip())
    return text + '\n' + examples


def stage(root):
    src = root / 'src'
    src.mkdir()
    base = root / 'base/src'
    (base / 'specs').mkdir(parents=True)
    (base / 'Lib.antt').write_text('pub mod specs\n')
    (base / 'specs.antt').write_text('pub mod Text\n')
    (base / 'specs/Text.antt').write_bytes((ROOT / 'compiler/base/specs/Text.antt').read_bytes())
    steps = HERE.parent / 'M7-denotation'
    cfg = json.loads((steps / 'antt-project.json').read_text())
    cfg['name'] = 'MirStep'
    cfg['mounts'] = {k: str((steps / v).resolve()) for k, v in cfg['mounts'].items()}
    cfg['mounts'].update({'Rattle.base': str(base.parent), 'RattleLemmas': str(ROOT / 'compiler/lemmas')})
    (base.parent / "antt-project.json").write_text(json.dumps(dict(name="ValidationBase", mounts={"Rattle.base": ".", "std": cfg["mounts"]["std"]})))
    (root / 'antt-project.json').write_text(json.dumps(cfg))
    runpy.run_path(str(HERE.parent / 'M7-execution/wire.py'))['stage_wire'](src)
    for name in ['Parser', 'Shape', 'Shapes', 'Sound']:
        (src / f'{name}.antt').unlink()
    (src / 'Lib.antt').write_text('pub mod Format\npub mod Utf8\npub mod Primitives\npub mod Field\n')
    (src / 'Field.antt').write_text(source())
    return src


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--driver', type=Path, help='entry fixture driver.rto with the two adjacent relocations')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    if args.driver:
        data = args.driver.read_bytes()
        pair = bytes.fromhex('14000000080301 20000000080021fb98cc712fa668')
        if data.count(pair) != 1:
            raise ValueError('expected a unique pair of entry relocations')
        print(f'Found 21-byte relocation pair at file offset {data.index(pair)}', flush=True)
    with tempfile.TemporaryDirectory() as work:
        src = stage(Path(work))
        codec.run(Path(work), ROOT, NAMES, WIDTH)
        field = src / 'Field.antt'
        cmd = [os.environ.get('ANTT', 'antt'), 'check', '--no-cache', '--no-advice', '-j', '1', field]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(result.stdout, end='')
        result.check_returncode()
        if not re.search(r': [1-9][0-9]* declaration\(s\) admitted, 0 rejected, 0 with holes', result.stdout):
            raise ValueError('missing clean check of Field.antt')
        if args.mutations:
            original = field.read_text()
            for old, new, proof in [
                ('return Branch26, return Cond19', 'return Cond19, return Branch26', 'read-format-8'),
                ('Branch26OrStub (← format_of_u32)', 'Branch26OrStub (← format_of_u8)', 'read-format-14'),
                ('20, 0, 0, 0, 8, 3, 1', '20, 0, 0, 0, 8, 3, 0', 'reads-overflow'),
            ]:
                if original.count(old) != 1:
                    raise ValueError(f'ambiguous mutation at {old}')
                field.write_text(original.replace(old, new))
                bad = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                if bad.returncode != 1 or f'in `{proof}`' not in bad.stdout:
                    raise ValueError(bad.stdout[:500])
                print(f'Rejected mutation in {proof}')


if __name__ == '__main__':
    main()
