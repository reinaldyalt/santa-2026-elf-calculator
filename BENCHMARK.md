# Benchmark — Elf Calculator solver

Synthetic puzzles shaped like the real competition data: 4 starting
values (3-4 digits), 5 targets around 1e14, each target carrying one
large prime factor (~1e9-1e12), value_limit ~10x the largest target.
The naive baseline is the binary addition chain per target with no
sharing between targets (and it is credited a free 1, so it is a
generous baseline: a real from-scratch naive program costs more).
Every solver program was replayed by the independent referee in
`elf_solver.py` (`verify`) and passed.

| puzzle | targets | solver | naive | saved | time |
|---|---|---|---|---|---|
| example-shape | 5 | 323 | 349 | 7.4% | 16.3s |
| synthetic-1 | 5 | 286 | 306 | 6.5% | 14.3s |
| synthetic-2 | 5 | 290 | 312 | 7.1% | 6.8s |
| synthetic-3 | 5 | 282 | 311 | 9.3% | 6.0s |
| **total** | 20 | **1181** | **1278** | **7.6%** | 43.5s |

## Reading the numbers

Each target carries one large prime factor, so pure factorisation
cannot beat the binary method by much: the large prime itself needs
an addition chain of ~40 steps. The solver's edge comes from sharing
subexpressions between targets, reusing small factors, and
overshoot-and-subtract / exact-division shortcuts. Further gains
would need dedicated addition-chain optimisation for the large prime
factor of each target (Brauer-type search) -- see README.

Reference points from the public leaderboard (late Nov 2026): the
best observed score is ~125,289 instructions over 1,000 puzzles
(~125 per puzzle); the official sample submission is 1,490,379.
A 1,000-puzzle run at ~13s per puzzle takes ~3.5 hours single
threaded on this VM; it parallelises trivially per puzzle.

