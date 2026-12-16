#!/usr/bin/env python3
"""Build the translator inputs for NSMBW: one combined DOL and a function map.

NSMBW keeps most of its code in four REL modules (d_profileNP, d_basesNP, d_enemiesNP, d_en_bossNP) that
the game links after the strap screen at deterministic addresses. The WiiCompiled translator reads a DOL,
so this tool links every REL at its fixed address (OSLinkFixed layout: module header at the load address,
.bss right after the fixed part) and writes the result as extra DOL sections. Adjacent DOL data sections
are merged to free section slots.

It also writes MAP.txt (one "address name" per function) from decomp-toolkit's analysis (dtk dol split),
using section-relative REL symbols resolved to the fixed addresses, plus a layout JSON the runtime uses
to check that the game's own loader put each module where the translation assumed.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relformats import Rel, apply_reloc, lz_decompress  # noqa: E402

MODULES = ["d_profileNP", "d_basesNP", "d_enemiesNP", "d_en_bossNP"]
SECTION_NAMES = {1: ".text", 2: ".ctors", 3: ".dtors", 4: ".rodata", 5: ".data", 6: ".bss"}


def align(v: int, a: int) -> int:
    return (v + a - 1) & ~(a - 1)


def parse_dol(raw: bytes):
    offs = struct.unpack_from(">18I", raw, 0)
    addrs = struct.unpack_from(">18I", raw, 0x48)
    sizes = struct.unpack_from(">18I", raw, 0x90)
    bss_addr, bss_size, entry = struct.unpack_from(">3I", raw, 0xD8)
    text, data = [], []
    for i in range(18):
        if sizes[i]:
            (text if i < 7 else data).append([addrs[i], bytearray(raw[offs[i]:offs[i] + sizes[i]])])
    return text, data, bss_addr, bss_size, entry


def merge_adjacent(secs):
    secs = sorted(secs, key=lambda s: s[0])
    out = []
    for addr, buf in secs:
        if out and out[-1][0] + len(out[-1][1]) == addr:
            out[-1][1].extend(buf)
        else:
            out.append([addr, bytearray(buf)])
    return out


def write_dol(path: Path, text, data, bss_addr, bss_size, entry):
    if len(text) > 7 or len(data) > 11:
        raise SystemExit(f"too many sections: {len(text)} text, {len(data)} data")
    header = bytearray(0x100)
    body = bytearray()
    off = 0x100
    for slot, (addr, buf) in [(i, s) for i, s in enumerate(text)] + [(7 + i, s) for i, s in enumerate(data)]:
        struct.pack_into(">I", header, 4 * slot, off)
        struct.pack_into(">I", header, 0x48 + 4 * slot, addr)
        struct.pack_into(">I", header, 0x90 + 4 * slot, len(buf))
        body += buf
        pad = align(len(buf), 0x20) - len(buf)
        body += b"\0" * pad
        off += len(buf) + pad
    struct.pack_into(">3I", header, 0xD8, bss_addr, bss_size, entry)
    path.write_bytes(bytes(header + body))


def load_versions(path: Path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import versions
    return versions, versions.load(path)


SYM_RE = re.compile(r"^(\S+) = (\.\w+):0x([0-9A-Fa-f]+); // type:function size:0x([0-9A-Fa-f]+)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", required=True, type=Path, help="extracted disc DATA directory")
    ap.add_argument("--dtk", required=True, type=Path, help="dtk project dir with *symbols.txt")
    ap.add_argument("--versions", required=True, type=Path, help="Kamek versions-nsmbw.txt")
    ap.add_argument("--version", default="P1")
    ap.add_argument("--decomp-syms", type=Path, help="NSMBW-Decomp syms.txt (P1 names)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    versions_mod, vmap = load_versions(args.versions)
    # PAL v1 module load addresses (NSMBW-Decomp slices baseAddr), ported to the target version.
    p1_bases = {"d_profileNP": 0x807685A0, "d_basesNP": 0x8076D770,
                "d_enemiesNP": 0x809A2D90, "d_en_bossNP": 0x80B1CA10}

    text, data, bss_addr, bss_size, entry = parse_dol((args.game / "sys/main.dol").read_bytes())
    data = merge_adjacent(data)

    rels, layout = {}, []
    sec_addr = {}
    for name in MODULES:
        raw = (args.game / f"files/rels/{name}.rel.LZ").read_bytes()
        raw = lz_decompress(raw) if raw[0] in (0x10, 0x11) else raw
        rel = Rel.parse(raw)
        base = versions_mod.port(vmap, p1_bases[name], args.version)
        if base is None:
            raise SystemExit(f"{name}: no {args.version} address for the PAL load address")
        bss = align(base + rel.fix_size, rel.bss_align)
        addrs = {}
        for s in rel.sections:
            if s.file_offset:
                addrs[s.index] = base + s.file_offset
            elif s.size and not s.executable:
                addrs[s.index] = bss  # the only sized section without file data is .bss
        rels[rel.module_id] = (name, rel, base, bytearray(raw[:rel.fix_size]))
        sec_addr[rel.module_id] = addrs
        layout.append({
            "name": name, "module_id": rel.module_id,
            "module_addr": f"0x{base:08X}", "fix_size": f"0x{rel.fix_size:X}",
            "bss_addr": f"0x{bss:08X}", "bss_size": f"0x{rel.bss_size:X}",
            "sections": {SECTION_NAMES.get(i, str(i)): f"0x{a:08X}" for i, a in sorted(addrs.items())},
            "prolog": f"0x{addrs[rel.prolog[0]] + rel.prolog[1]:08X}",
            "epilog": f"0x{addrs[rel.epilog[0]] + rel.epilog[1]:08X}",
            "unresolved": f"0x{addrs[rel.unresolved[0]] + rel.unresolved[1]:08X}",
        })

    unresolved_imports = 0
    for mod_id, (name, rel, base, img) in rels.items():
        for r in rel.relocs:
            if r.target_module == 0:
                value = r.addend
            elif r.target_module in sec_addr:
                value = sec_addr[r.target_module][r.target_section] + r.addend
            else:
                unresolved_imports += 1
                continue
            where = sec_addr[mod_id][r.section] + r.offset
            if r.section not in sec_addr[mod_id] or where - base >= rel.fix_size:
                continue  # bss has no file bytes; OSLink never relocates into it
            apply_reloc(img, where - base, r.type, value & 0xFFFFFFFF, where)

    for mod_id, (name, rel, base, img) in sorted(rels.items()):
        t = next(s for s in rel.sections if s.executable and s.size)
        text.append([base + t.file_offset, img[t.file_offset:t.file_offset + t.size]])
        end_text = t.file_offset + t.size
        data.append([base + end_text, img[end_text:rel.fix_size]])
    write_dol(args.out / "main_combined.dol", text, data, bss_addr, bss_size, entry)

    # Function map.
    funcs: dict[int, str] = {}
    for line in (args.dtk / "symbols.txt").read_text().splitlines():
        m = SYM_RE.match(line)
        if m:
            funcs[int(m.group(3), 16)] = m.group(1)
    name_to_id = {name: mid for mid, (name, *_r) in rels.items()}
    for name in MODULES:
        mid = name_to_id[name]
        text_addr = sec_addr[mid][1]
        for line in (args.dtk / f"{name}_symbols.txt").read_text().splitlines():
            m = SYM_RE.match(line)
            if m and m.group(2) == ".text":
                funcs[text_addr + int(m.group(3), 16)] = m.group(1)
    named = 0
    if args.decomp_syms:
        for line in args.decomp_syms.read_text().splitlines():
            if "=" not in line:
                continue
            sym, addr = line.split("=", 1)
            a = versions_mod.port(vmap, int(addr.strip(), 16), args.version)
            if a is not None and a in funcs and funcs[a].startswith(("fn_", "func_")):
                funcs[a] = sym.strip()
                named += 1
    with open(args.out / "MAP.txt", "w") as f:
        for a in sorted(funcs):
            f.write(f"{a:08x} {funcs[a]}\n")
    (args.out / "rel_layout.json").write_text(json.dumps({"version": args.version, "modules": layout}, indent=1))
    print(f"combined DOL: {len(text)} text + {len(data)} data sections; {len(funcs)} functions "
          f"({named} decomp names); {unresolved_imports} relocations to modules outside the set")
    return 0


if __name__ == "__main__":
    sys.exit(main())
