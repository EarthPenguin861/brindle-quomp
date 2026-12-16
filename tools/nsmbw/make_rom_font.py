#!/usr/bin/env python3
"""Build the Wii IPL ROM's ANSI font (the one OSInitFont reads over EXI) from a free TrueType font.

The runtime has no IPL ROM. NSMBW's dRomFontMgr loads the system font through nw4r::ut::RomFont,
whose OSInitFont reads 0x3000 Yay0-compressed bytes at ROM offset 0x1FCF00 and expands the 2-bit
glyph sheets into GX I4 textures. This script writes such a ROM region, so __OSReadROM can serve it.

Format (as NSMBW's OSInitFont/ExpandFontSheet decode it, SMNP01 rev 1 0x801B0EA0/0x801B0C30):
  OSFontHeader (big endian, 0x30 bytes)
    0x00 fontType  0x02 firstChar  0x04 lastChar  0x06 invalChar  0x08 ascent  0x0A descent
    0x0C width     0x0E leading    0x10 cellWidth 0x12 cellHeight 0x14 sheetSize (u32)
    0x18 sheetFormat (0 = I4)  0x1A sheetColumn  0x1C sheetRow  0x1E sheetWidth  0x20 sheetHeight
    0x22 widthTable (u16 offset)  0x24 sheetImage (u32 offset)  0x28 sheetFullSize (u32, I4 bytes)
    0x2C c[4]: I4 intensities for the four 2-bit pixel values (high nibble / low nibble)
  width table: one byte per glyph (glyph = character - 0x20)
  sheet image: 2 bits per pixel in GX I4 tile order (8x8 tiles), expanded in place to I4

The glyphs are rendered from DejaVu Sans (Bitstream Vera license: embedding is allowed).
Usage: make_rom_font.py --ttf DejaVuSans.ttf --out runtime/src/hle/nsmbw/rom_font_ansi.inc [--png check.png]
"""
import argparse
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROM_OFFSET = 0x1FCF00
ROM_SIZE = 0x3000
FIRST, LAST = 0x20, 0xFF
CELL = 24
COLS = ROWS = 10
SHEET_W, SHEET_H = CELL * COLS, CELL * ROWS
COLORS = bytes([0x00, 0x55, 0xAA, 0xFF])


