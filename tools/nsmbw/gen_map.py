#!/usr/bin/env python3
"""Write runtime/include/guest_abi/nsmbw_map.inc (MKW PAL address -> NSMBW address) from match results.

Sources, strongest first: exact masked-code matches (match_functions.py), then SDK functions found by name
in NSMBW's dtk/decomp map, then data addresses derived from matched code (absolute lis/addi pairs and
small-data offsets rebased between the games' r13/r2 bases). Only addresses the runtime names are written.
The file is generated from the user's own disc and is not committed.
"""
import argparse
import json
import re
import sys
from pathlib import Path

MKW_SDA, MKW_SDA2 = 0x8038CC00, 0x8038EFA0
NS_SDA, NS_SDA2 = 0x8042F980, 0x80433360
SDK = r"(OS|DVD|GX|VI|AI|AX|DSP|SI|EXI|PAD|WPAD|WUD|NAND|IOS|ISFS|SC|ES|ESP|KPAD|VF|NWC24|MEM|TPL|CX|SO|ARC|USB|IPC|DB|PPC|BTE|GKI)"


def read_map(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        p = line.split(None, 1)
        if len(p) == 2:
            out[int(p[0], 16)] = p[1].strip()
    return out


def name_variants(n):
    out = {n}
    m = re.match(rf"^{SDK}::(.*)$", n)
    if m:
        p, x = m.groups()
        out |= {p + x, "__" + p + x.lstrip("_"), p + x.lstrip("_")}
    return out


PSEUDO = re.compile(r"_case|_switch|^0x")  # MKW MAP entries that are jump-table labels, not functions


def place_by_position(wanted, result, anchors, mk, ns, reach=6):
    """Map a wanted MKW function that lies between two matched neighbours (at most `reach` functions
    away on each side) when NSMBW has exactly as many functions between their images: SDK libraries
    are linked in the same order, so the function in the same slot is the counterpart."""
    mk_list = sorted(a for a, n in mk.items() if not PSEUDO.search(n))
    ns_list = sorted(ns)
    mk_idx = {a: i for i, a in enumerate(mk_list)}
    ns_idx = {a: i for i, a in enumerate(ns_list)}
    placed = {}
    for f in sorted(wanted):
        if f in result or f not in mk_idx:
            continue
        i = mk_idx[f]
        left = next(((p, mk_list[i - p]) for p in range(1, reach + 1)
                     if i - p >= 0 and mk_list[i - p] in anchors), None)
        right = next(((q, mk_list[i + q]) for q in range(1, reach + 1)
                      if i + q < len(mk_list) and mk_list[i + q] in anchors), None)
        if not left or not right:
            continue
        (p, a), (q, b) = left, right
        ja, jb = ns_idx.get(anchors[a]), ns_idx.get(anchors[b])
        if ja is None or jb is None or jb - ja != p + q:
            continue
        placed[f] = ns_list[ja + p]
    return placed


def function_bounds(starts_sorted, addr, limit=0x4000):
    import bisect
    i = bisect.bisect_right(starts_sorted, addr)
    end = starts_sorted[i] if i < len(starts_sorted) else addr + 4
    return addr, min(end, addr + limit)


def data_pairs_from_code(pairs, mk_dol, ns_dol, mk_starts, ns_starts):
    """Absolute data addresses referenced at the same instruction of two same-shaped functions.
    Returns {mkw_abs: {nsmbw_abs: votes}} (small-data offsets already rebased)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from match_functions import Mem, parse_dol
    mm, nm = Mem(parse_dol(Path(mk_dol).read_bytes())), Mem(parse_dol(Path(ns_dol).read_bytes()))
    votes = {}

    def vote(a, b):
        votes.setdefault(a, {}).setdefault(b, 0)
        votes[a][b] += 1

    import difflib
    from match_functions import mask_function
    for ma, na in pairs:
        m0, m1 = function_bounds(mk_starts, ma)
        n0, n1 = function_bounds(ns_starts, na)
        mw_all, nw_all = mm.words(m0, m1), nm.words(n0, n1)
        if not mw_all or not nw_all:
            continue
        # Align on masked words (link-dependent fields hidden), then read references only inside
        # matching runs: a slightly different SDK revision still lines up around each access.
        sm = difflib.SequenceMatcher(None, mask_function(mw_all), mask_function(nw_all), autojunk=False)
        for blk in sm.get_matching_blocks():
            if blk.size < 3:
                continue
            mhi, nhi = {}, {}
            for mw, nw in zip(mw_all[blk.a:blk.a + blk.size], nw_all[blk.b:blk.b + blk.size]):
                op, rd, ra = mw >> 26, (mw >> 21) & 31, (mw >> 16) & 31
                if op == 15 and ra == 0:
                    mhi[rd], nhi[rd] = (mw & 0xFFFF) << 16, (nw & 0xFFFF) << 16
                    continue
                if op in (14, 24, 32, 34, 36, 38, 40, 42, 44, 48, 50, 52, 54) and ra in mhi and ra in nhi:
                    if op == 24:
                        x, y = mhi[ra] | (mw & 0xFFFF), nhi[ra] | (nw & 0xFFFF)
                    else:
                        x = (mhi[ra] + s16(mw & 0xFFFF)) & 0xFFFFFFFF
                        y = (nhi[ra] + s16(nw & 0xFFFF)) & 0xFFFFFFFF
                    if 0x80000000 <= x < 0x81800000 and 0x80000000 <= y < 0x81800000:
                        vote(x, y)
                    if op in (14, 24) and rd != ra:
                        mhi.pop(rd, None), nhi.pop(rd, None)
                elif op in (14, 32, 34, 36, 38, 40, 42, 44, 48, 50, 52, 54) and ra in (2, 13):
                    mb, nb = (MKW_SDA2, NS_SDA2) if ra == 2 else (MKW_SDA, NS_SDA)
                    vote((mb + s16(mw & 0xFFFF)) & 0xFFFFFFFF, (nb + s16(nw & 0xFFFF)) & 0xFFFFFFFF)
                elif op in (14, 15, 24, 32, 33, 34, 35, 40, 41, 42, 43, 31):
                    mhi.pop(rd, None), nhi.pop(rd, None)
    return votes


def call_targets(mem, start, end):
    out = []
    for i, w in enumerate(mem.words(start, end) or []):
        if w >> 26 == 18 and w & 1 and not w & 2:  # bl (relative)
            off = w & 0x3FFFFFC
            if off & 0x2000000:
                off -= 0x4000000
            out.append((start + 4 * i + off) & 0xFFFFFFFF)
    return out


def propagate_calls(pairs, mk_dol, ns_dol, mk_starts, ns_starts):
    """Two matched functions with the same number of calls call counterparts in the same order.
    Returns {mkw callee: nsmbw callee} for callees every voting pair agrees on."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from match_functions import Mem, parse_dol
    mm, nm = Mem(parse_dol(Path(mk_dol).read_bytes())), Mem(parse_dol(Path(ns_dol).read_bytes()))
    votes = {}
    for ma, na in pairs:
        mc = call_targets(mm, *function_bounds(mk_starts, ma))
        nc = call_targets(nm, *function_bounds(ns_starts, na))
        if not mc or len(mc) != len(nc):
            continue
        for x, y in zip(mc, nc):
            votes.setdefault(x, set()).add(y)
    return {x: ys.pop() for x, ys in votes.items() if len(ys) == 1}


def place_data(wanted, result, votes, window=0x100):
    """A wanted global with no direct reference takes the delta of the referenced globals around it,
    when the nearest one below and the nearest one above (both within `window`) agree on it."""
    import bisect
    sure = {}
    for m, v in votes.items():
        ranked = sorted(v.values(), reverse=True)
        if len(ranked) == 1 or ranked[0] >= 3 * ranked[1]:
            sure[m] = max(v.items(), key=lambda kv: kv[1])[0]
    keys = sorted(sure)
    placed = {}
    for x in sorted(wanted):
        if x in result or not (0x80000000 <= x < 0x81800000):
            continue
        if x in sure:
            placed[x] = (sure[x], "dataref")
            continue
        i = bisect.bisect_right(keys, x)
        lo = keys[i - 1] if i else None
        hi = keys[i] if i < len(keys) else None
        if lo is None:
            continue
        delta_lo = sure[lo] - lo
        agrees_above = hi is not None and sure[hi] - hi == delta_lo
        if agrees_above and x - lo <= 8 * window and hi - x <= 8 * window:
            placed[x] = ((x + delta_lo) & 0xFFFFFFFF, "near")
        elif x - lo <= 0x40 and (hi is None or hi - x > 0x40 or agrees_above):
            # Same object as the reference just below it, and nothing close above says otherwise.
            placed[x] = ((x + delta_lo) & 0xFFFFFFFF, "near")
    return placed


def native_names(runtime_root):
    """{MKW address: C++ name} for the runtime's native registrations (OSSuspendThread_HLE_801aa6a8)."""
    out = {}
    pats = [re.compile(r"PPC_NATIVE_OVERRIDE(?:_VOID)?\(\s*([0-9A-Fa-f]{8})\s*,\s*([A-Za-z_]\w*)"),
            re.compile(r"REGISTER_NATIVE_FUNCTION(?:_AS)?\(\s*0x([0-9A-Fa-f]{8})\s*,\s*([A-Za-z_]\w*)")]
    for f in Path(runtime_root).rglob("*.cpp"):
        if "nsmbw" in f.parts:
            continue
        t = f.read_text(errors="replace")
        for pat in pats:
            for a, n in pat.findall(t):
                out.setdefault(int(a, 16), n)
    return out


def sdk_names_from_native(n):
    """OSSuspendThread_HLE_801aa6a8 -> {OSSuspendThread}; OS____PSInit_801a04a0 -> {__OSPSInit, ...}."""
    base = re.sub(r"(_HLE)?(_[0-9A-Fa-f]{8})?$", "", n)
    base = re.sub(r"_HLE$", "", base)
    out = {base}
    m = re.match(r"^([A-Z]{2,5})__+(.*)$", base)  # OS____PSInit -> OS + __PSInit
    if m:
        p, x = m.groups()
        out |= {p + x.lstrip("_"), "__" + p + x.lstrip("_")}
    return out


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--match", required=True)
    ap.add_argument("--want", required=True)
    ap.add_argument("--mkw-map", required=True)
    ap.add_argument("--nsmbw-map", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manual", help="hand-checked MKW->NSMBW pairs (tools/nsmbw/manual_map.txt)")
    ap.add_argument("--runtime-root", help="runtime/src: match natives by their C++ names too")
    ap.add_argument("--identity-dir", help="directory of NSMBW-only natives (identity rows)")
    ap.add_argument("--mkw-dol", help="MKW main.dol: derive more globals from same-shaped function pairs")
    ap.add_argument("--nsmbw-dol", help="NSMBW combined DOL (with --mkw-dol)")
    a = ap.parse_args()
    d = json.loads(Path(a.match).read_text())
    want = {int(x, 16) for x in Path(a.want).read_text().split()}
    mk = read_map(a.mkw_map)
    ns_by_name = {}
    for addr, n in read_map(a.nsmbw_map).items():
        if not n.startswith(("fn_", "func_", "lbl_")):
            ns_by_name.setdefault(n, []).append(addr)

    result, why, never = {}, {}, set()
    if a.manual:
        for line in Path(a.manual).read_text().splitlines():
            line = line.split("#", 1)[0].split()
            if len(line) == 2 and line[1] == "-":
                never.add(int(line[0], 16))  # hand-checked: leave NSMBW's own code in place
            elif len(line) == 2:
                result[int(line[0], 16)] = int(line[1], 16)
                why[int(line[0], 16)] = "manual"
    for k, v in d["functions"].items():
        if int(k, 16) not in result:
            result[int(k, 16)] = int(v, 16)
            why[int(k, 16)] = "code"
    for addr in sorted(want - set(result)):
        hits = sorted({h for n in name_variants(mk.get(addr, "")) for h in ns_by_name.get(n, [])})
        if len(hits) == 1:
            result[addr] = hits[0]
            why[addr] = "name"
    if a.runtime_root:
        ns_unique = {n: v[0] for n, v in ns_by_name.items() if len(v) == 1}
        for addr, cname in sorted(native_names(a.runtime_root).items()):
            if addr in want and addr not in result:
                hits = {ns_unique[c] for c in sdk_names_from_native(cname) if c in ns_unique}
                if len(hits) == 1:
                    result[addr] = hits.pop()
                    why[addr] = "native-name"
    anchors = {int(k, 16): int(v, 16) for k, v in d.get("anchors", d["functions"]).items()}
    for k, v in place_by_position(want, result, anchors, mk, read_map(a.nsmbw_map)).items():
        result[k] = v
        why[k] = "slot"
    if a.mkw_dol and a.nsmbw_dol:
        mk_starts0 = sorted(x for x, n in mk.items() if not PSEUDO.search(n))
        ns_starts0 = sorted(read_map(a.nsmbw_map))
        known = set(anchors.items()) | {(k, v) for k, v in result.items() if why[k] in ("code", "name", "native-name", "slot")}
        for x, y in propagate_calls(sorted(known), a.mkw_dol, a.nsmbw_dol, mk_starts0, ns_starts0).items():
            if x in want and x not in result and y not in result.values():
                result[x] = y
                why[x] = "callee"
    if a.mkw_dol and a.nsmbw_dol:
        mk_starts = sorted(x for x, n in mk.items() if not PSEUDO.search(n))
        ns_starts = sorted(read_map(a.nsmbw_map))
        code_pairs = set(anchors.items()) | {(k, v) for k, v in result.items() if why[k] in ("code", "name", "slot")}
        votes = data_pairs_from_code(sorted(code_pairs), a.mkw_dol, a.nsmbw_dol, mk_starts, ns_starts)
        for k, (v, w) in place_data(want, result, votes).items():
            result[k] = v
            why[k] = w
    for k, v in d["data"].items():
        mkey, nkey = int(k, 16), int(v, 16)
        if mkey >> 24 in (2, 13):
            mbase = MKW_SDA2 if mkey >> 24 == 2 else MKW_SDA
            nbase = NS_SDA2 if nkey >> 24 == 2 else NS_SDA
            mabs = (mbase + s16(mkey & 0xFFFF)) & 0xFFFFFFFF
            nabs = (nbase + s16(nkey & 0xFFFF)) & 0xFFFFFFFF
        else:
            mabs, nabs = mkey, nkey
        if mabs in want and mabs not in result:
            result[mabs] = nabs
            why[mabs] = "data"
    # Two runtime addresses landing on one NSMBW address means at least one match is wrong (and the
    # runtime cannot register two natives at one address): drop every party to the collision.
    targets = {}
    for k, v in result.items():
        targets.setdefault(v, []).append(k)
    for v, ks in targets.items():
        if len(ks) > 1:
            print(f"collision at {v:08X}: " + ", ".join(f"{k:08X} {mk.get(k, '')}" for k in ks) + "; dropped",
                  file=sys.stderr)
            for k in ks:
                del result[k], why[k]
    # NSMBW-only natives (runtime/src/hle/nsmbw) name NSMBW addresses: map each to itself.
    if a.identity_dir:
        pat = re.compile(r"(?:PPC_NATIVE_OVERRIDE(?:_VOID)?\(|REGISTER_NATIVE_FUNCTION(?:_AS)?\(0x)([0-9A-Fa-f]{8})")
        for f in sorted(Path(a.identity_dir).rglob("*.cpp")):
            for m in pat.finditer(f.read_text()):
                x = int(m.group(1), 16)
                if x in result and result[x] != x:
                    sys.exit(f"{f}: NSMBW native 0x{x:08X} is also an MKW runtime address mapped elsewhere")
                result[x] = x
                why[x] = "nsmbw-native"
    lines = ["// Generated by tools/nsmbw/gen_map.py (address pairs only); regenerate, do not hand-edit.",
             "// NSMBW_MAP(mkw_pal, nsmbw)"]
    for k in sorted(result):
        if k in never:
            continue
        lines.append(f"NSMBW_MAP({k:08X}, {result[k]:08X})  // {why[k]} {mk.get(k, '')}")
    Path(a.out).write_text("\n".join(lines) + "\n")
    counts = {w: sum(1 for x in why.values() if x == w) for w in ("manual", "code", "name", "native-name", "slot", "callee", "dataref", "near", "data")}
    print(f"{len(result)}/{len(want)} runtime addresses mapped {counts}; "
          f"{len(want) - len(result)} unmapped", file=sys.stderr)


if __name__ == "__main__":
    main()
