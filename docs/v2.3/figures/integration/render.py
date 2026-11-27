#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate the Integration Guide's static, editable SVG figures."""

from html import escape
from pathlib import Path

DEST = Path(__file__).resolve().parent
PAPER = "#fff"
INK = "#132d3d"
MUTED = "#486474"
RULE = "#a6bccc"
ACCENT = "#137181"
TINT = "#eaf4f7"


class Figure:
    def __init__(self, name, title, doc, width, height):
        self.name = name
        self.frame = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="{name}-title {name}-description">
<title id="{name}-title">{escape(title)}</title>
<desc id="{name}-description">{escape(doc)}</desc>
<defs>
  <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
    <path d="M0 0 L8 4 L0 8 Z" fill="{MUTED}"/>
  </marker>
</defs>
<rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>'''
        self.items = []

    def line(self, path, arrow=True, dashed=False):
        end = ' marker-end="url(#arrow)"' if arrow else ""
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        self.items.append(f'<path d="{path}" fill="none" stroke="{MUTED}" stroke-width="1.6"{end}{dash}/>')

    def text(self, x, y, value, *, size=14, align="middle", bold=False, mono=False, color=INK):
        family = "DejaVu Sans Mono, monospace" if mono else "DejaVu Sans, sans-serif"
        weight = 700 if bold else 400
        self.items.append(
            f'<text x="{x}" y="{y}" text-anchor="{align}" font-family="{family}"'
            f' font-size="{size}" font-weight="{weight}" fill="{color}">{escape(value)}</text>'
        )

    def rect(self, x, y, w, h, fill, border, *, dash=False, radius=6):
        dashed = ' stroke-dasharray="6 4"' if dash else ""
        self.items.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}"'
            f' fill="{fill}" stroke="{border}" stroke-width="1.2"{dashed}/>'
        )

    def box(self, x, y, w, h, title, details=(), *, focus=False, thin=False):
        self.rect(x, y, w, h, TINT if focus else PAPER, ACCENT if focus else RULE, dash=thin)
        self.text(x + w / 2, y + (h / 2 + 5 if not details else 26), title, bold=True)
        for i, value in enumerate(details):
            self.text(x + w / 2, y + 47 + 18 * i, value, size=12, color=MUTED)

    def write(self):
        (DEST / f"{self.name}.svg").write_text(self.frame + "\n" + "\n".join(self.items) + "\n</svg>\n")


def options():
    f = Figure("options", "Integration parameter dependencies",
               "Four parameter groups each influence the interface or function at the right.", 748, 362)
    lines = [
        ("Memory bus widths", "DATA_W, ADDR_W, ID_W", "AXI4 master pin shape", "Beat bytes, address aperture, IDs"),
        ("Per-port crossings", "CFG_ASYNC, MEM_ASYNC", "Clocked interface boundaries", "CDC depths, pointer synchronization"),
        ("Optional graphics", "FEATURES[5:0]", "Capabilities and draw validation", "HWCFG[31:26] reports the mask"),
        ("Interrupt configuration", "IRQ_PULSE, IRQ_ACTIVE_LOW", "Core-domain irq_o", "Level/pulse selection and polarity"),
    ]
    for i, (name, names, effect, outputs) in enumerate(lines):
        y = 12 + i * 87
        f.line(f"M282 {y + 33} H364")
        f.box(12, y, 270, 66, name, (names,), focus=i == 1)
        f.box(364, y, 372, 66, effect, (outputs,))
    f.write()


def reset():
    f = Figure("reset", "Active-low reset distribution with both CDCs enabled",
               "One SoC reset source feeds three domain release circuits. Core staging is inside the IP.", 748, 390)
    f.rect(9, 8, 730, 178, PAPER, RULE, dash=True)
    f.rect(9, 206, 730, 175, PAPER, RULE, dash=True)
    f.text(23, 26, "SYSTEM", align="start", bold=True, size=11, color=MUTED)
    f.text(23, 226, "G2D IP", align="start", bold=True, size=11, color=MUTED)
    f.line("M374 77 V94", arrow=False)
    f.line("M132 110 V101 Q132 94 139 94 H609 Q616 94 616 101 V110", arrow=False)
    f.line("M374 94 V110")
    f.line("M132 177 V241")
    f.line("M374 177 V241")
    f.line("M616 177 V241")
    f.line("M374 304 V325")
    f.box(254, 29, 240, 48, "Shared system reset")
    for x, label, detail in [(24, "Configuration release", "Synchronize to clk_cfg_i"),
                              (266, "Core release", "Synchronize to clk_i"),
                              (508, "Memory release", "Synchronize to clk_mem_i")]:
        f.box(x, 110, 216, 67, label, (detail,))
    for x, label in [(159, "rst_cfg_ni"), (400, "rst_ni"), (645, "rst_mem_ni")]:
        f.text(x, 199, label, align="start", size=11, mono=True, color=MUTED)
    f.box(24, 241, 216, 63, "Configuration-side reset", ("Adapter and FIFO ends",))
    f.box(266, 241, 216, 63, "Core reset distribution", ("g2d_rst_sync · default 2",), focus=True)
    f.box(508, 241, 216, 63, "Memory-side reset", ("FIFO ends",))
    f.box(266, 325, 216, 44, "Core and core FIFO ends")
    f.write()


def ram():
    f = Figure("ram", "RAM replacement by file list",
               "The functional datapath interfaces are preserved across four alternate backend source choices.", 748, 322)
    f.line("M374 67 V93")
    f.line("M374 154 V184", arrow=False)
    f.line("M99 224 V192 Q99 184 107 184 H641 Q649 184 649 192 V224", arrow=False)
    for x in (99, 282, 466, 649):
        f.line(f"M{x} {192 if x in (99, 649) else 184} V224", dashed=True)
    f.box(188, 12, 372, 55, "G2D local datapath storage")
    f.box(188, 93, 372, 61, "Preserve logical RAM ports", ("g2d_ram_1r1w  /  g2d_ram_sp",), focus=True)
    f.text(374, 210, "Select one source pair", size=12, bold=True, color=MUTED)
    for x, name, details in [
        (12, "Behavioral", ("common RTL", "Simulation / inference")),
        (195, "Xilinx", ("RAM-style attributes", "Block or distributed")),
        (379, "ASIC compiler", ("Macro interface shims", "Supply target views")),
        (562, "IHP SG13G2", ("Macro tiling", "PDK SRAM views")),
    ]:
        f.box(x, 224, 174, 84, name, details, thin=True)
    f.write()


def asic_flow():
    f = Figure("asic-flow", "ASIC implementation and verification checkpoints",
               "RTL and SRAM views feed synthesis. Simulate the synthesis netlist, route, and run extracted checks.", 748, 265)
    f.line("M227 58 H270")
    f.line("M478 58 H521")
    f.line("M625 99 V146")
    f.line("M521 188 H478")
    f.line("M270 188 H227")
    for x, y, title, details, focus in [
        (19, 16, "Prepare", ("RTL + SDC + SRAM views",), False),
        (270, 16, "Synthesize", ("sv2v + LibreLane/Yosys",), True),
        (521, 16, "Verify synthesized netlist", ("Zero-delay functional GLS",), False),
        (521, 146, "Implement", ("Macro floorplan, CTS, route",), False),
        (270, 146, "Export and extract", ("GDS, netlist and parasitics",), False),
        (19, 146, "Verify routed design", ("STA, GLS and physical checks",), False),
    ]:
        f.box(x, y, 208, 83, title, details, focus=focus)
    f.text(374, 251, "Use the netlist and reports from the named run and stage.", size=12, color=MUTED)
    f.write()


def timing():
    f = Figure("p23b-timing", "p23b routed frequency estimates",
               "Recorded p23b core-path and all-path frequency estimates by corner from the 20 ns analysis.", 748, 337)
    x0, y0, y1 = 69, 251, 31
    frequency = ((45.3, 35.4), (71.5, 37.8), (104.6, 38.8))
    def y(value):
        return y0 - value * (y0 - y1) / 120
    for value in range(0, 121, 20):
        yp = y(value)
        f.line(f"M{x0} {yp} H716", arrow=False)
        f.text(x0 - 10, yp + 4, str(value), align="end", size=11, color=MUTED)
    f.text(20, 18, "MHz", align="start", bold=True, size=11, color=MUTED)
    for i, (label, values) in enumerate(zip(("Slow", "Typical", "Fast"), frequency)):
        cx = 171 + i * 213
        for offset, value, fill, border in [
            (-54, values[0], ACCENT, ACCENT), (12, values[1], PAPER, MUTED),
        ]:
            f.rect(cx + offset, y(value), 42, y0 - y(value), fill, border, radius=0)
            f.text(cx + offset + 21, y(value) - 6, f"{value:.1f}", bold=True, size=12)
        f.text(cx, 276, label, bold=True)
    f.rect(206, 303, 16, 12, ACCENT, ACCENT, radius=0)
    f.text(232, 314, "Core paths", align="start", size=12)
    f.rect(363, 303, 16, 12, PAPER, MUTED, radius=0)
    f.text(389, 314, "All paths (60% external I/O budget)", align="start", size=12)
    f.write()


if __name__ == "__main__":
    options()
    reset()
    ram()
    asic_flow()
    timing()
