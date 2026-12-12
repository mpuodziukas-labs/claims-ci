#!/usr/bin/env python3
"""Rerun every published number listed in claims.tsv and print `claims reproduced N/N`."""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from math import sqrt

FIELDS = ["id", "figure", "repo", "commit", "command", "expected", "label"]
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
META = set(";|&$`<>\\'\"*?~{}()[]#!\n\r")
BASE_URL = "https://github.com/"
Z = 1.959964


class ManifestError(Exception):
    pass


def wilson(k, t, which):
    """Wilson score interval bound as a percentage, z = 1.959964."""
    p = k / t
    d = 1 + Z * Z / t
    c = (p + Z * Z / (2 * t)) / d
    h = Z * sqrt(p * (1 - p) / t + Z * Z / (4 * t * t)) / d
    return 100 * (c - h if which == "lower" else c + h)


def load_manifest(path):
    with open(path, encoding="utf-8") as fh:
        lines = [ln.rstrip("\n") for ln in fh if ln.strip()]
    if not lines or lines[0].split("\t") != FIELDS:
        raise ManifestError("manifest header must be: " + " ".join(FIELDS))
    rows, seen = [], set()
    for ln in lines[1:]:
        cols = ln.split("\t")
        rid = cols[0] or "?"
        if len(cols) != len(FIELDS):
            raise ManifestError("%s: expected %d columns, got %d" % (rid, len(FIELDS), len(cols)))
        row = dict(zip(FIELDS, cols))
        if rid in seen:
            raise ManifestError("%s: duplicate id" % rid)
        seen.add(rid)
        if not row["command"].strip() or not row["expected"]:
            raise ManifestError("%s: empty command or expected" % rid)
        if any(ch in META for ch in row["command"]):
            raise ManifestError("%s: command contains a shell metacharacter" % rid)
        if row["repo"] != "derived" and not HEX40.match(row["commit"]):
            raise ManifestError("%s: commit must be a full 40 character lowercase hash" % rid)
        rows.append(row)
    if not rows:
        raise ManifestError("manifest has no rows")
    for row in rows:
        if row["repo"] == "derived":
            spec = parse_derived(row)
            for pid in spec["parents"]:
                if pid not in seen or pid == row["id"]:
                    raise ManifestError("%s: unknown parent %s" % (row["id"], pid))
    return rows


def parse_derived(row):
    parts = row["command"].split()
    ok = len(parts) >= 6 and parts[:2] == ["derive", "wilson"] and parts[2] in ("lower", "upper")
    if not ok or not (parts[3].isdigit() and parts[4].isdigit()) or int(parts[4]) == 0:
        raise ManifestError("%s: derived command must be: derive wilson lower|upper K T parent..." % row["id"])
    return {"which": parts[2], "k": int(parts[3]), "t": int(parts[4]), "parents": parts[5:]}


def clone_pinned(repo, commit, dest):
    """Shallow clone `repo` at exactly `commit` into `dest`."""
    steps = [
        ["git", "init", "-q", dest],
        ["git", "-C", dest, "fetch", "-q", "--depth", "1", BASE_URL + repo, commit],
        ["git", "-C", dest, "checkout", "-q", "FETCH_HEAD"],
    ]
    for step in steps:
        subprocess.run(step, check=True, capture_output=True, timeout=300)
    head = subprocess.run(
        ["git", "-C", dest, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if head != commit:
        raise RuntimeError("checked out %s, wanted %s" % (head, commit))


def short(text, n=160):
    text = text.strip()
    return repr(text[-n:])[1:-1]


def run_row(row, workdir, timeout, offline):
    """Return (ok, message). The command runs with no shell, inside the repo directory only."""
    name = row["repo"].split("/")[-1]
    if offline:
        repo_dir = os.path.join(offline, name)
        if not os.path.isdir(repo_dir):
            return False, "FAIL %s repo directory missing: %s" % (row["id"], name)
    else:
        repo_dir = os.path.join(workdir, name)
        try:
            clone_pinned(row["repo"], row["commit"], repo_dir)
        except (subprocess.SubprocessError, RuntimeError, OSError) as exc:
            return False, "FAIL %s clone failed: %s" % (row["id"], short(str(exc)))
    argv = row["command"].split()
    if argv[0] == "python3":
        argv[0] = sys.executable
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        proc = subprocess.run(
            argv, cwd=repo_dir, capture_output=True, text=True, timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired:
        return False, "FAIL %s timeout after %ss" % (row["id"], timeout)
    except OSError as exc:
        return False, "FAIL %s could not start: %s" % (row["id"], short(str(exc)))
    if proc.returncode != 0:
        return False, "FAIL %s exit %d" % (row["id"], proc.returncode)
    want = row["expected"].replace("\\n", "\n")
    if want not in proc.stdout:
        return False, "FAIL %s expected '%s' got '%s'" % (row["id"], short(want), short(proc.stdout))
    return True, "PASS %s %s" % (row["id"], row["figure"])


def run_derived(row, passed, expected_by_id):
    spec = parse_derived(row)
    for pid in spec["parents"]:
        if pid not in passed:
            return False, "FAIL %s parent %s not verified" % (row["id"], pid)
    text = "\n".join(expected_by_id[pid] for pid in spec["parents"])
    for num in (spec["k"], spec["t"]):
        if not re.search(r"(?<![\w.])%d(?![\w.])" % num, text):
            return False, "FAIL %s count %d not found in parent rows" % (row["id"], num)
    got = "%.1f%%" % wilson(spec["k"], spec["t"], spec["which"])
    if got != row["expected"]:
        return False, "FAIL %s expected '%s' got '%s'" % (row["id"], row["expected"], got)
    return True, "PASS %s %s" % (row["id"], row["figure"])


def select(rows, only):
    if only is None:
        return rows
    by_id = {r["id"]: r for r in rows}
    if only not in by_id:
        raise ManifestError("--only: unknown id %s" % only)
    keep, queue = set(), [only]
    while queue:
        rid = queue.pop()
        if rid in keep:
            continue
        keep.add(rid)
        if by_id[rid]["repo"] == "derived":
            queue.extend(parse_derived(by_id[rid])["parents"])
    return [r for r in rows if r["id"] in keep]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "claims.tsv"))
    ap.add_argument("--only", help="verify one row id (a derived row also runs its parents)")
    ap.add_argument("--offline", metavar="DIR", help="use already cloned repos under DIR, no network")
    ap.add_argument("--timeout", type=int, default=120, help="seconds per command")
    args = ap.parse_args(argv)
    try:
        rows = select(load_manifest(args.manifest), args.only)
    except ManifestError as exc:
        print("REJECT %s" % exc)
        return 2
    expected_by_id = {r["id"]: r["expected"] for r in rows}
    passed, ok_count = set(), 0
    ordered = [r for r in rows if r["repo"] != "derived"] + [r for r in rows if r["repo"] == "derived"]
    with tempfile.TemporaryDirectory(prefix="claims-") as workdir:
        for row in ordered:
            if row["repo"] == "derived":
                ok, msg = run_derived(row, passed, expected_by_id)
            else:
                ok, msg = run_row(row, workdir, args.timeout, args.offline)
            print(msg, flush=True)
            if ok:
                passed.add(row["id"])
                ok_count += 1
    print("claims reproduced %d/%d" % (ok_count, len(rows)))
    return 0 if ok_count == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