def render(ttf):
    font = ImageFont.truetype(ttf, 20)
    ascent, descent = font.getmetrics()
    count = LAST - FIRST + 1
    sheets = (count + COLS * ROWS - 1) // (COLS * ROWS)
    img = [Image.new("L", (SHEET_W, SHEET_H), 0) for _ in range(sheets)]
    widths = []
    for i in range(count):
        ch = bytes([FIRST + i]).decode("latin-1")
        sheet, k = divmod(i, COLS * ROWS)
        x, y = (k % COLS) * CELL, (k // COLS) * CELL
        printable = ch.isprintable() and not (0x7F <= FIRST + i < 0xA0)
        w = min(CELL, max(1, round(font.getlength(ch)))) if printable else CELL // 3
        if printable:
            ImageDraw.Draw(img[sheet]).text((x, y + (CELL - ascent - descent) // 2), ch, fill=255, font=font)
        widths.append(w)
    return img, widths, ascent, descent


def to_2bpp_tiled(sheet):
    """Pixels in GX I4 tile order (8x8 tiles, rows of tiles), quantised to 2 bits, 4 per byte."""
    px = sheet.load()
    vals = []
    for ty in range(0, SHEET_H, 8):
        for tx in range(0, SHEET_W, 8):
            for y in range(ty, ty + 8):
                for x in range(tx, tx + 8):
                    vals.append(min(3, (px[x, y] + 42) // 85))
    out = bytearray()
    for i in range(0, len(vals), 4):
        out.append(vals[i] << 6 | vals[i + 1] << 4 | vals[i + 2] << 2 | vals[i + 3])
    return bytes(out)


def yay0_compress(data):
    masks, links, chunks = [], bytearray(), bytearray()
    bits, nbits = 0, 0
    head = {}
    pos = 0

    def put_bit(b):
        nonlocal bits, nbits
        bits = bits << 1 | b
        nbits += 1
        if nbits == 32:
            masks.append(bits)
            bits, nbits = 0, 0

    def remember(p):
        if p + 3 <= len(data):
            head.setdefault(data[p:p + 3], []).append(p)

    while pos < len(data):
        best_len, best_dist = 0, 0
        for cand in reversed(head.get(data[pos:pos + 3], [])[-64:]):
            dist = pos - cand
            if dist > 0x1000:
                break
            n = 0
            while n < 0x111 and pos + n < len(data) and data[cand + n] == data[pos + n]:
                n += 1
            if n > best_len:
                best_len, best_dist = n, dist
                if n == 0x111:
                    break
        if best_len >= 3:
            put_bit(0)
            if best_len >= 0x12:
                links += struct.pack(">H", best_dist - 1)
                chunks.append(best_len - 0x12)
            else:
                links += struct.pack(">H", (best_len - 2) << 12 | (best_dist - 1))
            for p in range(pos, pos + best_len):
                remember(p)
            pos += best_len
        else:
            put_bit(1)
            chunks.append(data[pos])
            remember(pos)
            pos += 1
    if nbits:
        masks.append(bits << (32 - nbits))
    mask_bytes = b"".join(struct.pack(">I", m) for m in masks)
    link_off = 0x10 + len(mask_bytes)
    chunk_off = link_off + len(links)
    return b"Yay0" + struct.pack(">III", len(data), link_off, chunk_off) + mask_bytes + links + chunks


def yay0_decompress(src):
    """NSMBW's decoder (0x801AFEF0), for the self-check."""
    size, link, chunk = struct.unpack(">III", src[4:16])
    mask_at, out = 0x10, bytearray()
    bits, left = 0, 0
    while len(out) < size:
        if left == 0:
            bits = struct.unpack(">I", src[mask_at:mask_at + 4])[0]
            mask_at += 4
            left = 32
        if bits & 0x80000000:
            out.append(src[chunk])
            chunk += 1
        else:
            v = src[link] << 8 | src[link + 1]
            link += 2
            n = v >> 12
            if n == 0:
                n = src[chunk] + 0x12
                chunk += 1
            else:
                n += 2
            start = len(out) - (v & 0xFFF) - 1
            for i in range(n):
                out.append(out[start + i])
        bits = (bits << 1) & 0xFFFFFFFF
        left -= 1
    return bytes(out)


def build(ttf):
    sheets, widths, ascent, descent = render(ttf)
    sheet_size = SHEET_W * SHEET_H // 2
    width_table = 0x30
    sheet_image = (width_table + len(widths) + 31) & ~31
    header = struct.pack(
        ">HHHHHHHHHHIHHHHHHII4s",
        0, FIRST, LAST, 0x20, ascent, descent, CELL, 0, CELL, CELL, sheet_size,
        0, COLS, ROWS, SHEET_W, SHEET_H, width_table, sheet_image, sheet_size * len(sheets), COLORS)
    assert len(header) == 0x30
    body = header + bytes(widths)
    body += b"\0" * (sheet_image - len(body))
    body += b"".join(to_2bpp_tiled(s) for s in sheets)
    packed = yay0_compress(body)
    assert yay0_decompress(packed) == body, "Yay0 round trip failed"
    if len(packed) > ROM_SIZE:
        raise SystemExit(f"compressed font is 0x{len(packed):X} bytes; the ROM region holds 0x{ROM_SIZE:X}")
    return body, packed + b"\0" * (ROM_SIZE - len(packed)), len(packed), len(sheets)


def check_png(body, nsheets, path):
    """Expand the sheets the way ExpandFontSheet does and untile them, to eyeball the glyphs."""
    sheet_image = struct.unpack(">I", body[0x24:0x28])[0]
    full = struct.unpack(">I", body[0x28:0x2C])[0]
    src = body[sheet_image:sheet_image + full // 2]
    i4 = bytearray(full)
    for i, b in enumerate(src):
        i4[2 * i] = COLORS[b >> 6 & 3] & 0xF0 | COLORS[b >> 4 & 3] & 0x0F
        i4[2 * i + 1] = COLORS[b >> 2 & 3] & 0xF0 | COLORS[b & 3] & 0x0F
    out = Image.new("L", (SHEET_W * nsheets, SHEET_H))
    px = out.load()
    per = SHEET_W * SHEET_H // 2
    for s in range(nsheets):
        n = 0
        for ty in range(0, SHEET_H, 8):
            for tx in range(0, SHEET_W, 8):
                for y in range(ty, ty + 8):
                    for x in range(tx, tx + 8, 2):
                        b = i4[s * per + n]
                        n += 1
                        px[s * SHEET_W + x, y] = (b >> 4) * 17
                        px[s * SHEET_W + x + 1, y] = (b & 15) * 17
    out.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ttf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--png")
    a = ap.parse_args()
    body, rom, packed_len, nsheets = build(a.ttf)
    lines = [
        "// Generated by tools/nsmbw/make_rom_font.py from DejaVu Sans (Bitstream Vera license); do not edit.",
        f"// IPL ROM ANSI font: 0x{ROM_SIZE:X} bytes at ROM offset 0x{ROM_OFFSET:X} "
        f"(Yay0, 0x{packed_len:X} used, 0x{len(body):X} decompressed).",
        f"constexpr uint32_t kRomFontAnsiOffset = 0x{ROM_OFFSET:X}u;",
        f"constexpr uint8_t kRomFontAnsi[0x{ROM_SIZE:X}] = {{",
    ]
    for i in range(0, len(rom), 16):
        lines.append("    " + ", ".join(f"0x{b:02X}" for b in rom[i:i + 16]) + ",")
    lines.append("};")
    Path(a.out).write_text("\n".join(lines) + "\n")
    if a.png:
        check_png(body, nsheets, a.png)
    print(f"font: {nsheets} sheets, 0x{len(body):X} bytes, Yay0 0x{packed_len:X}/0x{ROM_SIZE:X} -> {a.out}")


if __name__ == "__main__":
    main()
