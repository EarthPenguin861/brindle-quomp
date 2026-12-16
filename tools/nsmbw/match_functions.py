#!/usr/bin/env python3
"""Find MKW (PAL) functions inside NSMBW by masked-code matching.

The WiiCompiled runtime binds ~600 native overrides to Mario Kart Wii PAL addresses, almost all in Nintendo's
shared libraries (RVL SDK, EGG, NW4R), which NSMBW links too. This tool locates each of those functions in
NSMBW's main.dol by comparing instruction streams with every link-time-dependent field masked out
(branch targets, lis/addi address halves, small-data offsets), and then derives data-address equivalences
(MKW global -> NSMBW global) from the matched pairs.

Output: a JSON with {"functions": {mkw_hex: nsmbw_hex}, "data": {mkw_hex: nsmbw_hex}, "unmatched": [...]}.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path


def parse_dol(raw: bytes):
    offs = struct.unpack_from(">18I", raw, 0)
    addrs = struct.unpack_from(">18I", raw, 0x48)
    sizes = struct.unpack_from(">18I", raw, 0x90)
    secs = []
    for i in range(18):
        if sizes[i]:
            secs.append((addrs[i], raw[offs[i]:offs[i] + sizes[i]], i < 7))
    return secs


class Mem:
    def __init__(self, secs):
        self.secs = secs

    def words(self, start: int, end: int):
        for base, data, _ in self.secs:
            if base <= start and end <= base + len(data):
                o = start - base
                return list(struct.unpack_from(f">{(end - start) // 4}I", data, o))
        return None

    def text_ranges(self):
        return [(b, b + len(d)) for b, d, x in self.secs if x]


DFORM_GPR_LOADS = {32, 33, 34, 35, 40, 41, 42, 43, 46}
DFORM_UPDATE = {33, 35, 37, 39, 41, 43, 45, 47, 49, 51, 53, 55, 57, 61}
DFORM = {14, 24, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47,
         48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 60, 61}


def mask_function(words: list[int]) -> list[int]:
    """Mask link-dependent fields. Tracks registers set by lis so the paired low half is masked too.
    Masking is applied identically to both games, so imprecise tracking only costs ambiguity."""
    out = []
    lis_regs: set[int] = set()
    for w in words:
        op = w >> 26
        rd = (w >> 21) & 31
        ra = (w >> 16) & 31
        m = w
        if op == 18:                       # b / bl / ba
            m = w & 0xFC000003
        elif op == 15:                     # addis / lis
            m = w & 0xFFFF0000
            if ra == 0:
                lis_regs.add(rd)
            else:
                lis_regs.discard(rd)
        elif op in DFORM:
            if ra in (2, 13) or ra in lis_regs:
                m = w & (0xFFFFF000 if op in (56, 57, 60, 61) else 0xFFFF0000)
            if op == 14 or op in DFORM_GPR_LOADS:
                lis_regs.discard(rd)
            elif op == 24:
                lis_regs.discard(ra)
            if op in DFORM_UPDATE:
                lis_regs.discard(ra)
        out.append(m)
    return out


MIN_UNIQUE_WORDS = 6


def function_words(mem: Mem, start: int, end: int):
    w = mem.words(start, end)
    if w is None:
        return None
    while w and w[-1] == 0:
        w.pop()
    return w


def load_mkw_starts(map_path: Path) -> list[int]:
    starts = set()
    for line in map_path.read_text().splitlines():
        parts = line.split()
        if parts:
            try:
                starts.add(int(parts[0], 16))
            except ValueError:
                pass
    return sorted(starts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mkw-dol", required=True, type=Path)
    ap.add_argument("--mkw-map", required=True, type=Path)
    ap.add_argument("--nsmbw-dol", required=True, type=Path)
    ap.add_argument("--want", type=Path, help="file of MKW hex addresses to match (default: all DOL functions)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    mkw = Mem(parse_dol(args.mkw_dol.read_bytes()))
    ns = Mem(parse_dol(args.nsmbw_dol.read_bytes()))
    starts = load_mkw_starts(args.mkw_map)
    mkw_text = mkw.text_ranges()
    starts = [s for s in starts if any(a <= s < b for a, b in mkw_text)]
    want = None
    if args.want:
        want = {int(l.strip(), 16) for l in args.want.read_text().split() if l.strip()}

    # Index NSMBW text: masked words at every aligned position, keyed by the first K masked words.
    K = 4
    ns_masked: dict[int, list[int]] = {}
    index: dict[tuple, list[tuple[int, int]]] = defaultdict(list)
    for a, b in ns.text_ranges():
        raw = ns.words(a, b)
        masked = mask_function(raw)  # lis tracking across functions is harmless for indexing
        ns_masked[a] = (raw, masked)
        for i in range(len(masked) - K):
            index[tuple(masked[i:i + K])].append((a, i))

    def ns_masked_at(base: int, i: int, n: int):
        raw, _ = ns_masked[base]
        if i + n > len(raw):
            return None
        return mask_function(raw[i:i + n]), raw[i:i + n]

    functions, ambiguous, unmatched = {}, {}, []
    pairs = []
    for idx, s in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else next(b for a, b in mkw_text if a <= s < b)
        raw = function_words(mkw, s, end)
        if not raw or len(raw) < 2:
            unmatched.append(f"{s:08X}")
            continue
        masked = mask_function(raw)
        n = len(masked)
        cands = []
        if n >= K:
            for base, i in index.get(tuple(masked[:K]), ()):
                got = ns_masked_at(base, i, n)
                if got and got[0] == masked:
                    cands.append((base + 4 * i, got[1]))
        if len(cands) == 1 and n >= MIN_UNIQUE_WORDS:
            functions[f"{s:08X}"] = f"{cands[0][0]:08X}"
            pairs.append((s, raw, cands[0][0], cands[0][1]))
        elif cands:
            ambiguous[f"{s:08X}"] = [f"{c[0]:08X}" for c in cands[:64]]
        elif n < K:
            ambiguous[f"{s:08X}"] = ["*"]   # too short to index; only the call graph can place it
        else:
            unmatched.append(f"{s:08X}")

    # Resolve ambiguous functions by call-graph: an ambiguous MKW function called (bl) at the same
    # instruction index from a uniquely matched pair resolves to that call's NSMBW target.
    def bl_target(addr, w):
        d = w & 0x03FFFFFC
        if d & 0x02000000:
            d -= 0x04000000
        return (addr + d) & 0xFFFFFFFF if not w & 2 else d & 0xFFFFFFFF

    changed = True
    while changed:
        changed = False
        for ms, mraw, ns_s, nraw in list(pairs):
            for i, (mw, nw) in enumerate(zip(mraw, nraw)):
                if mw >> 26 == 18 and mw & 1:
                    mt = bl_target(ms + 4 * i, mw)
                    nt = bl_target(ns_s + 4 * i, nw)
                    key = f"{mt:08X}"
                    if key not in ambiguous:
                        continue
                    idx = starts.index(mt)
                    r = function_words(mkw, mt, starts[idx + 1])
                    nr = ns.words(nt, nt + 4 * len(r)) if r else None
                    if not nr or mask_function(nr) != mask_function(r):
                        continue
                    if f"{nt:08X}" in ambiguous[key] or ambiguous[key] == ["*"]:
                        functions[key] = f"{nt:08X}"
                        del ambiguous[key]
                        pairs.append((mt, r, nt, nr))
                        changed = True

    # Call-graph propagation into functions whose code differs between the games: an exactly matched
    # caller pair calls (bl) the same callee at the same instruction index. Votes must be unanimous.
    votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for ms, mraw, ns_s, nraw in pairs:
        for i, (mw, nw) in enumerate(zip(mraw, nraw)):
            if mw >> 26 == 18 and mw & 1 and nw >> 26 == 18 and nw & 1:
                votes[bl_target(ms + 4 * i, mw)][bl_target(ns_s + 4 * i, nw)] += 1
    propagated = {}
    for mt, v in votes.items():
        key = f"{mt:08X}"
        if key in functions or len(v) != 1:
            continue
        if want is not None and mt not in want:
            continue
        (nt, count), = v.items()
        propagated[key] = f"{nt:08X}"
        ambiguous.pop(key, None)
        if key in unmatched:
            unmatched.remove(key)
    functions.update(propagated)
    if want is not None:
        multi = sum(1 for mt, v in votes.items() if mt in want and len(v) > 1)
        hit = sum(1 for mt in votes if mt in want)
        print(f"call-graph: {len(votes)} callees seen in exact pairs, {hit} wanted, {multi} wanted with "
              f"conflicting votes, {len(propagated)} propagated (all, before the want filter)", file=sys.stderr)

    # Call-graph propagation into functions whose code differs between the games: an exactly matched
    # caller pair calls (bl) the same callee at the same instruction index. Votes must be unanimous.
    votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for ms, mraw, ns_s, nraw in pairs:
        for i, (mw, nw) in enumerate(zip(mraw, nraw)):
            if mw >> 26 == 18 and mw & 1 and nw >> 26 == 18 and nw & 1:
                votes[bl_target(ms + 4 * i, mw)][bl_target(ns_s + 4 * i, nw)] += 1
    propagated = {}
    for mt, v in votes.items():
        key = f"{mt:08X}"
        if key in functions or len(v) != 1:
            continue
        (nt, _count), = v.items()
        propagated[key] = f"{nt:08X}"
        ambiguous.pop(key, None)
        if key in unmatched:
            unmatched.remove(key)
    functions.update(propagated)
    if want is not None:
        multi = sum(1 for mt, v in votes.items() if mt in want and len(v) > 1)
        hit = sum(1 for mt in votes if mt in want)
        print(f"call-graph: {len(votes)} callees seen in exact pairs, {hit} wanted, {multi} wanted with "
              f"conflicting votes, {len(propagated)} propagated (all, before the want filter)", file=sys.stderr)

    # Data equivalences from lis/addi|load|store pairs and SDA offsets.
    data_votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    sda = {}
    for ms, mraw, ns_s, nraw in pairs:
        mhi, nhi = {}, {}
        for mw, nw in zip(mraw, nraw):
            op, rd, ra = mw >> 26, (mw >> 21) & 31, (mw >> 16) & 31
            if op == 15 and ra == 0:
                mhi[rd] = (mw & 0xFFFF) << 16
                nhi[rd] = (nw & 0xFFFF) << 16
                continue
            if op in (14, 24, 32, 34, 36, 38, 40, 42, 44, 48, 50, 52, 54) and ra in mhi and ra in nhi:
                lo_m = mw & 0xFFFF
                lo_n = nw & 0xFFFF
                if op == 24:
                    ma, na = mhi[ra] | lo_m, nhi[ra] | lo_n
                else:
                    ma = (mhi[ra] + (lo_m - 0x10000 if lo_m & 0x8000 else lo_m)) & 0xFFFFFFFF
                    na = (nhi[ra] + (lo_n - 0x10000 if lo_n & 0x8000 else lo_n)) & 0xFFFFFFFF
                if 0x80000000 <= ma < 0x81800000:
                    data_votes[ma][na] += 1
                if op in (14, 24) and rd != ra:
                    mhi.pop(rd, None)
                    nhi.pop(rd, None)
            elif op in (14, 32, 34, 36, 38, 40, 42, 44, 48, 50, 52, 54) and ra in (2, 13):
                lo_m = mw & 0xFFFF
                lo_n = nw & 0xFFFF
                sm = lo_m - 0x10000 if lo_m & 0x8000 else lo_m
                sn = lo_n - 0x10000 if lo_n & 0x8000 else lo_n
                data_votes[(ra << 24) | (sm & 0xFFFF)][(ra << 24) | (sn & 0xFFFF)] += 1
            elif op in (14, 15, 24, 32, 33, 34, 35, 40, 41, 42, 43, 31):
                mhi.pop(rd, None)
                nhi.pop(rd, None)
    data = {}
    conflicts = {}
    for ma, votes in data_votes.items():
        best = max(votes.items(), key=lambda kv: kv[1])
        key = f"{ma:08X}"
        if len(votes) == 1:
            data[key] = f"{best[0]:08X}"
        else:
            conflicts[key] = {f"{k:08X}": v for k, v in votes.items()}

    # Every exact pair, wanted or not: gen_map.py uses them as anchors to place unmatched functions
    # by their position between matched neighbours (SDK libraries keep their function order).
    anchors = dict(functions)
    if want is not None:
        keep = {f"{w:08X}" for w in want}
        functions = {k: v for k, v in functions.items() if k in keep}
        ambiguous = {k: v for k, v in ambiguous.items() if k in keep}
        unmatched = [k for k in unmatched if k in keep]
        propagated = {k: v for k, v in propagated.items() if k in keep}
    result = {
        "propagated": sorted(propagated),
        "functions": functions,
        "anchors": anchors,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "data": data,
        "data_conflicts": conflicts,
        "note": "data keys 02xxxxxx/0Dxxxxxx are r2/r13 small-data offsets (low 16 bits)",
    }
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True))
    total = len(functions) + len(ambiguous) + len(unmatched)
    print(f"matched {len(functions)}/{total}, ambiguous {len(ambiguous)}, unmatched {len(unmatched)}, "
          f"data {len(data)} (+{len(conflicts)} conflicting)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
