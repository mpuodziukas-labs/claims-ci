#!/usr/bin/env python3
"""Plant code mutants in verify.py; each must be killed by its named test."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

# (name, old text that must occur exactly once in verify.py, new text, killing test)
MUTANTS = [
    ("comparison_inverted", "if want not in proc.stdout:", "if want in proc.stdout:",
     "test_all_pass_prints_count_and_exits_zero"),
    ("substring_check_always_true", "if want not in proc.stdout:", "if False:",
     "test_planted_wrong_value_fails_and_names_row"),
    ("exit_code_ignored", "if proc.returncode != 0:", "if False:", "test_nonzero_exit_fails"),
    ("timeout_removed", "timeout=timeout, env=env", "timeout=None, env=env", "test_timeout_fails"),
    ("pin_check_removed", 'not HEX40.match(row["commit"])', "False", "test_short_commit_rejected"),
    ("metachar_check_removed", 'if any(ch in META for ch in row["command"]):', "if False:",
     "test_shell_metacharacters_rejected"),
    ("exit_code_always_zero", "return 0 if ok_count == len(rows) else 1", "return 0",
     "test_planted_wrong_value_fails_and_names_row"),
    ("empty_manifest_allowed", "if not rows:", "if False:", "test_empty_manifest_fails"),
    ("offline_still_clones", "if offline:", "if False:", "test_offline_never_touches_network"),
    ("shell_used", "argv, cwd=repo_dir, capture_output", "' '.join(argv), shell=True, cwd=repo_dir, capture_output",
     "test_command_runs_inside_clone_dir_without_shell"),
    ("runs_outside_clone", "cwd=repo_dir, ", "", "test_command_runs_inside_clone_dir_without_shell"),
    ("derived_parent_check_removed", "if pid not in passed:", "if False:",
     "test_derived_fails_when_parent_fails"),
    ("derived_compare_skipped", 'if got != row["expected"]:', "if False:",
     "test_derived_wrong_figure_fails_and_names_row"),
    ("pin_hash_check_removed", "if head != commit:", "if False:", "test_clone_hash_mismatch_fails_row"),
    ("clone_not_shallow", '"--depth", "1", ', "", "test_clone_steps_are_shallow_and_pinned"),
]


def run_test(root, test):
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-k", test],
        cwd=root, capture_output=True, text=True, timeout=120,
    )
    ran = re.search(r"Ran (\d+) test", proc.stderr)
    return proc.returncode, int(ran.group(1)) if ran else 0


def main():
    with open(os.path.join(HERE, "verify.py"), encoding="utf-8") as fh:
        source = fh.read()
    killed = 0
    with tempfile.TemporaryDirectory(prefix="mutants-") as scratch:
        shutil.copytree(os.path.join(HERE, "tests"), os.path.join(scratch, "tests"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for name, old, new, test in MUTANTS:
            if source.count(old) != 1:
                print("INVALID %s: target text occurs %d times" % (name, source.count(old)))
                continue
            path = os.path.join(scratch, "verify.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(source)
            code, ran = run_test(scratch, test)
            if code != 0 or ran < 1:
                print("INVALID %s: killer %s does not pass on the clean source" % (name, test))
                continue
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(source.replace(old, new))
            code, ran = run_test(scratch, test)
            if code != 0 and ran >= 1:
                killed += 1
                print("KILLED   %-30s by %s" % (name, test))
            else:
                print("SURVIVED %-30s test %s" % (name, test))
    print("mutants killed %d/%d" % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
