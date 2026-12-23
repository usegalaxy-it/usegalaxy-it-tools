#!/usr/bin/env python3
"""Uninstall from Galaxy the repositories and revisions excluded in excluded_revisions.yaml.

Excluded are the revisions listed under 'tools' and every revision of the repositories under
'skip_tools'.

Dry run by default: lists the installed revisions that match, with the reason of the
exclusion and the tools each revision contains. With --apply, uninstalls them
(remove_from_disk). Needs an admin API key in GALAXY_API_KEY.

Every uninstall makes Galaxy reload its toolbox: use --limit to go in batches. A failed
uninstall is reported and the script goes on with the next revision. Revisions already
uninstalled are skipped, so the same command can be run again to go on. Everything is
also written to uninstall_excluded-<date>.log (repository root).

Usage:
  GALAXY_API_KEY=... scripts/uninstall_excluded.py --galaxy https://usegalaxy.it                      # dry run
  GALAXY_API_KEY=... scripts/uninstall_excluded.py --galaxy https://usegalaxy.it --apply --limit 20   # 20 revisions
"""

import argparse
import datetime
import os
import sys

from bioblend.galaxy import GalaxyInstance

from exclusions import Rules

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOOL_SHED = "https://toolshed.g2.bx.psu.edu"


def tools_by_revision(gi):
    """(owner, name, changeset_revision) -> sorted list of 'tool_id version'"""
    out = {}
    for tool in gi.tools.get_tools():
        repo = tool.get("tool_shed_repository")
        if not repo:
            continue
        key = (repo["owner"], repo["name"], repo["changeset_revision"])
        short_id = tool["id"].split("/")[-2] if "/repos/" in tool["id"] else tool["id"]
        out.setdefault(key, set()).add("%s %s" % (short_id, tool.get("version", "")))
    return {k: sorted(v) for k, v in out.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--galaxy", required=True, help="Galaxy URL")
    ap.add_argument("--exclusions", default=os.path.join(REPO_DIR, "excluded_revisions.yaml"))
    ap.add_argument("--apply", action="store_true", help="uninstall (default: dry run)")
    ap.add_argument("--limit", type=int, default=0, help="uninstall at most N revisions (default: all)")
    ap.add_argument("--log", default=os.path.join(
        REPO_DIR, "uninstall_excluded-%s.log" % datetime.date.today().isoformat()))
    args = ap.parse_args()

    key = os.environ.get("GALAXY_API_KEY")
    if not key:
        sys.exit("set GALAXY_API_KEY (admin key)")
    rules = Rules(args.exclusions)

    log = open(args.log, "a")

    def say(msg):
        print(msg)
        log.write(msg + "\n")
        log.flush()

    gi = GalaxyInstance(args.galaxy, key=key)
    matches = []
    for repo in gi.toolshed.get_repositories():
        if repo.get("deleted") or repo.get("status") in ("Uninstalled", "Deactivated"):
            continue
        key = (repo["name"], repo["owner"])
        if key in rules.skip_tools:
            matches.append((repo, repo.get("changeset_revision"), "skip_tools: " + rules.skip_tools[key]))
            continue
        revs = rules.revisions.get(key)
        if not revs:
            continue
        hit = sorted({repo.get("changeset_revision"), repo.get("installed_changeset_revision")} & set(revs))
        if hit:
            matches.append((repo, hit[0], revs[hit[0]]))
    matches.sort(key=lambda m: (m[0]["owner"], m[0]["name"], m[1]))
    tools = tools_by_revision(gi)

    say("== %s %s: %d installed revisions excluded%s" % (
        datetime.datetime.now().isoformat(timespec="seconds"), args.galaxy, len(matches),
        "" if args.apply else " (dry run)"))
    todo = matches[:args.limit] if args.apply and args.limit else matches
    done, failed = 0, []
    for repo, rev, reason in todo:
        name, owner = repo["name"], repo["owner"]
        repo_tools = tools.get((owner, name, repo.get("changeset_revision")), [])
        say("%s %s/%s %s (installed %s) - %s" % (
            "UNINSTALL" if args.apply else "would uninstall", owner, name, rev,
            repo.get("installed_changeset_revision"), reason))
        say("    tools: %s" % (", ".join(repo_tools) if repo_tools else "-"))
        if not args.apply:
            continue
        try:
            # Galaxy finds the repository by its current changeset_revision: for a repository updated
            # after the installation it differs from installed_changeset_revision (HTTP 400 with that one)
            gi.toolshed.uninstall_repository_revision(
                name, owner, repo.get("changeset_revision") or repo["installed_changeset_revision"],
                tool_shed_url="https://" + repo["tool_shed"] if repo.get("tool_shed") else TOOL_SHED,
                remove_from_disk=True,
            )
            done += 1
        except Exception as e:  # report it and go on with the next revision
            failed.append("%s/%s %s" % (owner, name, rev))
            say("    FAILED: %s" % str(e).splitlines()[0][:300])

    if args.apply:
        say("%d uninstalled, %d failed, %d left (run again to go on)" % (
            done, len(failed), len(matches) - len(todo) + len(failed)))
        for f in failed:
            say("  failed: %s" % f)
    else:
        say("%d revisions to uninstall (dry run), %d tools" % (
            len(matches), sum(len(tools.get((m[0]["owner"], m[0]["name"], m[0].get("changeset_revision")), []))
                              for m in matches)))
    log.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
