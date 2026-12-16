#!/usr/bin/env python3
"""List every MKW PAL address the runtime names: native registrations and MKW_GADDR uses."""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else "runtime")
pats = [
    re.compile(r"PPC_NATIVE_OVERRIDE(?:_VOID)?\(\s*([0-9A-Fa-f]{8})"),
    re.compile(r"REGISTER_NATIVE_\w+\(\s*0x([0-9A-Fa-f]{8})"),
    re.compile(r"MKW_GADDR(?:_CT)?\(\s*([0-9A-Fa-f]{8})\s*\)"),
    re.compile(r"MKW_GUEST_(?:FUNC|NEXT)\(\s*([0-9A-Fa-f]{8})\s*\)"),
]
addrs = set()
for p in list(root.rglob("*.cpp")) + list(root.rglob("*.h")) + list(root.rglob("*.inc")):
    if "third_party" in p.parts or "nsmbw" in p.parts:
        continue  # runtime/src/hle/nsmbw names NSMBW addresses (identity rows in gen_map.py)
    text = p.read_text(errors="replace")
    for pat in pats:
        addrs.update(int(m, 16) for m in pat.findall(text))
for a in sorted(addrs):
    print(f"{a:08X}")
