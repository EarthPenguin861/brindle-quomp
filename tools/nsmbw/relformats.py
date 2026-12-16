"""Wii binary formats: Nintendo LZ (0x10/0x11) compression, DOL executables and REL modules."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field


def lz_decompress(src: bytes) -> bytes:
    """Decompress a Nintendo LZ77 stream (type 0x10 or extended type 0x11)."""
    kind = src[0]
    if kind not in (0x10, 0x11):
        raise ValueError(f"not an LZ stream (type byte 0x{kind:02X})")
    size = int.from_bytes(src[1:4], "little")
    pos = 4
    if size == 0:  # large-file header
        size = int.from_bytes(src[4:8], "little")
        pos = 8
    out = bytearray()
    while len(out) < size:
        flags = src[pos]
        pos += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if not flags & (0x80 >> bit):
                out.append(src[pos])
                pos += 1
                continue
            b0 = src[pos]
            if kind == 0x10:
                length = (b0 >> 4) + 3
                disp = ((b0 & 0xF) << 8 | src[pos + 1]) + 1
                pos += 2
            else:
                hi = b0 >> 4
                if hi == 0:
                    length = ((b0 & 0xF) << 4 | src[pos + 1] >> 4) + 0x11
                    disp = ((src[pos + 1] & 0xF) << 8 | src[pos + 2]) + 1
                    pos += 3
                elif hi == 1:
                    length = ((b0 & 0xF) << 12 | src[pos + 1] << 4 | src[pos + 2] >> 4) + 0x111
                    disp = ((src[pos + 2] & 0xF) << 8 | src[pos + 3]) + 1
                    pos += 4
                else:
                    length = hi + 1
                    disp = ((b0 & 0xF) << 8 | src[pos + 1]) + 1
                    pos += 2
            start = len(out) - disp
            if start < 0:
                raise ValueError("LZ back-reference before start of output")
            for i in range(length):  # byte-wise: overlapping copies are legal
                out.append(out[start + i])
    return bytes(out[:size])


@dataclass
class Section:
    name: str
    addr: int
    data: bytes          # empty for bss
    size: int
    executable: bool
    bss: bool = False


@dataclass
class Dol:
    sections: list[Section]
    entry: int
    bss_addr: int
    bss_size: int

    @staticmethod
    def parse(raw: bytes) -> "Dol":
        offs = struct.unpack_from(">18I", raw, 0x00)
        addrs = struct.unpack_from(">18I", raw, 0x48)
        sizes = struct.unpack_from(">18I", raw, 0x90)
        bss_addr, bss_size, entry = struct.unpack_from(">3I", raw, 0xD8)
        secs = []
        for i in range(18):
            if sizes[i] == 0:
                continue
            text = i < 7
            name = f".text{i}" if text else f".data{i - 7}"
            secs.append(Section(name, addrs[i], raw[offs[i]:offs[i] + sizes[i]], sizes[i], text))
        return Dol(secs, entry, bss_addr, bss_size)


# PowerPC / Dolphin relocation types used by REL files.
R_PPC_NONE, R_PPC_ADDR32, R_PPC_ADDR24, R_PPC_ADDR16 = 0, 1, 2, 3
R_PPC_ADDR16_LO, R_PPC_ADDR16_HI, R_PPC_ADDR16_HA = 4, 5, 6
R_PPC_ADDR14, R_PPC_ADDR14_BRTAKEN, R_PPC_ADDR14_BRNTAKEN = 7, 8, 9
R_PPC_REL24, R_PPC_REL14, R_PPC_REL14_BRTAKEN, R_PPC_REL14_BRNTAKEN = 10, 11, 12, 13
R_DOLPHIN_NOP, R_DOLPHIN_SECTION, R_DOLPHIN_END, R_DOLPHIN_MRKREF = 201, 202, 203, 204


@dataclass
class Reloc:
    section: int      # section patched (in this module)
    offset: int       # offset within that section
    type: int
    target_module: int
    target_section: int
    addend: int


@dataclass
class RelSection:
    index: int
    file_offset: int  # 0 for bss / empty
    size: int
    executable: bool


@dataclass
class Rel:
    module_id: int
    raw: bytes
    sections: list[RelSection]
    bss_size: int
    bss_section: int
    bss_align: int
    align: int
    fix_size: int
    prolog: tuple[int, int]      # (section, offset)
    epilog: tuple[int, int]
    unresolved: tuple[int, int]
    relocs: list[Reloc] = field(default_factory=list)

    @staticmethod
    def parse(raw: bytes) -> "Rel":
        (mod_id, _nxt, _prv, nsec, sec_off, _name_off, _name_sz, version, bss_size,
         _rel_off, imp_off, imp_size) = struct.unpack_from(">12I", raw, 0)
        prolog_s, epilog_s, unres_s, bss_s = struct.unpack_from(">4B", raw, 0x30)
        prolog, epilog, unres = struct.unpack_from(">3I", raw, 0x34)
        align = bss_align = 0x20
        fix_size = 0
        if version >= 2:
            align, bss_align = struct.unpack_from(">2I", raw, 0x40)
        if version >= 3:
            (fix_size,) = struct.unpack_from(">I", raw, 0x48)
        sections = []
        for i in range(nsec):
            off, size = struct.unpack_from(">2I", raw, sec_off + 8 * i)
            sections.append(RelSection(i, off & ~1, size, bool(off & 1)))
        rel = Rel(mod_id, raw, sections, bss_size, bss_s, bss_align or 0x20, align or 0x20, fix_size,
                  (prolog_s, prolog), (epilog_s, epilog), (unres_s, unres))
        for k in range(imp_size // 8):
            target_mod, list_off = struct.unpack_from(">2I", raw, imp_off + 8 * k)
            cur_sec, cur_off, p = 0, 0, list_off
            while True:
                delta, rtype, rsec, addend = struct.unpack_from(">HBBI", raw, p)
                p += 8
                if rtype == R_DOLPHIN_END:
                    break
                if rtype == R_DOLPHIN_SECTION:
                    cur_sec, cur_off = rsec, 0
                    continue
                cur_off += delta
                if rtype in (R_DOLPHIN_NOP, R_PPC_NONE):
                    continue
                rel.relocs.append(Reloc(cur_sec, cur_off, rtype, target_mod, rsec, addend))
        return rel


def apply_reloc(buf: bytearray, off: int, rtype: int, value: int, where: int) -> None:
    """Patch buf[off:] (located at guest address `where`) with relocation value `value`."""
    def r32():
        return struct.unpack_from(">I", buf, off)[0]

    def w32(v):
        struct.pack_into(">I", buf, off, v & 0xFFFFFFFF)

    def w16(v):
        struct.pack_into(">H", buf, off, v & 0xFFFF)

    if rtype == R_PPC_ADDR32:
        w32(value)
    elif rtype == R_PPC_ADDR24:
        w32((r32() & 0xFC000003) | (value & 0x03FFFFFC))
    elif rtype == R_PPC_ADDR16:
        w16(value)
    elif rtype == R_PPC_ADDR16_LO:
        w16(value)
    elif rtype == R_PPC_ADDR16_HI:
        w16(value >> 16)
    elif rtype == R_PPC_ADDR16_HA:
        w16((value >> 16) + (1 if value & 0x8000 else 0))
    elif rtype in (R_PPC_ADDR14, R_PPC_ADDR14_BRTAKEN, R_PPC_ADDR14_BRNTAKEN):
        w32((r32() & 0xFFFF0003) | (value & 0xFFFC))
    elif rtype == R_PPC_REL24:
        d = (value - where)
        if not -0x2000000 <= d < 0x2000000:
            raise ValueError(f"REL24 out of range at 0x{where:08X} -> 0x{value:08X}")
        w32((r32() & 0xFC000003) | (d & 0x03FFFFFC))
    elif rtype in (R_PPC_REL14, R_PPC_REL14_BRTAKEN, R_PPC_REL14_BRNTAKEN):
        d = (value - where)
        w32((r32() & 0xFFFF0003) | (d & 0xFFFC))
    else:
        raise ValueError(f"unsupported relocation type {rtype} at 0x{where:08X}")
