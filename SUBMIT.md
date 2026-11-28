# SUBMIT — Santa 2026 Elf Calculator

Competition: https://www.kaggle.com/competitions/santa-2026
Prize: $50,000. Entry (new entrant) deadline: **21 Jan 2027 23:59 UTC**.
Final submission deadline: **28 Jan 2027 23:59 UTC**.
Max 100 submissions/day, teams up to 5. No entry fee, not invitation-only.

## Status (28 Nov 2026)

- Solver built, tested (23/23 checks pass), benchmarked (7.6% better than
  the naive binary baseline on synthetic real-scale puzzles).
- Repo: https://github.com/reinaldyalt/santa-2026-elf-calculator
- **BLOCKED on one browser step:** the Kaggle account has not accepted the
  competition rules yet, so the API refuses all downloads with 403
  "You must accept this competition's rules before you'll be able to
  download files." API accept-rules endpoints return 404; there is no
  API/CLI way around it.

## Steps

### 1. Accept the rules (browser, 1 minute, human)

1. Open https://www.kaggle.com/competitions/santa-2026 (logged in as the
   Kaggle account).
2. Click **Join Competition** / **I Understand and Accept** on the rules.
3. Verify: the API download below must stop returning 403.

### 2. Download the data (terminal, no browser needed after step 1)

```bash
mkdir -p ~/workspace/tmp-check/santa
cd ~/workspace/tmp-check/santa
export KAGGLE_TOKEN=$(cat ~/.kaggle/access_token)   # never print it
for f in puzzles.csv practice_puzzles.csv sample_submission.csv; do
  curl -s -H "Authorization: Bearer $KAGGLE_TOKEN" \
    -o "$f" "https://www.kaggle.com/api/v1/competitions/data/download/santa-2026/$f"
done
ls -la   # puzzles.csv ~416 KB, practice ~88 KB, sample ~21 MB
```

### 3. Solve (background, a few hours for all 1,000 puzzles)

```bash
cd ~/bounty/asta/santa
nohup python3 elf_solver.py --puzzles ~/workspace/tmp-check/santa/puzzles.csv \
  --out submission.csv > solve.log 2>&1 &
# ~7-17s per puzzle single-threaded; parallelise by splitting puzzles.csv
# into shards and running one process per shard, then concatenating rows.
```

The solver verifies every program with its built-in referee before
writing the file; if any program is invalid it exits non-zero and writes
nothing.

### 4. Submit

Option A — browser upload: competition page → **Late Submission** /
**Submit Predictions** → upload `submission.csv`.

Option B — CLI (fixed 28 Nov 2026: the system `kaggle` CLI is broken,
but a working CLI 2.2.5 lives in a venv at
`~/workspace/tmp-check/kaggle-venv/bin/kaggle`; it authenticates with
`KAGGLE_USERNAME=yusufjuliantoalt` + `KAGGLE_KEY` = contents of
`~/.kaggle/access_token`, verified working for `competitions list` and
`kernels list --mine`):

```bash
export KAGGLE_USERNAME=yusufjuliantoalt
export KAGGLE_KEY=$(cat ~/.kaggle/access_token)   # never print it
~/workspace/tmp-check/kaggle-venv/bin/kaggle competitions submit \
  -c santa-2026 -f submission.csv \
  -m "elf-calculator solver, referee-verified"
```

### 5. Check the score

Leaderboard on the competition page shows the total instruction count
(lower is better). Public reference points (late Nov 2026): best ~125,289;
sample submission 1,490,379. If the score is far above the solver's local
total, a program was probably rejected — check `solve.log` and re-verify
with `verify()` in `elf_solver.py`.

## If the score is not competitive

The current solver is ~8% better than the naive binary baseline on
synthetic puzzles; the leaders are far ahead of that. Before the 28 Jan
deadline, the highest-value improvement is addition-chain optimisation
for the large prime factor inside each target (Brauer-type search), plus
reusing public program banks as a starting portfolio is NOT recommended
(rules restrict redistribution of other entrants' programs; this solver
is original work).
