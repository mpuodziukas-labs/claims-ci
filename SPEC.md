# SPEC: claims-ci

claims-ci reruns published numbers from pinned public repositories and prints `claims reproduced N/N`, so a reader can check each figure instead of trusting it.

## Problem

A number in a document is a claim until someone reruns it. Reruns drift: a repository moves on, a command changes, a figure is retyped by hand. The runner pins each claim to a commit, a command and an expected text, and fails loudly and by row name when any of the three stops agreeing.

## Non-goals

- It does not prove that a corpus is representative or that a metric means what a reader assumes.
- It does not prove that the code in a pinned repository is correct.
- It does not check commits after the pin.
- It does not verify figures that cannot be pinned to a commit (see Limits).

## Requirements

Each requirement has one ID and names the command whose output decides it. A test covers a requirement with the tag `covers:` followed by its ID in a comment or docstring. Tests live in `tests/`. The mutation check for the runner is `mutants.py`, which plants faults in `verify.py` and requires the named test to fail on each.

- **R1** A run where every row passes prints one `PASS id figure` line per row, then `claims reproduced N/N`, and exits 0. Oracle: `python3 -m unittest discover -s tests -k test_all_pass_prints_count_and_exits_zero` prints `Ran 1 test`.
- **R2** A row whose command output lacks the expected text fails, the line names the row and shows expected and got, the total shows the shortfall, and the exit code is 1. Oracle: `python3 -m unittest discover -s tests -k test_planted_wrong_value_fails_and_names_row` prints `Ran 1 test`.
- **R3** A command that exits non-zero fails, even if the expected text was printed. Oracle: `python3 -m unittest discover -s tests -k test_nonzero_exit_fails` prints `Ran 1 test`.
- **R4** A command that runs past `--timeout` fails. Oracle: `python3 -m unittest discover -s tests -k test_timeout_fails` prints `Ran 1 test`.
- **R5** A non-derived row needs a full 40 character lowercase hex commit. A short, empty, uppercase, non-hex or over-long value rejects the manifest with exit 2 and no count line. Oracle: `python3 -m unittest discover -s tests -k test_short_commit_rejected -k test_missing_commit_rejected -k test_uppercase_or_nonhex_commit_rejected` prints `Ran 3 tests`.
- **R6** A command containing a shell metacharacter rejects the manifest with exit 2. Oracle: `python3 -m unittest discover -s tests -k test_shell_metacharacters_rejected` prints `Ran 1 test`.
- **R7** Commands run as an argument list with no shell, with the clone directory as working directory. Oracle: `python3 -m unittest discover -s tests -k test_command_runs_inside_clone_dir_without_shell` prints `Ran 1 test`.
- **R8** `--offline DIR` uses `DIR/<repo name>` and never clones or opens a network connection. A missing directory fails the row. Oracle: `python3 -m unittest discover -s tests -k test_offline_never_touches_network -k test_offline_missing_repo_fails` prints `Ran 2 tests`.
- **R9** `--only ID` runs one row. An unknown id exits 2. Oracle: `python3 -m unittest discover -s tests -k test_only_selects_one_row -k test_only_unknown_id_fails` prints `Ran 2 tests`.
- **R10** An empty manifest or a row with the wrong column count is rejected with exit 2. A zero-row run never reports success. Oracle: `python3 -m unittest discover -s tests -k test_empty_manifest_fails -k test_wrong_column_count_rejected` prints `Ran 2 tests`.
- **R11** `\n` in the expected column matches a line break, so a multi-line block can be required. Oracle: `python3 -m unittest discover -s tests -k test_multiline_expected_matches_escaped_newline` prints `Ran 1 test`.
- **R12** A derived row computes the Wilson score interval bound (z = 1.959964) from stated counts and compares it, to one decimal, with the stated figure. Oracle: `python3 -m unittest discover -s tests -k test_wilson_bounds_match_known_values -k test_derived_rows_pass -k test_derived_wrong_figure_fails_and_names_row` prints `Ran 3 tests`.
- **R13** A derived row fails if any parent row did not pass in the same run, or if its counts do not appear in the parents' expected text. An unknown parent rejects the manifest. Oracle: `python3 -m unittest discover -s tests -k test_derived_fails_when_parent_fails -k test_derived_counts_must_appear_in_parent -k test_derived_unknown_parent_rejected` prints `Ran 3 tests`.
- **R14** `--only` on a derived row also runs its parents. Oracle: `python3 -m unittest discover -s tests -k test_only_derived_pulls_in_parents` prints `Ran 1 test`.
- **R15** At least 5 code mutants of `verify.py` are each killed by a named test, and the run prints `mutants killed N/N`. Oracle: `python3 mutants.py` prints `mutants killed 15/15`. The registry test `test_mutant_registry_names_real_killing_tests` checks that each mutant target occurs once in `verify.py` and each killing test exists.
- **R16** Without `--offline`, each row is cloned shallow at its pinned commit into a fresh temporary directory, and a checked-out hash that differs from the pin fails the row. Oracle: `python3 -m unittest discover -s tests -k test_clone_steps_are_shallow_and_pinned -k test_clone_hash_mismatch_fails_row -k test_clone_uses_fresh_temp_dir` prints `Ran 3 tests`. These tests replace git with a fake, so the real clone is outside this oracle (see Limits).

