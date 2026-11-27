#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check page furniture, outlines and text geometry, then create visual review sheets."""

import argparse
from pathlib import Path

import fitz
from PIL import Image, ImageDraw


def check(document, path):
    if not document.get_toc():
        raise ValueError(f"{path.name}: missing PDF outline")
    for number, page in enumerate(document, 1):
        text = page.get_text()
        if "G2D GPU IP / TECHNICAL DOCUMENTATION" not in text or f"{number} / {len(document)}" not in text:
            raise ValueError(f"{path.name}, page {number}: missing header or page numbering")
        if len(text.strip()) < 170:
            raise ValueError(f"{path.name}, page {number}: nearly empty page")
        for x0, y0, x1, y1, snippet, *_ in page.get_text("blocks"):
            if x0 < 4 or y0 < 4 or x1 > page.rect.width - 4 or y1 > page.rect.height - 4:
                raise ValueError(f"{path.name}, page {number}: text outside margins near {snippet[:40]!r}")


def make_sheets(document, path, destination):
    columns, rows = 4, 4
    cell_width, cell_height = 223, 331
    group_size = columns * rows
    for start in range(0, len(document), group_size):
        sheet = Image.new("RGB", (columns * cell_width, rows * cell_height), "#dce7ec")
        labels = ImageDraw.Draw(sheet)
        for slot, page in enumerate(document[start : start + group_size]):
            pix = page.get_pixmap(matrix=fitz.Matrix(0.35, 0.35), alpha=False)
            thumb = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            x = slot % columns * cell_width + 7
            y = slot // columns * cell_height + 6
            sheet.paste(thumb, (x, y))
            labels.text((x, y + pix.height + 5), f"Page {start + slot + 1}", fill="#132d3d")
        sheet.save(destination / f"{path.stem}-{start + 1:02d}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("--contact-sheets", type=Path)
    args = parser.parse_args()
    pdfs = sorted(args.release.glob("G2D-*-Guide.pdf"))
    if len(pdfs) != 3:
        raise ValueError("Expected exactly three G2D guide PDFs")
    if args.contact_sheets:
        args.contact_sheets.mkdir(parents=True, exist_ok=True)
    for path in pdfs:
        with fitz.open(path) as document:
            check(document, path)
            if args.contact_sheets:
                make_sheets(document, path, args.contact_sheets)
            print(f"{path.name}: {len(document)} pages checked")


if __name__ == "__main__":
    main()
