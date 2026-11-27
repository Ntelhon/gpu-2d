#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Animated preview of the G2D feature showcase (docs/SHOWCASE.md) for the README: every page rendered by the host
build on the golden model (`make lvgl`, lvgl_demo_vg16 showcase), RGB565 frames converted to RGB without loss and
written as one looping animated PNG (the frames are exactly the pixels the GPU produces).

  showcase_preview.py [--out docs/img/showcase.png] [--frames 90] [--every 12] [--ms 400]

Per page: FRAMES frames of simulated time (33 ms each), every EVERY-th kept, shown MS milliseconds each.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
W, H, PAGES = 640, 480, 5


def rgb565(path: Path) -> Image.Image:
    a = np.fromfile(path, dtype="<u2").reshape(H, W).astype(np.uint32)
    r, g, b = (a >> 11) & 31, (a >> 5) & 63, a & 31
    rgb = np.dstack([r * 255 // 31, g * 255 // 63, b * 255 // 31]).astype(np.uint8)
    return Image.fromarray(rgb)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "docs/img/showcase.png")
    ap.add_argument("--exe", type=Path, default=ROOT / "build/lvgl/sw/lvgl_demo_vg16")
    ap.add_argument("--frames", type=int, default=90)
    ap.add_argument("--every", type=int, default=12)
    ap.add_argument("--ms", type=int, default=400)
    a = ap.parse_args(argv)
    if not a.exe.exists():
        sys.exit(f"showcase_preview: {a.exe} missing (make lvgl)")
    images = []
    with tempfile.TemporaryDirectory() as tmp:
        for page in range(PAGES):
            prefix = Path(tmp) / f"p{page}"
            subprocess.run([str(a.exe), "showcase", str(W), str(H), str(a.frames), str(prefix), str(a.every)],
                           env=dict(os.environ, G2D_SHOWCASE_PAGE=str(page)), check=True,
                           stdout=subprocess.DEVNULL)
            frames = sorted(Path(tmp).glob(f"p{page}_*.raw"))
            if not frames:
                sys.exit(f"showcase_preview: page {page} wrote no frames")
            images += [rgb565(f) for f in frames]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(a.out, save_all=True, append_images=images[1:], duration=a.ms, loop=0, optimize=True,
                   format="PNG")
    print(f"showcase_preview: {a.out} ({len(images)} frames, {a.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
