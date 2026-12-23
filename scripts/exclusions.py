"""Read and extend excluded_revisions.yaml (repository root).

Sections:
  skip_files  EU tools files that are never imported            [{name, reason}]
  skip_tools  repositories never imported, at any revision      [{name, owner, reason}]
  keep_tools  usegalaxy.it-only tools, never proposed for removal [{name, owner, reason}]
  tools       revisions that must not be installed              [{name, owner, revisions, reason}]

Used by import_from_eu.py, apply_exclusions.py and uninstall_excluded.py.
"""

import os
import re

import yaml

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PATH = os.path.join(REPO_DIR, "excluded_revisions.yaml")


class Rules:
    def __init__(self, path=PATH):
        self.path = path
        doc = {}
        if os.path.isfile(path):
            with open(path) as fh:
                doc = yaml.safe_load(fh) or {}
        self.revisions = {}  # (name, owner) -> {revision: reason}
        for e in doc.get("tools") or []:
            for rev in e["revisions"]:
                self.revisions.setdefault((e["name"], e["owner"]), {})[rev] = e.get("reason", "")
        self.skip_tools = {(e["name"], e["owner"]): e.get("reason", "") for e in doc.get("skip_tools") or []}
        self.keep_tools = {(e["name"], e["owner"]): e.get("reason", "") for e in doc.get("keep_tools") or []}
        self.skip_files = {}  # file name and file stem -> reason
        for e in doc.get("skip_files") or []:
            self.skip_files[e["name"]] = e.get("reason", "")
            self.skip_files[os.path.splitext(e["name"])[0]] = e.get("reason", "")

    def excluded_revisions(self):
        """(name, owner) -> set of excluded revisions."""
        return {k: set(v) for k, v in self.revisions.items()}

    def file_skipped(self, name):
        """Reason if the EU file is in skip_files, else None."""
        for k in (name, os.path.splitext(name)[0]):
            if k in self.skip_files:
                return self.skip_files[k] or "no reason given"
        return None

    def add(self, section, entry):
        """Add an entry at the top of a section, editing the file as text (comments are kept)."""
        with open(self.path) as fh:
            lines = fh.read().splitlines()
        head = next((i for i, l in enumerate(lines) if re.match(r"^%s:\s*(\[\])?\s*(#.*)?$" % section, l)), None)
        if head is None:
            lines += ["", "%s:" % section]
            head = len(lines) - 1
        else:
            lines[head] = "%s:" % section
        item = ["- name: %s" % entry["name"]]
        if "owner" in entry:
            item.append("  owner: %s" % entry["owner"])
        item.append('  reason: "%s"' % entry["reason"].replace("\\", "\\\\").replace('"', '\\"'))
        lines[head + 1:head + 1] = item
        text = "\n".join(lines) + "\n"
        yaml.safe_load(text)  # never write a file that does not parse
        with open(self.path, "w") as fh:
            fh.write(text)
        if section == "skip_files":
            self.skip_files[entry["name"]] = entry["reason"]
            self.skip_files[os.path.splitext(entry["name"])[0]] = entry["reason"]
        else:
            getattr(self, section)[(entry["name"], entry["owner"])] = entry["reason"]
