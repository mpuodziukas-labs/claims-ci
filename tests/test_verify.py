import contextlib
import io
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import verify  # noqa: E402

GOOD = "0123456789abcdef0123456789abcdef01234567"
HEADER = "id\tfigure\trepo\tcommit\tcommand\texpected\tlabel\n"

SCRIPTS = {
    "ok.py": "print('cases: 3/3 match')\n",
    "bad_exit.py": "import sys\nprint('cases: 3/3 match')\nsys.exit(3)\n",
    "slow.py": "import time\ntime.sleep(4)\nprint('cases: 3/3 match')\n",
    "where.py": "import os\nprint('cwd=' + os.path.basename(os.getcwd()))\n",
    "multi.py": "print('a: 1')\nprint('b: 2')\n",
}


def row(rid, command, expected, commit=GOOD, repo="org/fixture", figure="3/3", label="synthetic"):
    return "\t".join([rid, figure, repo, commit, command, expected, label]) + "\n"


class Env:
    """A scratch dir holding fixture repos and a manifest."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.offline = os.path.join(self.tmp.name, "repos")
        repo = os.path.join(self.offline, "fixture")
        os.makedirs(repo)
        for name, body in SCRIPTS.items():
            with open(os.path.join(repo, name), "w") as fh:
                fh.write(body)

    def manifest(self, *rows, header=HEADER):
        path = os.path.join(self.tmp.name, "claims.tsv")
        with open(path, "w") as fh:
            fh.write(header + "".join(rows))
        return path

    def run(self, *rows, extra=(), header=HEADER):
        path = self.manifest(*rows, header=header)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verify.main(["--manifest", path, "--offline", self.offline, *extra])
        return code, out.getvalue()

    def close(self):
        self.tmp.cleanup()


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.addCleanup(self.env.close)

    def test_all_pass_prints_count_and_exits_zero(self):
        # covers: R1
        code, out = self.env.run(
            row("a1", "python3 ok.py", "cases: 3/3 match"),
            row("a2", "python3 ok.py", "3/3 match"),
        )
        self.assertEqual(code, 0, out)
        self.assertIn("PASS a1 3/3", out)
        self.assertIn("claims reproduced 2/2", out)

    def test_planted_wrong_value_fails_and_names_row(self):
        # covers: R2
        code, out = self.env.run(
            row("a1", "python3 ok.py", "cases: 3/3 match"),
            row("a2", "python3 ok.py", "cases: 99/99 match"),
        )
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"FAIL a2 expected 'cases: 99/99 match' got '")
        self.assertIn("claims reproduced 1/2", out)

    def test_nonzero_exit_fails(self):
        # covers: R3
        code, out = self.env.run(row("a1", "python3 bad_exit.py", "cases: 3/3 match"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL a1", out)
        self.assertIn("exit 3", out)
        self.assertIn("claims reproduced 0/1", out)

    def test_timeout_fails(self):
        # covers: R4
        code, out = self.env.run(
            row("a1", "python3 slow.py", "cases: 3/3 match"), extra=["--timeout", "1"]
        )
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL a1 timeout", out)

    def test_short_commit_rejected(self):
        # covers: R5
        code, out = self.env.run(row("a1", "python3 ok.py", "cases", commit="abc1234"))
        self.assertEqual(code, 2, out)
        self.assertIn("REJECT a1", out)
        self.assertNotIn("claims reproduced", out)

    def test_missing_commit_rejected(self):
        # covers: R5
        code, out = self.env.run(row("a1", "python3 ok.py", "cases", commit=""))
        self.assertEqual(code, 2, out)
        self.assertIn("REJECT a1", out)

    def test_uppercase_or_nonhex_commit_rejected(self):
        # covers: R5
        for bad in ("Z" * 40, GOOD.upper(), GOOD + "0"):
            code, out = self.env.run(row("a1", "python3 ok.py", "cases", commit=bad))
            self.assertEqual(code, 2, (bad, out))

    def test_shell_metacharacters_rejected(self):
        # covers: R6
        for meta in [";", "|", "&", "&&", "$(id)", "`id`", ">", "<", "'", '"', "\\", "*", "?", "~", "{", "}", "(", ")", "#"]:
            with self.subTest(meta=meta):
                code, out = self.env.run(row("a1", "python3 ok.py " + meta, "cases"))
                self.assertEqual(code, 2, out)
                self.assertIn("REJECT a1", out)

    def test_offline_never_touches_network(self):
        # covers: R8
        def boom(*a, **k):
            raise AssertionError("network touched")

        with mock.patch.object(socket.socket, "connect", boom), mock.patch.object(
            verify, "clone_pinned", boom
        ):
            code, out = self.env.run(row("a1", "python3 ok.py", "cases: 3/3 match"))
        self.assertEqual(code, 0, out)

    def test_offline_missing_repo_fails(self):
        # covers: R8
        code, out = self.env.run(row("a1", "python3 ok.py", "cases", repo="org/absent"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL a1", out)

    def test_command_runs_inside_clone_dir_without_shell(self):
        # covers: R7
        calls = []
        real = verify.subprocess.run

        def spy(*a, **k):
            calls.append((a, k))
            return real(*a, **k)

        with mock.patch.object(verify.subprocess, "run", spy):
            code, out = self.env.run(row("a1", "python3 where.py", "cwd=fixture"))
        self.assertEqual(code, 0, out)
        argv, kw = calls[0][0][0], calls[0][1]
        self.assertIsInstance(argv, list)
        self.assertFalse(kw.get("shell", False))
        self.assertTrue(kw["cwd"].endswith("fixture"))

    def test_multiline_expected_matches_escaped_newline(self):
        # covers: R11
        code, out = self.env.run(row("a1", "python3 multi.py", "a: 1\\nb: 2"))
        self.assertEqual(code, 0, out)

    def test_only_selects_one_row(self):
        # covers: R9
        code, out = self.env.run(
            row("a1", "python3 ok.py", "cases: 3/3 match"),
            row("a2", "python3 ok.py", "cases: 99/99 match"),
            extra=["--only", "a1"],
        )
        self.assertEqual(code, 0, out)
        self.assertIn("claims reproduced 1/1", out)
        self.assertNotIn("a2", out)

    def test_only_unknown_id_fails(self):
        # covers: R9
        code, out = self.env.run(row("a1", "python3 ok.py", "cases"), extra=["--only", "zz"])
        self.assertEqual(code, 2, out)
        self.assertNotIn("claims reproduced", out)

    def test_empty_manifest_fails(self):
        # covers: R10
        code, out = self.env.run()
        self.assertEqual(code, 2, out)
        self.assertNotIn("claims reproduced", out)

    def test_wrong_column_count_rejected(self):
        # covers: R10
        code, out = self.env.run("a1\tonly\tthree\n")
        self.assertEqual(code, 2, out)
        self.assertIn("REJECT", out)


def derived(rid, figure, which, k, t, parents):
    cmd = "derive wilson %s %d %d %s" % (which, k, t, " ".join(parents))
    return row(rid, cmd, figure, commit="-", repo="derived", figure=figure)


class DerivedTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.addCleanup(self.env.close)

    def parent_rows(self, expected1="171 / 177 caught", expected2="benign=107, 4 over"):
        with open(os.path.join(self.env.offline, "fixture", "pa.py"), "w") as fh:
            fh.write("print('171 / 177 caught')\n")
        with open(os.path.join(self.env.offline, "fixture", "pb.py"), "w") as fh:
            fh.write("print('benign=107, 4 over')\n")
        return (
            row("p1", "python3 pa.py", expected1),
            row("p3", "python3 pb.py", expected2),
        )

    def test_wilson_bounds_match_known_values(self):
        # covers: R12
        self.assertEqual(f"{verify.wilson(171, 177, 'lower'):.1f}%", "92.8%")
        self.assertEqual(f"{verify.wilson(171, 177, 'upper'):.1f}%", "98.4%")
        self.assertEqual(f"{verify.wilson(4, 107, 'lower'):.1f}%", "1.5%")
        self.assertEqual(f"{verify.wilson(4, 107, 'upper'):.1f}%", "9.2%")

    def test_derived_rows_pass(self):
        # covers: R12
        p = self.parent_rows()
        code, out = self.env.run(
            *p,
            derived("d1", "92.8%", "lower", 171, 177, ["p1"]),
            derived("d2", "9.2%", "upper", 4, 107, ["p3"]),
        )
        self.assertEqual(code, 0, out)
        self.assertIn("claims reproduced 4/4", out)

    def test_derived_wrong_figure_fails_and_names_row(self):
        # covers: R12
        p = self.parent_rows()
        code, out = self.env.run(*p, derived("d1", "93.0%", "lower", 171, 177, ["p1"]))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"FAIL d1 expected '93.0%' got '92.8%'")

    def test_derived_fails_when_parent_fails(self):
        # covers: R13
        p = self.parent_rows(expected1="171 / 177 NOPE")
        code, out = self.env.run(*p, derived("d1", "92.8%", "lower", 171, 177, ["p1"]))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL p1", out)
        self.assertIn("FAIL d1 parent p1 not verified", out)

    def test_derived_counts_must_appear_in_parent(self):
        # covers: R13
        p = self.parent_rows()
        code, out = self.env.run(*p, derived("d1", "92.8%", "lower", 171, 178, ["p1"]))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL d1", out)

    def test_derived_unknown_parent_rejected(self):
        # covers: R13
        p = self.parent_rows()
        code, out = self.env.run(*p, derived("d1", "92.8%", "lower", 171, 177, ["zz"]))
        self.assertEqual(code, 2, out)
        self.assertIn("REJECT d1", out)

    def test_only_derived_pulls_in_parents(self):
        # covers: R14
        p = self.parent_rows()
        code, out = self.env.run(
            *p, derived("d1", "92.8%", "lower", 171, 177, ["p1"]), extra=["--only", "d1"]
        )
        self.assertEqual(code, 0, out)
        self.assertIn("claims reproduced 2/2", out)


class CloneTests(unittest.TestCase):
    """The clone path, with git replaced by a fake so no network is touched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "claims.tsv")
        with open(self.path, "w") as fh:
            fh.write(HEADER + row("a1", "python3 ok.py", "cases: 3/3 match"))

    def fake_git(self, head):
        calls = []

        def fake(argv, **kwargs):
            calls.append(list(argv))
            out = head + "\n" if "rev-parse" in argv else ""
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

        return calls, fake

    def test_clone_steps_are_shallow_and_pinned(self):
        # covers: R16
        calls, fake = self.fake_git(GOOD)
        with mock.patch.object(verify.subprocess, "run", fake):
            verify.clone_pinned("org/fixture", GOOD, "dest")
        self.assertEqual(calls[0], ["git", "init", "-q", "dest"])
        self.assertEqual(
            calls[1],
            ["git", "-C", "dest", "fetch", "-q", "--depth", "1", "https://github.com/org/fixture", GOOD],
        )
        self.assertEqual(calls[2], ["git", "-C", "dest", "checkout", "-q", "FETCH_HEAD"])
        self.assertIn("rev-parse", calls[3])

    def test_clone_hash_mismatch_fails_row(self):
        # covers: R16
        calls, fake = self.fake_git("f" * 40)
        with mock.patch.object(verify.subprocess, "run", fake):
            with self.assertRaises(RuntimeError):
                verify.clone_pinned("org/fixture", GOOD, "dest")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = verify.main(["--manifest", self.path])
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("FAIL a1 clone failed", out.getvalue())
        self.assertIn("claims reproduced 0/1", out.getvalue())

    def test_clone_uses_fresh_temp_dir(self):
        # covers: R16
        seen = []

        def fake_clone(repo, commit, dest):
            seen.append((repo, commit, dest))
            os.makedirs(dest)
            with open(os.path.join(dest, "ok.py"), "w") as fh:
                fh.write(SCRIPTS["ok.py"])

        out = io.StringIO()
        with mock.patch.object(verify, "clone_pinned", fake_clone), contextlib.redirect_stdout(out):
            code = verify.main(["--manifest", self.path])
        self.assertEqual(code, 0, out.getvalue())
        (repo, commit, dest), = seen
        self.assertEqual((repo, commit), ("org/fixture", GOOD))
        parent = os.path.dirname(dest)
        self.assertTrue(os.path.basename(parent).startswith("claims-"))
        self.assertEqual(os.path.dirname(os.path.realpath(parent)), os.path.realpath(tempfile.gettempdir()))
        self.assertFalse(os.path.exists(parent))


class MutantRegistryTests(unittest.TestCase):
    def test_mutant_registry_names_real_killing_tests(self):
        # covers: R15
        import mutants  # imported here: the mutant runner copies tests/ without mutants.py

        self.assertGreaterEqual(len(mutants.MUTANTS), 5)
        defined = set()
        for cls in (VerifyTests, DerivedTests, CloneTests):
            defined.update(n for n in dir(cls) if n.startswith("test_"))
        with open(os.path.join(ROOT, "verify.py"), encoding="utf-8") as fh:
            source = fh.read()
        for name, old, new, test in mutants.MUTANTS:
            with self.subTest(mutant=name):
                self.assertEqual(source.count(old), 1)
                self.assertIn(test, defined)


if __name__ == "__main__":
    unittest.main()
