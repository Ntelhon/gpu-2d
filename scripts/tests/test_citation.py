# SPDX-License-Identifier: Apache-2.0
"""CITATION.cff and the README's BibTeX entry name the latest release of CHANGELOG.md (version and date), so a
citation taken from main always matches a tagged version."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def latest_release():
    m = re.search(r"^## \[(\d+\.\d+(?:\.\d+)?)\] - (\d{4}-\d{2}-\d{2})", (ROOT / "CHANGELOG.md").read_text(), re.M)
    assert m, "no release heading in CHANGELOG.md"
    return m.group(1), m.group(2)


def test_cff_fields_and_release():
    cff = yaml.safe_load((ROOT / "CITATION.cff").read_text())
    for key in ("cff-version", "message", "type", "title", "authors", "version", "date-released", "repository-code"):
        assert cff.get(key), f"CITATION.cff: {key} missing"
    assert cff["cff-version"] == "1.2.0"
    assert all(a.get("family-names") or a.get("name") for a in cff["authors"])
    version, date = latest_release()
    assert str(cff["version"]) == version, f"CITATION.cff version {cff['version']} != CHANGELOG {version}"
    assert str(cff["date-released"]) == date, f"CITATION.cff date-released {cff['date-released']} != CHANGELOG {date}"


def test_readme_bibtex_matches_cff():
    cff = yaml.safe_load((ROOT / "CITATION.cff").read_text())
    bib = re.search(r"```bibtex\n(.*?)```", (ROOT / "README.md").read_text(), re.S)
    assert bib, "README.md: no BibTeX entry"
    fields = dict(re.findall(r"^\s*(\w+)\s*=\s*\{(.*)\},?\s*$", bib.group(1), re.M))
    assert fields["version"] == str(cff["version"])
    assert fields["date"] == str(cff["date-released"])
    assert fields["url"] == cff["repository-code"]
