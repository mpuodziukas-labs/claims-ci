import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "spec_trace.py")


def run(*args):
    return subprocess.run([sys.executable, TOOL, *args], cwd=ROOT, capture_output=True, text=True, timeout=60)


class SpecTraceTests(unittest.TestCase):
    def test_every_requirement_is_covered(self):
        proc = run("SPEC.md", "tests")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertRegex(proc.stdout, r"spec-trace: GREEN requirements covered (\d+)/\1\n")

    def test_checker_selftest_passes(self):
        proc = run("--selftest")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
