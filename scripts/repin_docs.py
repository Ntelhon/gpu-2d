#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Re-pin the documentation's GitHub links and the v2.3 manuals' baseline to another repository and commit.

Used when the repository is published as a snapshot under another name (docs/PROJECT_RULES.md "Public release"),
and whenever the manuals' baseline moves to a newer commit.

- Pinned links https://github.com/<old repo>/(blob|tree)/<sha>/<path>[#Lx[-Ly]] get the new repository and commit.
  If <sha> exists in this repository, the line anchors are moved with a diff of <path> between <sha> and the new
  commit; otherwise the file is assumed unchanged (snapshot copy) and the anchors are checked to exist.
- .../commit/<sha> links point to the new commit; other https://github.com/<old repo> URLs to the new repository.
- docs/v2.3/shared/baseline.json: web_repository, commit, commit_timestamp, branch.

Old repositories: the baseline's web_repository plus any --old-repo. Only tracked text files are edited.
Rebuild the PDFs afterwards (docs/v2.3/tools/build_manuals.py).
"""
import argparse
import bisect
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

BASELINE = Path("docs/v2.3/shared/baseline.json")
TEXT = (".md", ".cff", ".yml", ".yaml", ".json", ".html", ".txt", ".py", ".sh")


def git(root, *args, check=True):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and r.returncode:
        sys.exit(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def show(root, rev, path):
    r = git(root, "show", f"{rev}:{path}", check=False)
    return r.stdout.splitlines() if r.returncode == 0 else None


def line_map(old, new):
    """Old line number (1-based) -> new line number, through the equal blocks of a diff."""
    pairs = []
    for a, b, n in difflib.SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
        pairs += [(a + k + 1, b + k + 1) for k in range(n)]
    keys = [p[0] for p in pairs]

    def f(line):
        if not pairs:
            return line
        i = bisect.bisect_left(keys, line)
        if i < len(keys) and keys[i] == line:
            return pairs[i][1]
        # changed line: the nearest kept line before it, shifted by the distance
        lo = pairs[max(i - 1, 0)]
        return max(1, min(len(new), lo[1] + (line - lo[0])))
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="new repository, OWNER/NAME")
    ap.add_argument("--commit", required=True, help="new commit (any revision; written as the full hash)")
    ap.add_argument("--old-repo", action="append", default=[], help="further OWNER/NAME to replace")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--branch", default="main")
    ap.add_argument("--verify", action="store_true",
                    help="change nothing; fail if a line-anchored link's pinned file differs from --commit")
    args = ap.parse_args()
    root = args.root.resolve()
    new = git(root, "rev-parse", f"{args.commit}^{{commit}}").stdout.strip()
    stamp = git(root, "show", "-s", "--format=%cI", new).stdout.strip()
    base = json.loads((root / BASELINE).read_text())
    old_repos = {base["web_repository"].removeprefix("https://github.com/"), *args.old_repo}
    url_new = f"https://github.com/{args.repo}"
    rx = "|".join(re.escape(r) for r in sorted(old_repos, key=len, reverse=True))
    pinned = re.compile(rf"https://github\.com/(?:{rx})/(blob|tree|commit)/([0-9a-f]{{7,40}})"
                        rf"(?:/([^)}}\s#\"'>]*))?(?:#L(\d+)(?:-L(\d+))?)?")
    plain = re.compile(rf"https://github\.com/(?:{rx})(?![\w.-])")
    maps, errors, counts = {}, [], {"pinned": 0, "moved": 0, "repo": 0}
    if args.verify:
        stale = set()
        for rel in git(root, "ls-files", "-z").stdout.split("\0"):
            if rel and Path(rel).suffix in TEXT and (root / rel).is_file():
                for m in pinned.finditer((root / rel).read_text(errors="surrogateescape")):
                    kind, sha, path, l1, _ = m.groups()
                    if kind == "blob" and l1 and show(root, sha, path) != show(root, new, path):
                        stale.add(f"{rel}: {path} @ {sha[:12]}")
        if stale:
            sys.exit("line anchors pinned to a different file version (run without --verify):\n  " + "\n  ".join(sorted(stale)))
        print(f"verify: every line-anchored link matches {new[:12]}")
        return

    def repin(m):
        kind, sha, path, l1, l2 = m.groups()
        counts["pinned"] += 1
        if kind == "commit":
            return f"{url_new}/commit/{new}"
        url = f"{url_new}/{kind}/{new}/{path}"
        if kind == "tree" or not l1:
            if show(root, new, path) is None and kind == "blob":
                errors.append(f"{path}: not in {new[:12]}")
            return url
        target = show(root, new, path)
        if target is None:
            errors.append(f"{path}: not in {new[:12]}")
            return m.group(0)
        if (sha, path) not in maps:
            old = show(root, sha, path) if git(root, "cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode == 0 else None
            maps[sha, path] = line_map(old, target) if old is not None and old != target else (lambda x: x)
        f = maps[sha, path]
        a, b = f(int(l1)), f(int(l2)) if l2 else None
        if (a, b) != (int(l1), int(l2) if l2 else None):
            counts["moved"] += 1
        if max(a, b or 0) > len(target):
            errors.append(f"{path}#L{a}: beyond {len(target)} lines")
        return url + (f"#L{a}-L{b}" if b else f"#L{a}")

    def repo(m):
        counts["repo"] += 1
        return url_new

    files = git(root, "ls-files", "-z").stdout.split("\0")
    changed = []
    for rel in files:
        p = root / rel
        if not rel or p.suffix not in TEXT and p.name != "CITATION.cff" or not p.is_file():
            continue
        s = p.read_text(errors="surrogateescape")
        t = plain.sub(repo, pinned.sub(repin, s))
        if t != s:
            p.write_text(t, errors="surrogateescape")
            changed.append(rel)
    base.update(web_repository=url_new, commit=new, commit_timestamp=stamp, branch=args.branch)
    (root / BASELINE).write_text(json.dumps(base, indent=2, ensure_ascii=False) + "\n")
    print(f"re-pinned {counts['pinned']} links ({counts['moved']} line anchors moved), {counts['repo']} repository "
          f"URLs, {len(changed)} files; baseline {url_new} @ {new[:12]}")
    if errors:
        sys.exit("errors:\n  " + "\n  ".join(sorted(set(errors))))


if __name__ == "__main__":
    main()
