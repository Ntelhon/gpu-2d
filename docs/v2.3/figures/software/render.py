#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Editable layout source for the static, printable Software Guide SVGs."""

import argparse
from html import escape
from pathlib import Path

PAPER = "#ffffff"
INK = "#132d3d"
MUTED = "#486474"
RULE = "#a6bccc"
ACCENT = "#137181"
TINT = "#eaf4f7"


class Figure:
    def __init__(self, name, description, height):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}" width="840" height="{height}" role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(name)}</title>',
            f'<desc id="description">{escape(description)}</desc>',
            '<defs>',
            *(
                f'<marker id="{code}" markerWidth="8" markerHeight="7" refX="7" refY="3.5" orient="auto">'
                f'<path d="M0,0 L7,3.5 L0,7 Z" fill="{color}"/></marker>'
                for code, color in (("arrow", MUTED), ("highlight", ACCENT))
            ),
            '</defs>',
            f'<rect x="0" y="0" width="840" height="{height}" fill="{PAPER}"/>',
        ]

    def rect(self, x, y, width, height, *, fill=PAPER, stroke=RULE, radius=6):
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
        )

    def text(self, x, y, content, *, size=16, start=False, bold=False, muted=False, mono=False):
        self.parts.append(
            f'<text x="{x}" y="{y}" text-anchor="{"start" if start else "middle"}" '
            f'font-family="DejaVu {"Sans Mono" if mono else "Sans"}" font-size="{size}" '
            f'font-weight="{"600" if bold else "400"}" fill="{MUTED if muted else INK}">{escape(content)}</text>'
        )

    def line(self, points, *, arrow=True, accent=False, dashed=False):
        # Use an orthogonal SVG path. Hand-authored Q pairs form rounded elbows.
        end = f' marker-end="url(#{"highlight" if accent else "arrow"})"' if arrow else ""
        dash = ' stroke-dasharray="5 5"' if dashed else ""
        self.parts.append(
            f'<path d="{points}" fill="none" stroke="{ACCENT if accent else MUTED}" '
            f'stroke-width="1.65"{end}{dash}/>'
        )

    def label(self, x, y, content, width):
        self.rect(x - width / 2, y - 15, width, 19, fill=PAPER, stroke=PAPER, radius=0)
        self.text(x, y, content, size=14, muted=True)

    def node(self, x, y, width, height, title, detail=None, *, focal=False, technical=False):
        self.rect(x, y, width, height, fill=TINT if focal else PAPER, stroke=ACCENT if focal else RULE)
        self.text(x + width / 2, y + (height / 2 + 5 if detail is None else 22), title, bold=True)
        if detail:
            self.text(x + width / 2, y + 44, detail, size=13, muted=True, mono=technical)

    def svg(self):
        return "\n".join(self.parts + ["</svg>", ""])


def stack():
    f = Figure("Software stack", "From application and public API through one link-selected device HAL.", 460)
    for top in (64, 128):
        f.line(f"M420,{top} V{top + 18}")
    f.line("M420,192 V210", accent=True)
    f.line("M386,258 V266 Q386,274 378,274 H124 Q116,274 116,282 V300")
    f.line("M407,258 V277 Q407,285 399,285 H323 Q315,285 315,293 V300")
    f.line("M433,258 V277 Q433,285 441,285 H507 Q515,285 515,293 V300")
    f.line("M454,258 V266 Q454,274 462,274 H708 Q716,274 716,282 V300")
    f.line("M515,356 V404")
    f.line("M716,356 V371 Q716,379 708,379 H571 Q563,379 563,387 V404")
    f.node(245, 18, 350, 46, "Application or LVGL")
    f.node(245, 82, 350, 46, "Public VG-Lite API · G2D extensions")
    f.node(245, 146, 350, 46, "C driver and geometry helpers")
    f.node(245, 210, 350, 48, "HAL contract · one device backend", focal=True)
    f.node(24, 300, 184, 56, "Model HAL", "C++ reference model")
    f.node(223, 300, 184, 56, "Live RTL HAL", "Verilated GPU")
    f.node(423, 300, 184, 56, "Bare-metal HAL", "Volatile MMIO and pool")
    f.node(624, 300, 184, 56, "Linux HAL", "/dev/g2d + kernel", technical=True)
    f.node(439, 404, 176, 42, "Physical GPU")
    f.text(23, 438, "FreeRTOS adds locks and waits over a backend.", start=True, size=14, muted=True)
    return f


