#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Refresh the Software Guide API and complete example appendices."""

import argparse
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_drv_api

GUIDE = HERE / "Software-Guide.md"
DEFINITION = re.compile(
    r"^(?:[A-Za-z_]\w*\s*\*?\s+|[A-Za-z_]\w*\s*\*\s*)"
    r"(vg_lite_\w+)\s*\([^;{}]*\)\s*\{",
    re.M,
)
GROUPS = (
    ("Context, submission, discovery and memory-port controls", "drv_core.c"),
    ("Surfaces and CPU data transfer", "drv_buffer.c"),
    ("Rectangle and image draws, clipping, blend and filters", "drv_draw.c"),
    ("Matrix operations", "drv_matrix.c"),
    ("Pixel matrices, transform and gamma", "drv_color.c"),
    ("Path objects, fill and stroke", "drv_path.c"),
    ("Gradient preparation and drawing", "drv_grad.c"),
    ("Mask-layer operations", "drv_mask.c"),
    ("Image-pattern drawing", "drv_pattern.c"),
)
EXAMPLES = (
    ("VG-Lite clear and translated blit", "vg_lite_demo.c"),
    ("Direct rectangle command on the host model", "raw_clear_model.c"),
    ("Linux device information query", "linux_info.c"),
)


def clean_note_lines():
    notes = {}
    for line in (HERE / "api-notes.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        name, note = (part.strip() for part in line.split("|", 1))
        if name in notes:
            raise SystemExit(f"Duplicate API note for {name}")
        notes[name] = note
    return notes


def declarations(names, all_declarations):
    result = []
    for name in names:
        returns, arguments = all_declarations[name]
        start = f"{returns} {name}("
        signature = f"{start}{arguments});"
        if len(signature) > 82:
            arguments = ",\n    ".join(item.strip() for item in arguments.split(","))
            signature = f"{start}\n    {arguments});"
        result.append(signature)
    return "\n".join(result)


def generate_api():
    all_declarations = gen_drv_api.declarations()
    wrappers = ROOT / "sw/driver/vg_lite/drv_api.h"
    wrapped = set(re.findall(r"^#define (vg_lite_\w+) drv__\1$", wrappers.read_text(), re.M))
    notes = clean_note_lines()
    if wrapped != set(notes):
        raise SystemExit(f"API note mismatch. Missing: {sorted(wrapped - notes.keys())}. Unexpected: {sorted(notes.keys() - wrapped)}")
    result = [
        f"The headers declare {len(all_declarations)} entry points. "
        f"{len(wrapped)} have driver definitions and generated locking wrappers. "
        f"{len(all_declarations) - len(wrapped)} are generated stubs.",
        "",
    ]
    seen = set()
    for i, (title, file_name) in enumerate(GROUPS, 1):
        path = ROOT / "sw/driver/vg_lite" / file_name
        names = set(DEFINITION.findall(gen_drv_api.strip_comments(path.read_text()))) & wrapped
        if not names or seen & names:
            raise SystemExit(f"Missing or duplicate API grouping in {file_name}")
        seen |= names
        names = [name for name in notes if name in names]
        result.extend([f"## A.{i} {title}", ""])
        for name in names:
            result.extend([
                f"### {name}", "",
                "```c", declarations([name], all_declarations), "```", "",
                notes[name], "",
            ])
        result.extend([f"[Definitions in {file_name}](../../../sw/driver/vg_lite/{file_name})", ""])
    if seen != wrapped:
        raise SystemExit(f"No body found for {sorted(wrapped - seen)}")
    stubs = sorted(all_declarations.keys() - wrapped)
    if not all(all_declarations[name][0] == "vg_lite_error_t" for name in stubs):
        raise SystemExit("The stub return convention changed. Review the documentation.")
    result.extend([
        "## A.10 Declared but unsupported APIs", "",
        "Each entry in this group returns `VG_LITE_NOT_SUPPORT`. "
        "The generated stub ignores its inputs and performs no device operation.",
        "",
        "```c", declarations(stubs, all_declarations), "```", "",
        "[Stub implementation rule](../../../scripts/gen_vglite_stubs.py)", "",
    ])
    return "\n".join(result)


def generate_examples():
    result = ["## B.1 Source listings", ""]
    for i, (title, name) in enumerate(EXAMPLES, 1):
        source = (HERE / "examples" / name).read_text().rstrip()
        result.extend([
            f"### B.1.{i} {title}", "",
            f"[Editable C source](examples/{name})", "",
            "```c", source, "```", "",
        ])
    return "\n".join(result)


def replace_span(text, key, body):
    start, end = f"<!-- BEGIN {key} -->", f"<!-- END {key} -->"
    before, after_start = text.split(start, 1)
    _, after = after_start.split(end, 1)
    return f"{before}{start}\n\n{body.rstrip()}\n\n{end}{after}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    original = GUIDE.read_text()
    result = replace_span(original, "API REFERENCE", generate_api())
    result = replace_span(result, "EXAMPLE SOURCES", generate_examples())
    if args.check:
        if result != original:
            raise SystemExit(f"Generated sections are stale: {GUIDE}")
    elif result != original:
        GUIDE.write_text(result)


if __name__ == "__main__":
    main()
