#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render the pinned G2D manuals using Pandoc and WeasyPrint."""

import argparse
import html
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
import re
import string
import subprocess
from urllib.parse import quote, unquote, urlsplit
from zoneinfo import ZoneInfo

from weasyprint import HTML

EDITION = Path(__file__).resolve().parents[1]
ROOT = EDITION.parents[1]
MANUALS = {
    "user": "user_guide/User-Guide.md",
    "integration": "integration_guide/Integration-Guide.md",
    "software": "software_guide/Software-Guide.md",
}
HEADING = re.compile(r'<h([1-6]) id="([^"]+)">(.*?)</h\1>', re.S)
FIGURE = re.compile(
    r'<p>(<img\b[^>]+>)</p>\s*<p><em>(Figure ([0-9]+)\..*?)</em></p>', re.S
)
TABLE = re.compile(r'<p><em>(Table ([0-9]+)\..*?)</em></p>\s*(?=<table\b)', re.S)
HREF = re.compile(r'<a href="([^"]+)"([^>]*)>(.*?)</a>', re.S)
IMG_SRC = re.compile(r'<img\b[^>]*\bsrc="([^"]+)"[^>]*>')
TABLE_WIDTHS = {
    ("Top", "Interface", "Verified source-level constraints"): (22, 27, 51),
    ("Identifier and type", "Default", "Contract and dependencies"): (27, 12, 61),
    ("Wrapper", "Parameter and type", "Default", "Interface impact and limits"): (19, 25, 11, 45),
    ("FEATURES bit", "HWCFG bit", "Function gated by the build"): (16, 15, 69),
    ("Port", "Direction", "Range¹", "Function"): (29, 12, 18, 41),
    ("Word", "Byte offset", "Reset readback", "Description"): (27, 13, 16, 44),
    ("Word", "Word index", "Reset readback", "Description"): (27, 13, 16, 44),
    ("Word", "Field", "Bits", "Access", "Field reset²", "Description"): (19, 15, 9, 9, 10, 38),
    ("Use and instance beneath u_core", "Arrays", "Width × depth per array", "Total bits", "Write lanes"): (41, 8, 24, 12, 15),
    ("Function", "Instance", "Arrays", "Width × depth each", "Total bits"): (26, 42, 7, 15, 10),
    ("Standard-cell corner", "Core setup slack (ns)", "Reported core fmax (MHz)",
     "All-path fmax (MHz)", "Worst hold slack (ns)", "Reset recovery slack (ns)"): (23, 15, 16, 16, 15, 15),
}


def pandoc(path, output_format):
    return subprocess.check_output(
        ["pandoc", "-f", "markdown-implicit_figures", "-t", output_format, "--wrap=none", str(path)],
        text=True,
    )


def metadata(path):
    result = {}
    tree = json.loads(pandoc(path, "json"))
    for key in ("title", "subtitle", "document-id", "audience"):
        entry = tree["meta"].get(key)
        if entry is None:
            raise ValueError(f"{path.name}: missing Markdown metadata {key}")
        if entry["t"] == "MetaString":
            result[key.replace("-", "_")] = entry["c"]
        else:
            value = []
            for token in entry["c"]:
                value.append(" " if token["t"] in {"Space", "SoftBreak"} else token["c"])
            result[key.replace("-", "_")] = "".join(value)
    return result


def numbered_items(body):
    figures, tables = [], []

    def figure(match):
        picture, caption, number = match.groups()
        anchor = f"figure-{number}"
        figures.append((anchor, caption))
        return f'<figure id="{anchor}">{picture}<figcaption>{caption}</figcaption></figure>'

    def table(match):
        caption, number = match.groups()
        anchor = f"table-{number}"
        tables.append((anchor, caption))
        return f'<p class="table-caption" id="{anchor}">{caption}</p>\n'

    def table_layout(match):
        data = match[1]
        headings = tuple(re.findall(r"<th(?:\s[^>]*)?>(.*?)</th>", data, re.S))
        widths = TABLE_WIDTHS.get(headings)
        if widths is None:
            return match[0]
        groups = "".join(f'<col style="width: {width}%">' for width in widths)
        data = re.sub(r"^\s*<colgroup>.*?</colgroup>", "", data, flags=re.S)
        return f"<table><colgroup>{groups}</colgroup>{data}</table>"

    body = re.sub(r"<table>(.*?)</table>", table_layout, body, flags=re.S)
    body = FIGURE.sub(figure, body)
    body = TABLE.sub(table, body)
    for kind, items in (("figure", figures), ("table", tables)):
        expected = [f"{kind}-{n}" for n in range(1, len(items) + 1)]
        if [key for key, _ in items] != expected:
            raise ValueError(f"{kind.title()} captions must be numbered consecutively in reading order")
    if len(IMG_SRC.findall(body)) != len(figures):
        raise ValueError("Each image must have an italic Figure N. caption immediately below it")
    return body, figures, tables