def command_sequence():
    f = Figure("VG-Lite command submission", "Logical completion sequence. Vertical spacing is not a cycle scale.", 589)
    actors = (("Application", 102), ("Driver and HAL", 310), ("G2D", 520), ("GPU-visible RAM", 727))
    for title, x in actors:
        f.line(f"M{x},53 V576", arrow=False, dashed=True)
        f.node(x - 89, 12, 178, 41, title)
    messages = (
        (102, 310, 94, "Draw call", False, False, 90),
        (310, 727, 137, "Write draw commands", False, False, 185),
        (102, 310, 180, "Finish", False, False, 132),
        (310, 727, 223, "Clean commands and scratch", False, False, 239),
        (310, 520, 266, "CMD_ADDR then CMD_KICK", True, False, 208),
        (520, 727, 309, "Fetch and execute", False, False, 144),
        (520, 727, 352, "Target writes", False, False, 116),
        (727, 520, 395, "Write responses", False, True, 140),
        (310, 520, 438, "Read FENCE_SEQ", False, False, 144),
        (520, 310, 481, "Completed sequence", True, True, 174),
        (310, 727, 524, "Invalidate tracked target ranges", False, False, 251),
        (310, 102, 565, "Finish returns", False, True, 130),
    )
    for sender, receiver, y, label, accent, dashed, width in messages:
        f.line(f"M{sender},{y} H{receiver}", accent=accent, dashed=dashed)
        f.label((sender + receiver) / 2, y - 8, label, width)
    return f


def linux_pool():
    f = Figure("Linux buffer address translation", "An allocation's offset ties CPU virtual and device DMA address views to a single coherent pool.", 270)
    f.line("M420,86 V115", accent=True)
    f.line("M289,150 H198 Q190,150 190,158 V191")
    f.line("M551,150 H642 Q650,150 650,158 V191")
    f.node(275, 22, 290, 64, "G2D_IOC_ALLOC", "returns a pool-relative offset", technical=True)
    f.node(289, 115, 262, 64, "One coherent DMA pool", "length = pool_size", focal=True)
    f.node(22, 191, 336, 64, "CPU virtual address", "mmap base + offset", technical=True)
    f.node(482, 191, 336, 64, "GPU low address", "pool_gpu + offset", technical=True)
    return f


def linux_interrupt():
    f = Figure("Linux interrupt completion path", "The GPU signals the kernel, which acknowledges the enabled status and wakes an ioctl waiter.", 412)
    actors = (("VG-Lite driver", 112), ("Linux HAL", 319), ("Kernel driver", 525), ("Physical GPU", 732))
    for title, x in actors:
        f.line(f"M{x},53 V396", arrow=False, dashed=True)
        f.node(x - 81, 12, 162, 41, title)
    messages = (
        (112, 319, 91, "HAL wait", False, False, 82),
        (319, 525, 134, "G2D_IOC_WAIT", False, False, 128),
        (732, 525, 177, "IRQ asserted", True, False, 106),
        (525, 732, 220, "Acknowledge IRQ_STATUS", False, False, 190),
        (525, 319, 263, "Updated IRQ count", False, True, 162),
        (319, 112, 306, "Wait returns", False, True, 112),
        (112, 319, 363, "Read FENCE_SEQ", False, False, 150),
    )
    for sender, receiver, y, label, accent, dashed, width in messages:
        f.line(f"M{sender},{y} H{receiver}", accent=accent, dashed=dashed)
        f.label((sender + receiver) / 2, y - 8, label, width)
    return f


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    for name, draw in (
        ("software-stack", stack),
        ("draw-sequence", command_sequence),
        ("linux-pool", linux_pool),
        ("linux-interrupt", linux_interrupt),
    ):
        expected = draw().svg()
        out = here / f"{name}.svg"
        if args.check:
            if not out.is_file() or out.read_text() != expected:
                raise SystemExit(f"Stale or missing software figure: {out}")
        else:
            out.write_text(expected)


if __name__ == "__main__":
    main()
