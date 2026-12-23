#!/usr/bin/env python3
"""Drop from files/ the revisions and repositories excluded in excluded_revisions.yaml (repository root).

usegalaxy.eu still lists some revisions that usegalaxy.it does not install: those that
cannot run (the Conda environment cannot be built and there is no container) and those
hidden on usegalaxy.eu. Without this step the monthly alignment would put them back: import_from_eu.py re-adds the yaml entries, and
fix-lockfile.py / update-tool.py re-add their revisions to the lockfiles.

For every *.yaml.lock / *.yml.lock of files/:
  * the repositories in skip_tools are removed, at any revision;
  * the revisions in tools are removed from the entry of that repository;
  * an entry left without revisions is removed, and so is the entry of the same
    repository in the paired yaml (it would only make fix-lockfile.py add it again).
A yaml entry that pins revisions itself loses the excluded ones the same way.

Files are edited as text: everything else (comments, order, quoting) is left as it is.

Usage:
  scripts/apply_exclusions.py            # edit files/
  scripts/apply_exclusions.py --check    # change nothing; exit 1 if something excluded is still there
"""

import argparse
import glob
import os
import re
import sys

import yaml

from exclusions import Rules

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
EXCLUDED = "excluded_revisions.yaml"

ITEM_RE = re.compile(r"^(\s*)- name:\s*['\"]?([^'\"\s]+)['\"]?\s*$")
OWNER_RE = re.compile(r"^\s+owner:\s*['\"]?([^'\"\s]+)['\"]?\s*$")
REV_RE = re.compile(r"^(\s*)-\s*['\"]?([0-9a-f]{12})['\"]?\s*(#.*)?$")


def blocks(lines):
    """(start, end, name, owner) of the tool entries (lines [start, end))."""
    out, i = [], 0
    while i < len(lines):
        m = ITEM_RE.match(lines[i])
        if not m:
            i += 1
            continue
        indent, name, owner, j = len(m.group(1)), m.group(2), None, i + 1
        last = i
        while j < len(lines):
            line = lines[j]
            if not line.strip():
                j += 1
                continue
            lead = len(line) - len(line.lstrip())
            # a deeper line, or a revision item written at the same indent as the entry ('  - abc...')
            if lead > indent or (lead == indent + 2 and REV_RE.match(line)):
                om = OWNER_RE.match(line)
                if om and owner is None:
                    owner = om.group(1)
                last = j
                j += 1
            else:
                break
        out.append((i, last + 1, name, owner))
        i = last + 1
    return out


def edit(lines, excluded, drop_keys=()):
    """Remove excluded revisions; remove entries left without revisions and entries in drop_keys.

    Returns (new_lines, removed revisions, keys of the removed entries)."""
    out, pos, removed_revs, removed_keys = [], 0, [], set()
    for start, end, name, owner in blocks(lines):
        key = (name, owner)
        out.extend(lines[pos:start])
        pos = end
        body = lines[start:end]
        if key in drop_keys:
            removed_keys.add(key)
            while out and not out[-1].strip() and end < len(lines) and not lines[end].strip():
                out.pop()
            continue
        bad = excluded.get(key)
        if not bad:
            out.extend(body)
            continue
        kept, had_revs, left = [], False, 0
        for line in body:
            m = REV_RE.match(line)
            if m:
                had_revs = True
                if m.group(2) in bad:
                    removed_revs.append((key, m.group(2)))
                    continue
                left += 1
            kept.append(line)
        if had_revs and left == 0:
            removed_keys.add(key)
            while out and not out[-1].strip() and end < len(lines) and not lines[end].strip():
                out.pop()
            continue
        out.extend(kept)
    out.extend(lines[pos:])
    return out, removed_revs, removed_keys


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if something would change")
    ap.add_argument("--files-dir", default=os.path.join(REPO_DIR, "files"))
    ap.add_argument("--exclusions", default=os.path.join(REPO_DIR, EXCLUDED))
    args = ap.parse_args()

    rules = Rules(args.exclusions)
    excluded, skip = rules.excluded_revisions(), set(rules.skip_tools)
    if not (excluded or skip):
        print("no exclusions (%s missing or empty)" % EXCLUDED)
        return 0

    changes = []
    locks = sorted(glob.glob(os.path.join(args.files_dir, "*.yaml.lock"))
                   + glob.glob(os.path.join(args.files_dir, "*.yml.lock")))
    for lock in locks:
        with open(lock) as fh:
            lines = fh.read().splitlines()
        new, revs, gone = edit(lines, excluded, drop_keys=skip)
        # only drop from the yaml the repositories that have no other entry left in the lockfile
        still = {(n, o) for _, _, n, o in blocks(new)}
        gone = {k for k in gone if k not in still}
        files = []
        if new != lines:
            files.append((lock, new))
        yml = lock[:-len(".lock")]
        if os.path.isfile(yml):
            with open(yml) as fh:
                ylines = fh.read().splitlines()
            ynew, yrevs, ygone = edit(ylines, excluded, drop_keys=gone | skip)
            gone |= ygone
            revs += yrevs
            if ynew != ylines:
                files.append((yml, ynew))
        for path, content in files:
            changes.append(os.path.relpath(path, REPO_DIR))
            if not args.check:
                yaml.safe_load("\n".join(content))  # never write a file that does not parse
                with open(path, "w") as fh:
                    fh.write("\n".join(content) + "\n")
        for key, rev in revs:
            print("%s: %s/%s %s" % (os.path.basename(lock), key[1], key[0], rev))
        for key in sorted(gone):
            print("%s: %s/%s removed (%s)" % (os.path.basename(lock), key[1], key[0],
                                             "skip_tools" if key in skip else "no revision left"))

    if args.check:
        if changes:
            print("excluded revisions or repositories found in: " + ", ".join(sorted(set(changes))))
            print("run scripts/apply_exclusions.py")
            return 1
        print("nothing excluded in files/")
        return 0
    print("%d files changed" % len(set(changes)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
