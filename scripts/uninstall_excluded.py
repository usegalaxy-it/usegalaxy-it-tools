#!/usr/bin/env python3
"""Uninstall from Galaxy the repository revisions listed in excluded_revisions.yaml.

Dry run by default: lists the installed revisions that match. With --apply, uninstalls
them (remove_from_disk). Needs an admin API key in GALAXY_API_KEY.

Usage:
  GALAXY_API_KEY=... scripts/uninstall_excluded.py --galaxy https://usegalaxy.it            # dry run
  GALAXY_API_KEY=... scripts/uninstall_excluded.py --galaxy https://usegalaxy.it --apply    # uninstall
"""

import argparse
import os
import sys

import yaml
from bioblend.galaxy import GalaxyInstance

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOOL_SHED = "https://toolshed.g2.bx.psu.edu"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--galaxy", required=True, help="Galaxy URL")
    ap.add_argument("--exclusions", default=os.path.join(REPO_DIR, "excluded_revisions.yaml"))
    ap.add_argument("--apply", action="store_true", help="uninstall (default: dry run)")
    args = ap.parse_args()

    key = os.environ.get("GALAXY_API_KEY")
    if not key:
        sys.exit("set GALAXY_API_KEY (admin key)")
    with open(args.exclusions) as fh:
        excluded = {}
        for e in (yaml.safe_load(fh) or {}).get("tools") or []:
            excluded.setdefault((e["name"], e["owner"]), set()).update(e["revisions"])

    gi = GalaxyInstance(args.galaxy, key=key)
    matches = []
    for repo in gi.toolshed.get_repositories():
        if repo.get("deleted") or repo.get("status") == "Uninstalled":
            continue
        revs = excluded.get((repo["name"], repo["owner"]))
        if not revs:
            continue
        hit = {repo.get("changeset_revision"), repo.get("installed_changeset_revision")} & revs
        if hit:
            matches.append((repo, sorted(hit)[0]))

    for repo, rev in sorted(matches, key=lambda m: (m[0]["owner"], m[0]["name"], m[1])):
        print("%s %s/%s %s (installed %s)" % (
            "UNINSTALL" if args.apply else "would uninstall",
            repo["owner"], repo["name"], rev, repo.get("installed_changeset_revision")))
        if args.apply:
            gi.toolshed.uninstall_repository_revision(
                repo["name"], repo["owner"], repo["installed_changeset_revision"],
                tool_shed_url="https://" + repo["tool_shed"] if repo.get("tool_shed") else TOOL_SHED,
                remove_from_disk=True,
            )
    print("%d revisions %s" % (len(matches), "uninstalled" if args.apply else "to uninstall (dry run)"))


if __name__ == "__main__":
    main()
