# Santa 2026 — The Elf Calculator Solver

A solver for the [Kaggle Santa 2026 competition](https://www.kaggle.com/competitions/santa-2026):
write the shortest arithmetic programs (`+`, `-`, `*`, exact `/`) that build
a list of large target integers from small starting values on a 48-register
machine. Score is the total instruction count over 1,000 puzzles — lower is
better.

## How it works

`elf_solver.py` (standard library only, no network, no GPU) builds each
puzzle's program in three stages:

1. **Small-value beam search.** Starting from the puzzle's starting values,
   a bounded beam search discovers cheap small constants (ideally `1`, `2`,
   `3`, `5`, `10`, …) that later decompositions reuse.
2. **Recursive decomposition.** Each target is split into a product of
   factors (trial division + Pollard–Rho + deterministic Miller–Rabin),
   a sum, an overshoot-and-subtract, or an exact quotient; each part is
   solved recursively with memoisation. A binary addition chain is the
   fallback, so a solution is always found when `1` (or any start value)
   is reachable. Targets are solved smallest-first so small targets join
   the pool of reusable values for the larger ones.
3. **Register allocation.** Expression trees are flattened to instructions
   over 48 registers. Values whose last use has passed are freed, achieved
   targets are evicted first, and values that are still operands of an
   instruction not emitted yet are protected from eviction.

An **independent referee** (`verify`) replays every program under the
official rules — positive results only, exact division, no reads of empty
registers, every intermediate within `value_limit`, at most 4,096
instructions and 128 KiB of program text, every target produced at least
once — and rejects the whole submission if any program breaks a rule.

## Results

| puzzle | targets | solver | naive binary | saved |
|---|---|---|---|---|
| example-shape | 5 | 323 | 349 | 7.4% |
| synthetic-1 | 5 | 286 | 306 | 6.5% |
| synthetic-2 | 5 | 290 | 312 | 7.1% |
| synthetic-3 | 5 | 282 | 311 | 9.3% |
| **total** | **20** | **1181** | **1278** | **7.6%** |

See [BENCHMARK.md](BENCHMARK.md) for the setup. The naive baseline is the
binary addition chain per target with no sharing (credited a free `1`, so
it is a generous baseline). Every solver program was replayed by the
referee and passed. The nine worked examples from the competition's
introductory guide are all solved at their known optima
(`test_elf_solver.py`, 23 checks, all passing).

Why only ~8%? Each real-scale target carries one large prime factor
(~1e9–1e12), so pure factorisation cannot beat the binary method by much:
the large prime itself needs an addition chain of ~40 steps. The solver's
edge comes from sharing subexpressions between targets, reusing small
factors, and overshoot/division shortcuts. Dedicated addition-chain
optimisation for the large prime factor of each target (Brauer-type
search) is the clear next step.

Reference points (public leaderboard, late Nov 2026): best observed score
~125,289 over 1,000 puzzles (~125 per puzzle); official sample submission
1,490,379. A 1,000-puzzle run at ~7–17s per puzzle takes a few hours
single-threaded and parallelises trivially per puzzle.

## Usage

```bash
# 1. Accept the competition rules on Kaggle, then download the data:
#    https://www.kaggle.com/competitions/santa-2026/data
#    (puzzles.csv, practice_puzzles.csv, sample_submission.csv)

# 2. Solve (all puzzles, or --limit N for a smoke run):
python3 elf_solver.py --puzzles puzzles.csv --out submission.csv

# 3. Test:
python3 test_elf_solver.py     # 23 checks, incl. referee negative controls
python3 benchmark.py           # synthetic benchmark -> BENCHMARK.md
```

`submission.csv` has the official format: columns `id,program`, one row
per puzzle, each program a JSON list of `[op, source_i, source_j,
destination]` instructions.

## Files

- `elf_solver.py` — solver, referee, CLI, submission writer
- `test_elf_solver.py` — worked levels, factorisation checks, referee
  negative controls, real-scale synthetic puzzle, register-pressure
  regression
- `benchmark.py` — synthetic benchmark (writes `BENCHMARK.md`)
- `BENCHMARK.md` — benchmark results
- `demo_submission.csv` — one solved example-shape puzzle, showing the
  submission format (not a real submission)
- `SUBMIT.md` — step-by-step submission checklist

## License

MIT
