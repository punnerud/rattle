#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""macho_parse.py PROGRAM: what the proof's model of dyld accepts of a finished executable.

A transcription of `parse` in compiler/backend/arm64/darwin/specs/MachO.antt, which is what counts: whoever changes
that file changes this one. It says what `parse` would refuse, and nothing where it would accept."""
import struct
import sys


def refusals(path):
    """What `parse` refuses of the file, each once; an empty list where it accepts."""
    d = open(path, 'rb').read()
    u32 = lambda a: struct.unpack_from('<I', d, a)[0]
    u64 = lambda a: struct.unpack_from('<Q', d, a)[0]
    u16 = lambda a: struct.unpack_from('<H', d, a)[0]
    P = 16384
    bad = []
    def need(c, what):
        if not c: bad.append(what)
    end = 32 + u32(20)
    for off, want, n in [(0,0xfeedfacf,'magic'),(4,0x100000c,'cputype'),(8,0,'cpusubtype'),(12,2,'filetype'),(24,0x200085,'flags')]:
        need(u32(off) == want, 'header %s: %#x, parse wants %#x' % (n, u32(off), want))
    cmds, at = [], 32
    for i in range(u32(16)):
        k, s = u32(at), u32(at+4)
        need(s >= 8 and s % 8 == 0 and at+s <= end, 'command size %d' % s)
        cmds.append((k, at, s)); at += s
    need(at == end, 'commands do not fill sizeofcmds')
    silent = [0x2,0xb,0x80000033,0x26,0x29,0x1b,0x2a,0x32,0x1d]
    for k, a, s in cmds:
        need(k in silent + [0x19,0x80000034,0xe,0xc,0x80000028], 'unknown command %#x' % k)
    def one(k, least):
        l = [c for c in cmds if c[0] == k]
        need(len(l) == 1 and l[0][2] >= least, 'command %#x: %d of them' % (k, len(l)))
        return l[0]
    main, links, loader, lib = one(0x80000028,24), one(0x80000034,16), one(0xe,32), one(0xc,56)
    cstr = lambda a: d[a:d.index(b'\0', a)]
    need(u32(loader[1]+8) == 12 and cstr(loader[1]+12) == b'/usr/lib/dyld', 'loader name')
    need(u32(lib[1]+8) == 24 and cstr(lib[1]+24) == b'/usr/lib/libSystem.B.dylib', 'library %r' % cstr(lib[1]+u32(lib[1]+8)))
    segs = []
    for k, a, s in cmds:
        if k != 0x19: continue
        n = u32(a+64); name = d[a+8:a+24].rstrip(b'\0').decode()
        need(s == 72+80*n, 'segment %s size' % name)
        for j in range(n):
            h = a+72+80*j
            sname = d[h:h+16].rstrip(b'\0').decode(); typ = d[h+64]
            need(typ in [0,1,2,3,4,5,6,8,0xe], 'section %s type %#x' % (sname, typ))
        segs.append(dict(name=name, addr=u64(a+24), size=u64(a+32), off=u64(a+40), stored=u64(a+48), most=u32(a+56), first=u32(a+60), n=n, flags=u32(a+68)))
    z, rest = segs[0], segs[1:]
    need(z['addr']==0 and z['size']>=2**32 and z['size']%P==0 and all(z[x]==0 for x in ['stored','most','first','n','flags']), 'zero page')
    frm = z['size']
    for s in rest:
        ok = [frm <= s['addr'], s['addr']%P==0, s['size']%P==0, s['off']%P==0, 0<s['size'], s['stored']<=s['size'], s['off']+s['stored']<=len(d), s['first'] in [1,3,5], s['most']==s['first'], s['flags'] in [0,0x10], s['flags']==0 or s['first']==3]
        need(all(ok), 'segment %s conditions %r' % (s['name'], ok))
        frm = s['addr']+s['size']
    h = rest[0]
    need(h['off']==0 and h['first']==5 and h['stored']>0, 'header segment')
    need(u64(main[1]+8)%4==0, 'entry alignment')
    c = links[1]; at = u32(c+8); starts = at+u32(at+4)
    need(at+u32(c+12) <= len(d), 'fixups data past file')
    for off, want, n in [(at,0,'version'),(at+20,1,'imports_format'),(at+24,0,'symbols_format'),(starts,len(rest)+1,'seg_count'),(starts+4,0,'pagezero starts')]:
        need(u32(off)==want, 'fixups %s = %d, wants %d' % (n, u32(off), want))
    imports, names, count = at+u32(at+8), at+u32(at+12), u32(at+16)
    base = rest[0]['addr']
    nb = nr = 0; used = set()
    for i, s in enumerate(rest):
        info = u32(starts+8+4*i)
        if info == 0: continue
        here = starts+info; place = s['addr']-base; pages = u16(here+20)
        need(u16(here+4)==P and u16(here+6)==6 and u64(here+8)==place and pages*P<=s['stored'] and s['first']==3,
             'chain starts of %s: page %#x format %d offset %#x place %#x pages %d stored %#x rights %d' % (s['name'], u16(here+4), u16(here+6), u64(here+8), place, pages, s['stored'], s['first']))
        for pg in range(pages):
            first = u16(here+22+2*pg)
            if first == 0xffff: continue
            need(first < P, 'page start %#x (multi-start)' % first)
            o = s['off']+pg*P+first; left = P-first
            while True:
                p = u64(o); nxt = 4*((p>>51)%4096)
                need(left >= 8, 'pointer crosses page')
                if p >= 2**63:
                    nb += 1; idx = p % 2**24
                    e = u32(imports+4*idx)
                    need(idx < count and e % 512 == 1, 'import %d entry %#x (ordinal %d weak %d) %r' % (idx, e, e%256, (e>>8)&1, cstr(names+e//512)))
                    need(len(cstr(names+e//512)) < 1024, 'long name'); used.add(cstr(names+e//512).decode())
                else: nr += 1
                if nxt == 0: break
                need(8 <= nxt <= left, 'next'); o += nxt; left -= nxt
    return list(dict.fromkeys(bad))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    found = refusals(sys.argv[1])
    print("\n".join(found) or "parse accepts (by this transcription)")
    sys.exit(1 if found else 0)
