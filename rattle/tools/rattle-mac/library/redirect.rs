// SPDX-License-Identifier: Apache-2.0
//! Points the panic routine of the Rattle object at C, and for `library.sh --catch-panics` a few imports too.
//!
//! The panic routine is one `udf`. It becomes a branch to panic.c's `_rattle_library_panic`, or to catch.c's
//! `_rattle_catch_panic`. For catch.c a few imports also get the names of their hooks. No other code changes. An
//! object of another shape is refused.

const HOOKS: [(&str, &str); 5] = [
    ("_write", "_rattle_catch_write"),
    ("_pthread_getspecific", "_rattle_catch_getspecific"),
    ("_pthread_key_create", "_rattle_catch_key_create"),
    ("_rattle_darwin_report", "_rattle_catch_report"),
    ("_rattle_darwin_wait", "_rattle_catch_wait"),
];
/// The same for code of the proved encoder, whose entries are in foreign.c.
const HOOKS_BESIDE_C: [(&str, &str); 4] = [
    ("_write", "_rattle_catch_write"),
    ("_rattle_foreign_borrow", "_rattle_catch_borrow"),
    ("_rattle_darwin_report", "_rattle_catch_report"),
    ("___ulock_wait2", "_rattle_catch_ulock_wait2"),
];
/// The program has these only if its crates need them.
const OPTIONAL: [&str; 1] = ["_write"];

const LC_SEGMENT_64: u32 = 0x19;
const LC_SYMTAB: u32 = 0x2;
const LC_DYSYMTAB: u32 = 0xB;
const N_EXT: u8 = 1;
const N_SECT: u8 = 0xE;
const BRANCH: u32 = 0x1400_0000;
/// Program-counter relative, four bytes, external, ARM64_RELOC_BRANCH26.
const BRANCH26: u32 = 1 << 24 | 2 << 25 | 1 << 27 | 2 << 28;

fn get(data: &[u8], at: usize) -> Result<u32, String> {
    let bytes = data.get(at..at + 4).ok_or("the object is truncated")?;
    Ok(u32::from_le_bytes(bytes.try_into().unwrap()))
}

fn put(data: &mut [u8], at: usize, value: usize) -> Result<(), String> {
    let value = u32::try_from(value).map_err(|_| "the object is too large")?;
    data[at..at + 4].copy_from_slice(&value.to_le_bytes());
    Ok(())
}

pub fn redirect(object: &[u8], catches: bool) -> Result<Vec<u8>, String> {
    let borrow = b"\0_rattle_foreign_borrow\0";
    let hooks: &[(&str, &str)] = match catches {
        true if object.windows(borrow.len()).any(|at| at == borrow) => &HOOKS_BESIDE_C,
        true => &HOOKS,
        false => &[],
    };
    let target: &[u8] = if catches { b"_rattle_catch_panic\0" } else { b"_rattle_library_panic\0" };
    let mut data = object.to_vec();
    if get(&data, 0)? != 0xFEED_FACF || get(&data, 12)? != 1 {
        return Err("not a Mach-O object".into());
    }
    let (mut symtab, mut dysymtab, mut sections) = (None, None, Vec::new());
    let mut at = 32;
    for _ in 0..get(&data, 16)? {
        match get(&data, at)? {
            LC_SYMTAB => symtab = Some(at),
            LC_DYSYMTAB => dysymtab = Some(at),
            LC_SEGMENT_64 => {
                sections.extend((0..get(&data, at + 64)? as usize).map(|i| at + 72 + 80 * i))
            }
            _ => {}
        }
        at += get(&data, at + 4)? as usize;
    }
    let symtab = symtab.ok_or("no symbol table")?;
    let dysymtab = dysymtab.ok_or("no dynamic symbol table")?;
    let [symoff, count, stroff, strsize] = [8, 12, 16, 20].map(|o| get(&data, symtab + o));
    let (symoff, count) = (symoff? as usize, count? as usize);
    let (stroff, strsize) = (stroff? as usize, strsize? as usize);
    let mut symbols = data
        .get(symoff..symoff + 16 * count)
        .ok_or("the symbol table is truncated")?
        .to_vec();
    let mut strings = data
        .get(stroff..stroff + strsize)
        .ok_or("the string table is truncated")?
        .to_vec();

    let (mut panic, mut hooked) = (None, Vec::new());
    for index in 0..count {
        let entry = 16 * index;
        let start = get(&symbols, entry)? as usize;
        let name = strings.get(start..).ok_or("a name is out of range")?;
        let name = &name[..name.iter().position(|&b| b == 0).ok_or("a name has no end")?];
        let (kind, section) = (symbols[entry + 4], symbols[entry + 5]);
        if name == b"_panic" && kind & (N_SECT | N_EXT) == N_SECT {
            if panic.is_some() {
                return Err("two panic routines".into());
            }
            let value = u64::from_le_bytes(symbols[entry + 8..entry + 16].try_into().unwrap());
            panic = Some((section as usize, value));
        } else if kind == N_EXT {
            if let Some((old, new)) = hooks.iter().find(|(old, _)| old.as_bytes() == name) {
                hooked.push(*old);
                let place = strings.len();
                strings.extend_from_slice(new.as_bytes());
                strings.push(0);
                put(&mut symbols, entry, place)?;
            }
        }
    }
    for (old, _) in hooks {
        if !hooked.contains(old) && !OPTIONAL.contains(old) {
            return Err(format!("the object doesn't import {old}"));
        }
    }

    // The new import goes last, after the other undefined symbols.
    let place = strings.len();
    strings.extend_from_slice(target);
    symbols.extend_from_slice(&(place as u32).to_le_bytes());
    symbols.extend_from_slice(&[N_EXT, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
    let undefined = get(&data, dysymtab + 28)? as usize;
    if get(&data, dysymtab + 24)? as usize + undefined != count {
        return Err("the undefined symbols aren't last".into());
    }
    put(&mut data, dysymtab + 28, undefined + 1)?;

    let (section, value) = panic.ok_or("no panic routine")?;
    let header = *sections.get(section.wrapping_sub(1)).ok_or("no such section")?;
    let address = u64::from_le_bytes(data[header + 32..header + 40].try_into().unwrap());
    let offset = value.checked_sub(address).ok_or("the panic routine is out of its section")?;
    let offset = usize::try_from(offset).map_err(|_| "the panic routine is out of its section")?;
    let code = get(&data, header + 48)? as usize + offset;
    if get(&data, code)? != 0 {
        return Err("the panic routine isn't a single udf".into());
    }
    put(&mut data, code, BRANCH as usize)?;

    let (reloff, relocations) = (get(&data, header + 56)? as usize, get(&data, header + 60)?);
    let mut table = data
        .get(reloff..reloff + 8 * relocations as usize)
        .ok_or("the relocations are truncated")?
        .to_vec();
    let mut before = 0;
    while before < table.len() && (get(&table, before)? as usize) < offset {
        before += 8;
    }
    let mut new = (offset as u32).to_le_bytes().to_vec();
    new.extend_from_slice(&(count as u32 | BRANCH26).to_le_bytes());
    table.splice(before..before, new);

    data.resize(data.len().next_multiple_of(8), 0);
    put(&mut data, header + 60, relocations as usize + 1)?;
    for (field, bytes) in [(header + 56, table), (symtab + 8, symbols), (symtab + 16, strings)] {
        let end = data.len();
        put(&mut data, field, end)?;
        if field == symtab + 16 {
            put(&mut data, symtab + 20, bytes.len())?;
        }
        data.extend_from_slice(&bytes);
    }
    put(&mut data, symtab + 12, count + 1)?;
    Ok(data)
}