def resolve_links(body, source, baseline, tracked):
    def refer(match):
        address, attrs, label = match.groups()
        parts = urlsplit(html.unescape(address))
        if parts.scheme or parts.netloc or not parts.path:
            return match[0]
        target = (source.parent / unquote(parts.path)).resolve()
        if not target.exists() or not target.is_relative_to(ROOT):
            raise ValueError(f"{source.name}: missing or external local link {address}")
        path = target.relative_to(ROOT).as_posix()
        if path not in tracked and not any(p.startswith(path + "/") for p in tracked):
            # Companion files are delivered with the source. Avoid baked-in filesystem URLs in the PDF.
            return f'<span title="{html.escape(path, quote=True)}">{label}</span>'
        kind = "tree" if target.is_dir() else "blob"
        anchor = f"#{parts.fragment}" if parts.fragment else ""
        url = f'{baseline["web_repository"]}/{kind}/{baseline["commit"]}/{quote(path)}{anchor}'
        return f'<a href="{html.escape(url, quote=True)}"{attrs}>{label}</a>'

    def image(match):
        tag = match[0]
        address = match[1]
        path = (source.parent / unquote(html.unescape(address))).resolve()
        if not path.is_file() or not path.is_relative_to(ROOT):
            raise ValueError(f"{source.name}: missing or external image {address}")
        return tag.replace(f'src="{address}"', f'src="{path.as_uri()}"')

    return IMG_SRC.sub(image, HREF.sub(refer, body))


def index(items):
    return "<ul>" + "".join(
        f'<li class="{kind}"><a href="#{anchor}">{label}</a></li>'
        for kind, anchor, label in items
    ) + "</ul>"


def display_date(value):
    return f"{value.day} {value.strftime('%B %Y')}"


def generate(source, baseline, tracked, out, updated):
    values = {**baseline, **metadata(source)}
    values["status"] = values["documentation_status"]
    values["revision"] = values["documentation_revision"]
    values["short_commit"] = values["commit"][:7]
    values["created"] = display_date(date.fromisoformat(values["creation_date"]))
    values["updated"] = display_date(updated)
    commit_time = datetime.fromisoformat(values["commit_timestamp"]).astimezone(
        ZoneInfo(values["timezone"])
    )
    values["commit_date"] = f"{display_date(commit_time)} · {commit_time:%H:%M:%S %z}"
    values["commit_url"] = f'{values["web_repository"]}/commit/{values["commit"]}'

    body, figures, tables = numbered_items(pandoc(source, "html5"))
    body = resolve_links(body, source, values, tracked)
    headings = [
        ("sub" if level == "2" else "", anchor, title)
        for level, anchor, title in HEADING.findall(body)
        if level == "1" or (level == "2" and re.match(r"[0-9]+\.[0-9]+ ", title))
    ]
    safe = {key: html.escape(str(value), quote=True) for key, value in values.items()}
    stylesheet = string.Template((EDITION / "templates/print.css").read_text()).substitute(safe)
    visual_lists = (
        "<h1>List of figures</h1>" + index([("", *item) for item in figures])
        + "<h1>List of tables</h1>" + index([("", *item) for item in tables])
    )
    template = string.Template((EDITION / "templates/manual.html").read_text())
    page = template.substitute(
        safe,
        body=body,
        contents=index(headings),
        visual_lists=visual_lists,
        stylesheet=stylesheet,
    )
    pdf = out / f"G2D-{source.stem}.pdf"
    rendered = HTML(string=page, base_url=source.parent.as_uri()).render()
    print(f"{pdf.name}: {len(rendered.pages)} pages, {len(figures)} figures, {len(tables)} listed tables")
    rendered.write_pdf(pdf, pdf_tags=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual", choices=MANUALS)
    parser.add_argument("--out", type=Path, default=EDITION / "release")
    args = parser.parse_args()
    baseline = json.loads((EDITION / "shared/baseline.json").read_text())
    commit = baseline["commit"]
    paths = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", "-z", commit], cwd=ROOT)
    tracked = set(paths.decode().split("\x00"))
    zone = ZoneInfo(baseline["timezone"])
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    now = datetime.now(zone) if epoch is None else datetime.fromtimestamp(int(epoch), timezone.utc).astimezone(zone)
    args.out.mkdir(parents=True, exist_ok=True)
    selected = [MANUALS[args.manual]] if args.manual else MANUALS.values()
    for path in selected:
        generate(EDITION / path, baseline, tracked, args.out, now.date())


if __name__ == "__main__":
    main()
