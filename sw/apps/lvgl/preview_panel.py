#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render the RGB565 control-panel trace and save a looping animated PNG."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from PIL import Image

WIDTH, HEIGHT = 640, 480


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="animated .png destination")
    parser.add_argument("--exe", type=Path, default=Path("build/lvgl/sw/lvgl_demo_vg16"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        prefix = Path(folder) / "panel"
        # 30 snapshots at 264 ms spacing, spanning 7.92 s of the eight-second trace.
        proc = subprocess.run([str(args.exe.resolve()), "panel", "640", "480", "240",
                               str(prefix), "8"], capture_output=True, text=True)
        if proc.returncode or "[Error]" in proc.stdout + proc.stderr:
            raise SystemExit("Panel render failed:\n" + (proc.stdout + proc.stderr)[-3000:])

        frames = []
        for frame in range(8, 241, 8):
            raw = (prefix.parent / f"panel_{frame:04}.raw").read_bytes()
            if len(raw) != WIDTH * HEIGHT * 2:
                raise ValueError(f"incomplete RGB565 frame {frame}")
            frames.append(Image.frombytes("RGB", (WIDTH, HEIGHT), raw, "raw", "BGR;16"))
        frames[0].save(args.output, format="PNG", save_all=True, append_images=frames[1:],
                       duration=[264] * 29 + [344], loop=0)
    print(args.output)


if __name__ == "__main__":
    main()
