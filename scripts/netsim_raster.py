#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Q-FPGA-10: run the rasterizer unit bench (dv/tests/test_raster.py) on Vivado's functional netlist of g2d_raster
(fpga/genesys2/export_raster.tcl) with Vivado's unisim primitive models, in Verilator, bit-exact against the golden
model. The same bench passes on the RTL and on the Yosys xc7 netlist (dv/tests/test_gls_x7.py).

  netsim_raster.py <g2d_raster_vivado.v> [--vivado $XILINX_VIVADO] [--timing]
  netsim_raster.py <g2d_ram_1r1w_vivado.v> --top g2d_ram_1r1w --test test_common --testcase sram_random \
      --env G2D_DEPTH=512          (a single RAM: checks the block-RAM simulation models themselves)

The netlist's top module is renamed g2d_raster_viv and wrapped in a g2d_raster that also instantiates Vivado's glbl
(the unisim models refer to glbl.GSR / glbl.GTS). Only the primitives the netlist uses are compiled. Output and logs:
build/dv/g2d_raster_viv/. Unverified (2026-11-20): whether Verilator 5.052 accepts every unisim model used here; if it
does not, the error names the model.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build/dv/netsim_raster"

def skip_stmt(s: str, i: int) -> int:
    """Index just after the Verilog statement starting at (or after whitespace / comments from) s[i]: begin ... end
    (nested), if (...) stmt [else stmt], or a simple statement up to its ';'."""
    def ws(j):
        while True:
            m = re.match(r"\s+|//[^\n]*|/\*.*?\*/", s[j:], re.S)
            if not m or not m.group(0):
                return j
            j += m.end()
    i = ws(i)
    if re.match(r"begin\b", s[i:]):
        depth, j = 0, i
        for m in re.finditer(r"\b(begin|end)\b", s[i:]):
            depth += 1 if m.group(1) == "begin" else -1
            if depth == 0:
                return i + m.end()
        raise ValueError("unbalanced begin / end")
    if re.match(r"if\b", s[i:]):
        j = s.index("(", i)
        depth = 0
        for k in range(j, len(s)):
            depth += {"(": 1, ")": -1}.get(s[k], 0)
            if depth == 0:
                break
        j = skip_stmt(s, k + 1)
        k = ws(j)
        if re.match(r"else\b", s[k:]):
            j = skip_stmt(s, k + 4)
        return j
    return s.index(";", i) + 1


def save_waves(a, kind: str) -> None:
    vcd = ROOT / "dv/tests/dump.vcd"
    if a.waves and vcd.exists():
        OUT.mkdir(parents=True, exist_ok=True)
        dst = OUT / f"{a.top}_{kind}.vcd"
        vcd.replace(dst)
        print(f"netsim_raster: waveform {dst}")


