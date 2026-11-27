#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Q-FPGA-10: first divergence between two VCDs of the same bench run, one on the RTL and one on a netlist
(scripts/netsim_raster.py --waves / --rtl).

  vcd_diff.py <rtl.vcd> <net.vcd> [--strip u_viv] [--after-reset rst_ni] [--show 30]

Signals are matched by hierarchical name and width (the netlist's wrapper level `u_viv` is removed from its names);
with hierarchy kept (export_raster.tcl ooc: -flatten_hierarchy none) that covers the top ports and every
submodule's ports. Differences before the reset is released (first rise of a signal named --after-reset) and
X / Z values are ignored. Prints the earliest time with a difference and the differing signals at that time,
shallowest scope first: the deepest module whose inputs still agree but whose outputs differ is the suspect."""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict


def header(path):
    """{full name: (id, width)} and the file offset where value changes start."""
    sigs, scope = {}, []
    with open(path, "r", errors="replace") as f:
        while True:
            line = f.readline()
            if not line:
                break
            s = line.split()
            if not s:
                continue
            if s[0] == "$scope":
                scope.append(s[2])
            elif s[0] == "$upscope":
                scope.pop()
            elif s[0] == "$var":
                width, ident, name = int(s[2]), s[3], s[4]
                full = ".".join(scope + [name])
                sigs[full] = (ident, width)
            elif s[0] == "$enddefinitions":
                return sigs, f.tell()
    raise SystemExit(f"vcd_diff: no $enddefinitions in {path}")


def changes(path, offset, ids):
    """{id: [(time, value string)]} for the wanted ids."""
    out = defaultdict(list)
    t = 0
    with open(path, "r", errors="replace") as f:
        f.seek(offset)
        for line in f:
            if not line or line[0] == "$":
                continue
            c = line[0]
            if c == "#":
                t = int(line[1:])
            elif c in "bBrR":
                v, ident = line[1:].split()
                if ident in ids:
                    out[ident].append((t, v))
            elif c in "01xXzZ":
                ident = line[1:].strip()
                if ident in ids:
                    out[ident].append((t, c))
    return out


def norm(v: str, width: int) -> str | None:
    v = v.lower()
    if "x" in v or "z" in v:
        return None
    return format(int(v, 2), f"0{width}b") if width > 1 else v


def value_at(hist, t):
    """Last value at or before t (hist sorted by time)."""
    lo, hi, best = 0, len(hist) - 1, None
    while lo <= hi:
        m = (lo + hi) // 2
        if hist[m][0] <= t:
            best, lo = hist[m][1], m + 1
        else:
            hi = m - 1
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rtl")
    ap.add_argument("net")
    ap.add_argument("--strip", default="u_viv", help="wrapper scope removed from netlist names")
    ap.add_argument("--after-reset", default="rst_ni", help="compare only after this signal first rises")
    ap.add_argument("--show", type=int, default=30)
    ap.add_argument("--all", action="store_true",
                    help="also compare unqualified internal signals (default: only handshakes and data while valid)")
    ap.add_argument("--ignore", action="append", default=[],
                    help="regex of signal names to skip (e.g. a port Vivado tied off because its logic was unused)")
    a = ap.parse_args(argv)

    rs, roff = header(a.rtl)
    ns, noff = header(a.net)
    ns = {re.sub(rf"\.{re.escape(a.strip)}(?=\.|$)", "", k, count=1): v for k, v in ns.items()}
    common = sorted(k for k in rs if k in ns and rs[k][1] == ns[k][1]
                    and not any(re.search(r, k) for r in a.ignore))
    print(f"vcd_diff: {len(rs)} RTL signals, {len(ns)} netlist signals, {len(common)} matched by name and width")
    if not common:
        print("vcd_diff: nothing to compare (scope names differ?). First names:\n  RTL: " +
              " ".join(list(rs)[:5]) + "\n  net: " + " ".join(list(ns)[:5]))
        return 2
    rch = changes(a.rtl, roff, {rs[k][0] for k in common})
    nch = changes(a.net, noff, {ns[k][0] for k in common})

    # reset release: first rise of the shallowest signal named after_reset
    t0 = 0
    rst = sorted((k for k in common if k.split(".")[-1] == a.after_reset), key=lambda k: k.count("."))
    if rst:
        hist = rch[rs[rst[0]][0]]
        rises = [t for (tp, vp), (t, v) in zip(hist, hist[1:]) if vp == "0" and v == "1"]
        t0 = rises[0] if rises else 0
    print(f"vcd_diff: comparing from t={t0} (first rise of {rst[0] if rst else '-'})")

    # qualification: a data signal counts only while its handshake says it is valid (same prefix + _valid, same
    # direction suffix; RAM write data / address with we_i, read address with re_i). Valid / ready / enable signals
    # are always compared; other internal signals only with --all (pipeline registers without reset carry
    # don't-care data until the first valid input, and their power-on contents differ between RTL and netlist).
    def qualifier(k):
        scope, name = k.rsplit(".", 1)
        if re.search(r"(valid|ready|_we_|we_i|re_i|en_i|start|busy|idle)", name):
            return "always"
        if name in ("wdata_i", "waddr_i", "wbe_i"):
            q = f"{scope}.we_i"
            return q if q in rs else None
        if name == "raddr_i":
            q = f"{scope}.re_i"
            return q if q in rs else None
        m = re.match(r"(.+)_([io])$", name)
        if m:
            parts = m.group(1).split("_")
            for n in range(len(parts), 0, -1):
                q = f"{scope}.{'_'.join(parts[:n])}_valid_{m.group(2)}"
                if q in rs:
                    return q
        return "always" if a.all else None

    quals = {k: qualifier(k) for k in common}
    skipped = sum(1 for q in quals.values() if q is None)
    print(f"vcd_diff: {len(common) - skipped} signals compared ({skipped} unqualified internal signals skipped; --all)")
    qhist = {q: rch.get(rs[q][0], []) for q in set(quals.values()) if q not in (None, "always")}

    # bits the netlist never changes after reset while the RTL does: drivers Vivado removed or tied off (port of
    # unused logic, e.g. a busy_o nobody reads); left out of the comparison and listed
    def const_mask(hist, w, after):
        vals = [norm(v, w) for t, v in hist if t >= after]
        vals = [v for v in vals if v is not None]
        last = None
        for t, v in hist:
            if t < after:
                last = v
        if last is not None and norm(last, w) is not None:
            vals.insert(0, norm(last, w))
        if not vals:
            return None
        return [all(v[i] == vals[0][i] for v in vals) for i in range(w)], vals[0]

    tied = {}
    for k in common:
        w = rs[k][1]
        nm = const_mask(nch.get(ns[k][0], []), w, t0)
        rm = const_mask(rch.get(rs[k][0], []), w, t0)
        if nm is None or rm is None:
            continue
        bits = [i for i in range(w) if nm[0][i] and not rm[0][i]]
        if bits:
            tied[k] = bits
    if tied:
        print(f"vcd_diff: {len(tied)} signals with netlist bits constant for the whole run while the RTL toggles them "
              "(driver removed / tied off by synthesis; those bits are not compared):")
        for k, bits in sorted(tied.items())[:a.show]:
            print(f"  {k}  bits {bits if len(bits) < 8 else f'{len(bits)} of {rs[k][1]}'}")

    def masked(v, k):
        if k not in tied or v is None:
            return v
        w = len(v)
        return "".join("0" if (w - 1 - i) in tied[k] else c for i, c in enumerate(v))

    first, diffs = None, []
    for k in common:
        q = quals[k]
        if q is None:
            continue
        if k in tied and len(tied[k]) == rs[k][1]:
            continue
        w = rs[k][1]
        rh, nh = rch.get(rs[k][0], []), nch.get(ns[k][0], [])
        times = sorted({t for t, _ in rh} | {t for t, _ in nh} | ({t for t, _ in qhist[q]} if q != "always" else set()))
        for t in times:
            if t < t0:
                continue
            if q != "always" and value_at(qhist[q], t) != "1":
                continue
            rv, nv = value_at(rh, t), value_at(nh, t)
            rv = masked(norm(rv, w), k) if rv is not None else None
            nv = masked(norm(nv, w), k) if nv is not None else None
            if rv is None or nv is None or rv == nv:
                continue
            diffs.append((t, k, rv, nv))
            break
    if not diffs:
        print("vcd_diff: no difference on the matched signals")
        return 0
    first = min(t for t, *_ in diffs)
    at = sorted((d for d in diffs if d[0] == first), key=lambda d: (d[1].count("."), d[1]))
    print(f"vcd_diff: first difference at t={first}: {len(at)} signals (of {len(diffs)} that differ at some time)")
    for t, k, rv, nv in at[:a.show]:
        print(f"  {k}\n      RTL {int(rv, 2):#x}   net {int(nv, 2):#x}   (width {len(rv)})")
    top = sorted(d for d in diffs if d[1].startswith("$rootio."))
    if top:
        print("vcd_diff: top-level ports (what the bench sees), first difference each:")
        for t, k, rv, nv in top[:a.show]:
            print(f"  t={t}  {k}: RTL {int(rv, 2):#x}  net {int(nv, 2):#x}")
    later = sorted(diffs)[:a.show]
    print("vcd_diff: earliest difference per signal (first ones):")
    for t, k, rv, nv in later:
        print(f"  t={t}  {k}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
