# G2D v2.3 documentation sources and build

The three manuals describe the design at the immutable commit recorded in [baseline.json](shared/baseline.json). In the public repository that is the release's snapshot commit; short commit IDs in the review records (`c1934e1`, `652c8f1`, `89530f3`, ...) belong to the private development history (docs/PROJECT_RULES.md "Public release"). `scripts/repin_docs.py` moves the pinned links and the baseline to another repository or commit. The hardware register version, command format, vendored API version and documentation edition have independent identifiers.

| Manual | Editable source | PDF |
|---|---|---|
| GPU IP User Guide | [Markdown](user_guide/User-Guide.md) | [PDF](release/G2D-User-Guide.pdf) |
| GPU IP Integration Guide | [Markdown](integration_guide/Integration-Guide.md) | [PDF](release/G2D-Integration-Guide.pdf) |
| GPU IP Software Guide | [Markdown](software_guide/Software-Guide.md) | [PDF](release/G2D-Software-Guide.pdf) |

The accompanying engineering records document technical evidence, discrepancies and validation. The earlier documentation directories remain available for historical and specialist reference.

## Rebuild the PDFs

The renderer requires Python 3.11 or newer, Pandoc, WeasyPrint, Pango and the DejaVu Sans and DejaVu Sans Mono fonts. The documented render uses Pandoc 3.1.11.1 and WeasyPrint 70.0. Start at the GPU repository root.

```sh
python3 -m venv /tmp/g2d-doc-render
. /tmp/g2d-doc-render/bin/activate
python -m pip install -r docs/v2.3/tools/requirements.txt
XDG_CACHE_HOME=/tmp/g2d-doc-cache python docs/v2.3/tools/build_manuals.py
```

Use `--manual user`, `--manual integration` or `--manual software` to rebuild one guide. Use `--out` to select a different output directory. The renderer uses the current date in the edition time zone. Build systems can set `SOURCE_DATE_EPOCH` to the original publication build time to reproduce the printed update date. Commit-pinned source links are generated from repository-relative Markdown links.

## Edit text and figures

Keep numbered level-one and level-two headings in each manual. Put an italic `Figure N.` caption immediately below each standalone Markdown image and an italic `Table N.` caption immediately above each table. The renderer builds the navigation, lists of figures and tables, cover and revision page from the shared template and front matter. Keep figure and table numbering consecutive within each document. Hardware and API appendices derived mechanically from implementation have check or regeneration instructions with their source scripts.

The diagrams use the light print treatment from the requested [Diagram Design skill at its audited commit](https://github.com/cathrynlavery/diagram-design/tree/b228c5d77794a84150fca41b22940bb316b1398d/skills/diagram-design) and the G2D palette. Use ink `#132d3d` for labels, muted `#486474` for connections, paper `#ffffff`, and restrained teal `#137181` with `#eaf4f7` for emphasis. Identify roles through labels and line treatment as well as color. Prefer orthogonal connections and separate diagrams for views that would otherwise need text below readable print size.

The shared system diagram's editable source is self-contained HTML containing the SVG. Export it offline using the pinned Diagram Design checkout.

```sh
git clone https://github.com/cathrynlavery/diagram-design /tmp/g2d-diagram-design
git -C /tmp/g2d-diagram-design checkout --detach b228c5d77794a84150fca41b22940bb316b1398d
skill=/tmp/g2d-diagram-design/skills/diagram-design
figure=docs/v2.3/figures/shared/soc-context
python "$skill/scripts/self_check.py" "$figure.html"
python "$skill/scripts/verify_geometry.py" "$figure.html"
python "$skill/scripts/export_svg.py" "$figure.html" "$figure.svg" --system-fonts
```

The remaining diagrams retain editable vector artwork or a generator source alongside each SVG. Use the figure source or its generator when editing. Keep source labels and generated artwork in sync.

## Check the rendered output

The optional checker uses PyMuPDF and Pillow. It checks internal outlines, page furniture and gross text overflow and creates contact sheets for visual review.

```sh
python -m pip install PyMuPDF Pillow
python docs/v2.3/tools/check_pdfs.py docs/v2.3/release --contact-sheets /tmp/g2d-review-sheets
```

Check source links, pin and register tables, example build/run evidence, figure legibility at full size, and reading order in addition to the automated PDF check.

## Rebuild implementation-derived references

Run these commands from the repository root with the project's Python dependencies available.

```sh
python docs/v2.3/scripts/hardware_reference.py --check
python docs/v2.3/software_guide/generate_reference.py --check
python docs/v2.3/reports/elaboration_audit.py --output /tmp/g2d-v23-elaboration.json
python docs/v2.3/figures/hardware/hardware_diagrams.py
python docs/v2.3/figures/integration/render.py
python docs/v2.3/figures/software/render.py --check
```

Omit `--check` on the two reference generators or the software figure generator when intentionally regenerating their outputs. The elaboration audit needs Verilator with `--json-only`, verified with 5.052. The build script consumes the checked-in figures and source sections so WeasyPrint alone does not require the RTL toolchain.

[Traceability](reports/traceability.md) · [Discrepancies](reports/discrepancies.md) · [Validation](reports/validation.md)
