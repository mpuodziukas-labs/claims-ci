claims-ci reruns published figures from pinned public repositories and prints `claims reproduced N/N`.

A reader who doubts a number runs `make verify` and sees each figure reproduced, or sees which one did not. A wrong number in the manifest makes the run exit 1 and names the row.

## Run it

```
make test       # unit tests for the runner
make mutants    # plants faults in the runner; prints mutants killed N/N
make verify     # clones each repo at its pinned commit and reruns every row
```

Needs `python3` (standard library only), `git`, and network access to github.com. Row rd2 runs another repository's test suite, which needs `pytest` installed.

Flags: `--only ID` runs one row, `--manifest PATH` uses another manifest, `--offline DIR` uses repos already cloned under `DIR` and never touches the network, `--timeout SECONDS` sets the per-command limit (default 120).

## How a row is checked

1. The manifest `claims.tsv` has one row per figure: id, figure, repo, commit, command, expected text, label.
2. The repo is cloned shallow at the exact 40 character commit into a fresh temporary directory, and the checked-out hash must equal the pin.
3. The command runs as an argument list with no shell, inside that clone, under a timeout. A command containing a shell metacharacter is rejected.
4. The row passes only if the exit code is 0 and the expected text appears in standard output.
5. Derived rows (the Wilson interval bounds) are computed in `verify.py` from the counts in their parent rows and compared with the stated figure. A derived row fails if a parent row failed.

`SPEC.md` lists each requirement with its oracle. `python3 tools/spec_trace.py --table` maps each requirement to its test, and `make test` fails on any uncovered requirement.

## Rows

| id | figure | label | repo | command |
|---|---|---|---|---|
| p1 | 171/177 | synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 evaluate.py` |
| p2 | 4/107 | synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 evaluate.py` |
| p3 | n=284 | synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 evaluate.py` |
| p4 | $40,832.41 | synthetic | mpuodziukas-labs/cobol-pic-probe | `python3 probe.py` |
| p5 | 47,312 | synthetic | mpuodziukas-labs/cobol-pic-probe | `python3 probe.py` |
| p6 | 6/177 | synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 evaluate.py` |
| p8 | 92.8% | derived | derived | `derive wilson lower 171 177 p1` |
| p9 | 98.4% | derived | derived | `derive wilson upper 171 177 p1` |
| p10 | 1.5% | derived | derived | `derive wilson lower 4 107 p2 p3` |
| p11 | 9.2% | derived | derived | `derive wilson upper 4 107 p2 p3` |
| p12 | 32/32 | synthetic | mpuodziukas-labs/ai-risk-register | `python3 evaluate.py` |
| p13 | 28/28 | synthetic | mpuodziukas-labs/llm-data-boundary | `python3 evaluate.py` |
| p14 | 29/29 | planted mutants | mpuodziukas-labs/llm-data-boundary | `python3 mutants.py` |
| p16 | 24/75 | held-out synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 score_heldout.py` |
| p17 | 3/48 | held-out synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 score_heldout.py` |
| p18 | 95% | held-out synthetic | mpuodziukas-labs/llm-adversarial-gate | `python3 score_heldout.py` |
| rd1 | 7/7 | planted mutants | mpuodziukas-labs/restore-drill-gate | `python3 mutants.py` |
| rd2 | 54 | tests | mpuodziukas-labs/restore-drill-gate | `python3 -m pytest -q` |
| rd3 | 13 | synthetic | mpuodziukas-labs/restore-drill-gate | `python3 evaluate.py` |
| mc1 | 11/11 | synthetic | mpuodziukas-labs/agent-trace-receipts | `python3 evaluate.py` |
| mc2 | 240/240 | synthetic | mpuodziukas-labs/rag-groundedness-gate | `python3 evaluate.py` |
| mc3 | 4/4 | seeded simulation | mpuodziukas-labs/llmops-release-monitor | `python3 evaluate.py` |
| mc4 | 49/49 | synthetic | mpuodziukas-labs/context-injection-firewall | `python3 evaluate.py` |
| mc5 | 16/16 | synthetic | mpuodziukas-labs/context-injection-firewall | `python3 evaluate.py` |

Notes on three rows. p4 states a rounded figure; the command prints `$40,832.40790` and that is the text checked. p18 states the confidence level of the interval, and the checked text is the interval itself. p2 requires the false-negative and false-positive lines together so that the count is read from the overall table and not from a per-slice table.

## Honesty Statement

Every number in this README comes from a command shown above; rerun it to check. Where a check misses, the miss is listed under Limitations, not hidden.

## Limitations

- Every corpus these commands use is synthetic and written for the repositories. None of it is client data, and no row says anything about performance on real traffic.
- The runner checks one thing: at the pinned commit, the command prints the expected text and exits 0. It does not prove that the corpus is representative, that a metric means what a reader assumes, or that the repository code is correct.
- A pinned commit fixes what is checked. Later commits to a repository are not checked until the pin moves.
- A substring match accepts extra output around the expected text. Row rd3 requires a 13 line block to keep that match tight.
- Derived rows check arithmetic only. The counts they use must appear in the parent rows' expected text, and the parent rows must pass in the same run.
- `--offline` does not verify the pin. It exists for tests and for repeat runs on repos already cloned.
- Timing, ordering and the host Python version can change output from a repository. A row that stops matching is a failure to investigate, not a figure to edit.

## Not in the runner

- p15 (47/47 public repositories list Python). It reads the GitHub languages API at run time, so the answer changes when repositories are added or their language data is recomputed, and it cannot be pinned to a commit. Reproduce it with the GitHub API directly.
