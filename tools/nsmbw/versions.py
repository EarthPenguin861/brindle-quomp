"""Port NSMBW addresses between versions with a Kamek-style versions file (versions-nsmbw.txt).

Each [VERSION] block maps addresses of its parent ("extend X") to its own; ranges are inclusive.
"""
import re
import sys


def load(path):
    blocks, cur = {}, None
    for line in open(path, encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"\[(\w+)\]", line)
        if m:
            cur = blocks.setdefault(m.group(1), {"parent": None, "ranges": []})
            continue
        if line.startswith("extend "):
            cur["parent"] = line.split()[1]
            continue
        m = re.fullmatch(r"([0-9a-fA-F]+)-(\*|[0-9a-fA-F]+):\s*([+-])0x([0-9a-fA-F]+)", line)
        if m:
            lo = int(m.group(1), 16)
            hi = 0xFFFFFFFF if m.group(2) == "*" else int(m.group(2), 16)
            d = int(m.group(4), 16) * (1 if m.group(3) == "+" else -1)
            cur["ranges"].append((lo, hi, d))
    return blocks


def port(blocks, addr, target):
    """Map a P1 address to `target`. Returns None when the address has no counterpart."""
    chain = []
    v = target
    while v:
        chain.append(v)
        v = blocks[v]["parent"]
    for v in reversed(chain):
        if blocks[v]["parent"] is None:
            continue  # base version
        for lo, hi, d in blocks[v]["ranges"]:
            if lo <= addr <= hi:
                addr += d
                break
        else:
            return None
    return addr


if __name__ == "__main__":
    b = load(sys.argv[1])
    for a in sys.argv[3:]:
        r = port(b, int(a, 16), sys.argv[2])
        print(a, "->", "unmapped" if r is None else f"{r:08X}")
