#!/usr/bin/env python3
"""Verify SHA256SUMS manifests.

The root `SHA256SUMS` lists every tracked file outside `releases/` and itself, with a
sha256 digest. Research subdirectories may carry their own `SHA256SUMS` for the artifacts
in that directory; those entries may be written `./relative/to/the/manifest` or as a
repo-relative path. The gate checks:

  * every listed file exists and its on-disk sha256 matches the listed digest;
  * the root manifest is exhaustive: no tracked file is missing, no untracked entry remains;
  * subdirectory manifests list only files that belong to their own directory.

Exit codes: 0 all listed digests match; 1 mismatch, missing or extra entry; 2 usage error.
"""
from __future__ import annotations

import glob
import hashlib
import os
import posixpath
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_PREFIX = ("releases/",)
SKIP_TOP = {"SHA256SUMS"}


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_manifest(path: str) -> dict[str, str]:
    """Return {repo-relative path: digest}.

    Entries may be written `./relative/to/the/manifest`, a bare name or dir-relative path,
    or a repo-relative path. A bare name or `./` entry is manifest-dir-relative; a path
    containing `/` is repo-relative.
    """
    entries: dict[str, str] = {}
    base_dir = os.path.dirname(path)
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        digest, rel = line.split("  ", 1)
        if rel.startswith("./"):
            repo_rel = posixpath.normpath(posixpath.join(
                os.path.relpath(base_dir, ROOT), rel[2:]))
        elif "/" in rel:
            repo_rel = posixpath.normpath(rel)
        else:
            repo_rel = posixpath.normpath(posixpath.join(
                os.path.relpath(base_dir, ROOT), rel))
        entries[repo_rel] = digest
    return entries


def git_tracked() -> list[str]:
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8")
    return sorted(p for p in raw.split("\0")
                  if p and not p.startswith(SKIP_PREFIX) and p not in SKIP_TOP)


def main() -> int:
    failures: list[str] = []

    root_path = os.path.join(ROOT, "SHA256SUMS")
    root_entries = parse_manifest(root_path)
    tracked = set(git_tracked())

    for rel, digest in root_entries.items():
        if not os.path.isfile(os.path.join(ROOT, rel)):
            failures.append(f"missing:{rel}")
        elif sha256(os.path.join(ROOT, rel)) != digest:
            failures.append(f"sha:{rel}")
    for rel in sorted(tracked - set(root_entries)):
        failures.append(f"untracked-in-manifest:{rel}")
    for rel in sorted(set(root_entries) - tracked):
        failures.append(f"extra-in-manifest:{rel}")

    for manifest in sorted(glob.glob(os.path.join(ROOT, "research", "**", "SHA256SUMS"),
                                     recursive=True)):
        mdir = posixpath.relpath(os.path.dirname(manifest), ROOT)
        entries = parse_manifest(manifest)
        for rel, digest in entries.items():
            if not os.path.isfile(os.path.join(ROOT, rel)):
                failures.append(f"missing:{rel}")
            elif sha256(os.path.join(ROOT, rel)) != digest:
                failures.append(f"sha:{rel}")
            elif not rel.startswith(mdir + "/"):
                failures.append(f"out-of-dir-entry:{rel}")

    if failures:
        for f in failures:
            print(f"VIOLATION {f}")
        return 1
    print("checksums: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