def run_rtl(a) -> int:
    """The same bench on the RTL (reference waveform for scripts/vcd_diff.py)."""
    for d in (Path(os.environ.get("G2D_MODEL_PATH", ROOT / "build/model")).resolve(), ROOT / "dv/common", ROOT / "scripts"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    os.chdir(ROOT / "dv/tests")
    import runner
    env = dict(kv.split("=", 1) for kv in a.env)
    params = {k[len("G2D_P_"):]: v for k, v in env.items() if k.startswith("G2D_P_")}
    try:
        runner.run(a.top, a.test, params=params, tag="netsim_rtl", testcase=a.testcase, extra_env=env)
    finally:
        save_waves(a, "rtl")
    print(f"netsim_raster: RTL PASS ({a.test} on the RTL of {a.top})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("netlist", type=Path, nargs="?", help="Vivado funcsim netlist (not with --rtl)")
    ap.add_argument("--vivado", default=os.environ.get("XILINX_VIVADO"), help="Vivado install dir (XILINX_VIVADO)")
    ap.add_argument("--timing", action="store_true", help="Verilator --timing instead of --no-timing")
    ap.add_argument("--top", default="g2d_raster", help="netlist top module = bench top (default g2d_raster)")
    ap.add_argument("--test", default="test_raster", help="cocotb test module in dv/tests (default test_raster)")
    ap.add_argument("--testcase", action="append", help="cocotb test case(s) (default: all of the module)")
    ap.add_argument("--env", action="append", default=[], help="KEY=VALUE for the bench (e.g. G2D_DEPTH=512)")
    ap.add_argument("--waves", action="store_true",
                    help="record a VCD: build/dv/netsim_raster/<top>_net.vcd (or _rtl.vcd with --rtl); scripts/vcd_diff.py")
    ap.add_argument("--rtl", action="store_true", help="run the same bench on the RTL instead (reference waveform)")
    a = ap.parse_args()
    if a.waves:
        os.environ["WAVES"] = "1"
        # same power-on values in both runs (netlist flip-flops and block RAMs start at 0; the RTL run otherwise starts
        # registers without reset at random values), so that vcd_diff.py compares like with like
        os.environ.setdefault("G2D_RAND_RESET", "0")
    if a.rtl:
        return run_rtl(a)
    if a.netlist is None:
        sys.exit("netsim_raster: netlist missing")
    if not a.vivado:
        sys.exit("netsim_raster: set XILINX_VIVADO (source Vivado's settings64.sh) or pass --vivado")
    src = Path(a.vivado) / "data/verilog/src"
    unisims = src / "unisims"
    if not (unisims / "RAMB36E1.v").exists() or not (src / "glbl.v").exists():
        sys.exit(f"netsim_raster: no unisim models under {src}")

    text = a.netlist.read_text()
    tops = re.findall(r"^module\s+(\w+)", text, re.M)
    defined = set(tops)
    # the bench's top: the module of that name, or (export of a rebuilt cell) the one with the rasterizer's ports
    top = a.top if a.top in defined else None
    if top is None and a.top == "g2d_raster":
        top = next((m for m in tops if re.search(rf"^module\s+{m}\b[^;]*\bcov_o\b", text, re.M | re.S)), None)
    if top is None:
        print(f"netsim_raster: no module {a.top} in the netlist. Modules and the start of their port lists:")
        for m in re.finditer(r"^module\s+(\S+)\s*\(([^;]*)\);", text, re.M | re.S):
            ports = " ".join(m.group(2).split())
            print(f"  {m.group(1)}: {ports[:300]}")
        sys.exit("netsim_raster: export the module out of context instead (fpga/genesys2/export_raster.tcl ooc)")
    # the top's port declarations (funcsim: `input [7:0]name;` after the port list)
    body = re.search(rf"^module\s+{top}\b.*?;(.*?)^endmodule", text, re.M | re.S).group(1)
    decls = re.findall(r"^\s*(input|output|inout)\s*(\[[^\]]+\])?\s*([A-Za-z_][\w$]*)\s*;", body, re.M)
    if not decls:
        sys.exit(f"netsim_raster: no port declarations found in module {top}")
    ports = ",\n".join(f"  {d} logic {w or ''} {n}".replace("  ", " ", 1) for d, w, n in decls)
    OUT.mkdir(parents=True, exist_ok=True)
    nl = OUT / f"{a.top}_vivado.v"
    nl.write_text(re.sub(rf"\b{top}\b", f"{a.top}_viv", text))

    # primitives instantiated in the netlist and not defined in it
    used = set(re.findall(r"^\s*\(\*[^*]*\*\)\s*(\w+)\s|^\s*([A-Z][A-Z0-9_]+)\s+(?:#\s*\(|\\?[\w.\[\]$]+\s*\()",
                          text, re.M))
    names = {n for pair in used for n in pair if n} - defined
    prims = sorted(p for p in names if (unisims / f"{p}.v").exists())
    missing = sorted(p for p in names if not (unisims / f"{p}.v").exists() and p.isupper())
    print(f"netsim_raster: top {top}, {len(prims)} unisim models: {' '.join(prims)}")
    if missing:
        print(f"netsim_raster: not found in unisims (ignored if not primitives): {' '.join(missing)}")

    wrap = OUT / f"{a.top}_wrap.sv"
    wrap.write_text("// GENERATED by scripts/netsim_raster.py\n"
                    f"module {a.top} (\n{ports}\n);\n  glbl glbl ();\n  {a.top}_viv u_viv (.*);\nendmodule\n")
    vlt = OUT / "netsim.vlt"
    vlt.write_text("`verilator_config\nlint_off -file \"*/build/dv/netsim_raster/*\"\n"
                   f"lint_off -file \"*/build/dv/netsim_raster/unisims/*\"\n")

    sys.path.insert(0, str(ROOT / "dv/common"))
    sys.path.insert(0, str(ROOT / "dv/tests"))
    os.chdir(ROOT / "dv/tests")
    # the bench imports the golden model (g2d_model): cocotb sets the simulator's PYTHONPATH from this process's
    # sys.path (cocotb_tools/runner.py), so the model and helper paths go there (pytest does it in conftest.py)
    model = Path(os.environ.get("G2D_MODEL_PATH", ROOT / "build/model")).resolve()
    if not list(model.glob("g2d_model*.so")):
        sys.exit(f"netsim_raster: no golden model module in {model} (make model)")
    for d in (model, ROOT / "dv/common", ROOT / "scripts"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import runner
    # Verilator does not support tri0 / tri1 nets at module ports ("Unsupported: tristate in top-level IO"), which the
    # unisim models use for default-pulled inputs (FDRE R / CE, ...); every such port is connected in the netlist,
    # so local copies declare them as plain nets. Vivado's glbl.v (drive strengths, a timed GSR pulse) is replaced by
    # a stub holding the global signals the models read at their inactive values.
    models = OUT / "unisims"
    models.mkdir(exist_ok=True)
    srcs, glbl_names = [], set()
    yosys_models = ROOT / "dv/models/xc7_cells_yosys.v"
    yosys_prims = set(re.findall(r"^module\s+(\w+)", yosys_models.read_text(), re.M))
    viv_prims = [p for p in prims if p not in yosys_prims]
    print(f"netsim_raster: Yosys models (dv/models/xc7_cells_yosys.v): {' '.join(p for p in prims if p in yosys_prims)}")
    print(f"netsim_raster: Vivado unisim models: {' '.join(viv_prims)}")
    srcs.append(yosys_models)
    for p in viv_prims:
        t = (unisims / f"{p}.v").read_text(errors="replace")
        # global set/reset: `always @(<gsr>) if (<gsr>) ... assign ... else ... deassign ...` (procedural continuous
        # assignment, unsupported by Verilator). The global signals are held inactive here, so the block never acts:
        # remove the whole always statement (parsed: if / else, nested begin ... end).
        n0 = 0
        while True:
            m = re.search(r"always\s*@\s*\(\s*[\w.]*[gG][sS][rR][\w.]*\s*\)", t)
            if not m:
                break
            e = skip_stmt(t, m.end())
            t = t[:m.start()] + t[e:]
            n0 += 1
        t, n6 = re.subn(r"^\s*deassign\s+[^;]*;", "", t, flags=re.M)
        # timing-only constructs: specify blocks and specparams (Verilator 5.052 emits a C++ member for
        # `specparam PATHPULSE$` that it never declares: "has no member named ...PATHPULSE__024")
        # (a specify block starts with `specify` as the first word of a line; the word also occurs in comments)
        t, n7 = re.subn(r"^[ \t]*specify\b.*?^[ \t]*endspecify\b", "", t, flags=re.S | re.M)
        t, n8 = re.subn(r"^[ \t]*specparam\b[^;]*;", "", t, flags=re.M)
        if n7 or n8:
            print(f"netsim_raster: {p}: {n7} specify blocks, {n8} specparam declarations removed")
        if n0 or n6:
            print(f"netsim_raster: {p}: {n0} global set/reset blocks, {n6} other deassign removed")
        t, n1 = re.subn(r"\b(tri0|tri1|triand|trior|trireg|tri|wand|wor)\b", "wire", t)
        t, n2 = re.subn(r"^\s*(pullup|pulldown)\b[^;]*;", "", t, flags=re.M)
        t, n3 = re.subn(r"\(\s*(?:supply|strong|pull|weak|highz)[01]\s*,\s*(?:supply|strong|pull|weak|highz)[01]\s*\)", "", t)
        # "is this input unconnected" tests (FDRE: `R !== 1'bz`, `CE === 1'bz`) make Verilator treat the port as
        # tristate; every port is connected here, so such a test has a constant result
        sig = r"[A-Za-z_][\w.]*(?:\[[^\]]*\])*"
        t, n4 = re.subn(rf"{sig}\s*!==\s*1'b[zZ]\b", "1'b1", t)
        t, n5 = re.subn(rf"{sig}\s*===\s*1'b[zZ]\b", "1'b0", t)
        if n1 or n2 or n3 or n4 or n5:
            print(f"netsim_raster: {p}: {n1} tri/wand/wor nets, {n2} pullup/pulldown, {n3} drive strengths, "
                  f"{n4 + n5} 'unconnected' tests replaced")
        (models / f"{p}.v").write_text(t)
        before = (unisims / f"{p}.v").read_text(errors="replace").count("\n")
        if t.count("\n") < before // 2:
            sys.exit(f"netsim_raster: the clean-up removed more than half of {p}.v ({before} -> {t.count(chr(10))} "
                     f"lines): a pattern matched too much; copy kept in {models / (p + '.v')} for inspection")
        glbl_names |= set(re.findall(r"\bglbl\.(\w+)", t))
        (models / f"{p}.v").write_text(t)
        srcs.append(models / f"{p}.v")
    ones = {"GWE", "PLL_LOCKG", "PROGB_GLBL", "p_up_tmp"}
    glbl = OUT / "glbl_stub.v"
    glbl.write_text("// GENERATED by scripts/netsim_raster.py: global signals of the unisim models, inactive\nmodule glbl;\n" +
                    "".join(f"  wire {n} = 1'b{1 if n in ones else 0};\n" for n in sorted(glbl_names)) + "endmodule\n")
    print(f"netsim_raster: glbl stub signals: {' '.join(sorted(glbl_names))}")
    sources = [wrap, nl] + srcs + [glbl]
    env = dict(kv.split("=", 1) for kv in a.env)
    try:
        runner.run(a.top, a.test, params={}, tag="viv", testcase=a.testcase, sources=sources, with_sva=False,
                   extra_env=env, extra_build_args=["--timing" if a.timing else "--no-timing", "-Wno-fatal", str(vlt)])
    finally:
        save_waves(a, "net")
    print(f"netsim_raster: PASS ({a.test} bit-exact on Vivado's netlist of {a.top})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