## Edge cases

| case | expected | requirement |
|---|---|---|
| manifest with a header and no rows | exit 2, no count line | R10 |
| row with the wrong column count | exit 2, `REJECT` names the row | R10 |
| short or 41 character commit, uppercase hex | exit 2, `REJECT` names the row | R5 |
| command contains a metacharacter | exit 2, `REJECT` names the row | R6 |
| command prints the expected text then exits 3 | `FAIL` with the exit code, counted as failed | R3 |
| command sleeps past `--timeout` | `FAIL` row, run continues | R4 |
| `--offline` directory lacks the repo | `FAIL` row, no clone attempted | R8 |
| `--only` names an unknown id | exit 2, no count line | R9 |
| derived row whose parent failed | `FAIL ... parent ... not verified` | R13 |
| derived counts absent from the parents' expected text | `FAIL` row | R13 |
| checked-out hash differs from the pin | `FAIL ... clone failed` | R16 |

## Failure modes (pre-mortem)

Assume the repository was found misleading six months from now. The likely causes, and the check that prevents each:

| cause | check |
|---|---|
| a requirement is written but no test covers it | `make test` runs `tools/spec_trace.py` and exits 1 on any uncovered requirement or unknown tag |
| a test passes against a broken runner | `make mutants`: each planted fault in `verify.py` is killed by a named test |
| a wrong figure in the manifest goes unnoticed | the row fails by name and the run exits 1 (R2) |
| a zero-row or empty-input run reports success | an empty manifest exits 2 with no count line (R10) |
| a pin drifts to a different commit | the checked-out hash must equal the pin (R16) |
| a derived figure is retyped by hand | it is recomputed from stated counts and must match (R12) |
| unit tests quietly use the network | the offline test makes any socket connect raise (R8) |

## Latency budget

- `make test`: under 10 seconds on a laptop, standard library only (about 2 seconds measured, one run).
- `make mutants`: under 60 seconds (about 10 seconds measured, one run).
- `make verify`: network bound. Each command is limited by `--timeout`, default 120 seconds, and the CI job by 30 minutes.

## Traceability

`python3 tools/spec_trace.py --table` prints the requirement-to-test map. `make test` runs it and fails on any uncovered requirement or unknown tag.

## Limits

- The unit tests replace git with a fake. Cloning from github.com at a pinned commit is exercised only by `make verify`, which needs the network and is not part of `make test`.
- The runner checks one thing: at the pinned commit, the command prints the expected text and exits 0. It does not prove the corpus is representative or the repository code correct.
- Every corpus the rows use is synthetic and written for those repositories. No row says anything about real traffic.
- The mutants show that the listed faults are caught (15/15 planted faults). They do not show that every fault is.
- The README lists further limits of the rows and the one figure left out of the runner.
