#!/usr/bin/env python3
"""Tests for elf_solver: the nine worked levels, the referee's negative
controls, and a real-scale synthetic puzzle.

Run:  python3 test_elf_solver.py
Exit code 0 = all checks pass.
"""
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from elf_solver import ElfSolver, verify, naive_baseline, factorize

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def solve_and_verify(starts, targets, vlimit, expect_max=None):
    solver = ElfSolver(starts, vlimit)
    prog, stats = solver.solve_puzzle(targets)
    ok, msg, n = verify(prog, starts, targets, vlimit)
    return solver, prog, ok, msg, n


# --- The nine worked levels from the competition's introductory guide ---
LEVELS = [
    # (starts, targets, value_limit, known-optimal instructions)
    ([1], [2], 10**6, 1),
    ([1], [3], 10**6, 2),
    ([1], [4], 10**6, 2),
    ([1], [8], 10**6, 3),
    ([1], [16], 10**6, 3),
    ([1], [4, 5], 10**6, 3),
    ([1], [100], 10**6, 5),
    ([3], [30], 10**6, 3),
    ([2], [16, 17, 34], 10**6, 5),
]

print("== worked levels (known optima) ==")
for idx, (starts, targets, vl, opt) in enumerate(LEVELS, 1):
    t0 = time.time()
    _, _, ok, msg, n = solve_and_verify(starts, targets, vl)
    check(f"level {idx} {starts}->{targets} == {opt}",
          ok and n == opt, f"(got {n}, {time.time()-t0:.2f}s, {msg})")

# --- factorisation sanity ---
print("== factorisation ==")
check("factorize 100", factorize(100) == {2: 2, 5: 2})
check("factorize prime 999999999989",
      factorize(999999999989) == {999999999989: 1})
check("factorize 2^40", factorize(2**40) == {2: 40})

# --- referee negative controls: each broken program must be rejected ---
print("== referee negative controls ==")
starts, targets, vl = [1], [100], 10**6
good = [["+", 0, 0, 1], ["+", 1, 0, 2], ["+", 1, 2, 3],
        ["*", 3, 1, 4], ["*", 4, 4, 5]]
ok, _, _ = verify(good, starts, targets, vl)
check("referee accepts the valid 100-program", ok)

bad_div = [["+", 0, 0, 1], ["/", 1, 0, 2]]  # 2/1 ok... use inexact below
bad_div = [["+", 0, 0, 1], ["+", 1, 0, 2], ["/", 2, 1, 3]]  # 3/2 inexact
ok, msg, _ = verify(bad_div, starts, [3], vl)
check("referee rejects inexact division", not ok, f"({msg})")

bad_empty = [["+", 5, 0, 1]]  # r5 empty
ok, msg, _ = verify(bad_empty, starts, targets, vl)
check("referee rejects read of empty register", not ok, f"({msg})")

bad_limit = [["+", 0, 0, 1], ["*", 1, 1, 2], ["*", 2, 2, 3],
             ["*", 3, 3, 4]]  # 256 > limit 100
ok, msg, _ = verify(bad_limit, starts, [256], 100)
check("referee rejects value over value_limit", not ok, f"({msg})")

bad_zero = [["+", 0, 0, 1], ["-", 1, 1, 2]]  # 2-2 = 0
ok, msg, _ = verify(bad_zero, starts, [2], vl)
check("referee rejects zero result", not ok, f"({msg})")

bad_missing = [["+", 0, 0, 1]]  # never produces 100
ok, msg, _ = verify(bad_missing, starts, targets, vl)
check("referee rejects missing target", not ok, f"({msg})")

bad_op = [["^", 0, 0, 1]]
ok, msg, _ = verify(bad_op, starts, targets, vl)
check("referee rejects unknown operator", not ok, f"({msg})")

# --- real-scale synthetic puzzle (shape of the real data) ---
print("== real-scale synthetic puzzle ==")
# Starts/value_limit and the first four targets are the shape shown in a
# published public notebook's worked example of a scored puzzle; the fifth
# target is a synthetic continuation in the same range (not real data).
starts = [631, 889, 1205, 1563]
targets = [100855253734114, 125045864139519, 182343787866257,
           203095089825738, 234112165678129]
vl = 1445817928925762
t0 = time.time()
solver, prog, ok, msg, n = solve_and_verify(starts, targets, vl)
dt = time.time() - t0
base = naive_baseline(starts, targets, vl)
check("real-scale puzzle verifies", ok, f"({msg})")
check("solver beats naive binary baseline",
      ok and n < base, f"(solver {n} vs naive {base})")
check("program within register limit", len(prog) <= 4096, f"({n})")
print(f"  info real-scale: {n} instr vs naive {base} "
      f"({100.0*(base-n)/base:.1f}% saved) in {dt:.1f}s; "
      f"pool size {len(solver.pool)}, 1 in pool: {1 in solver.pool}")

# --- register-pressure regression (eviction path) ---
print("== register pressure / eviction regression ==")
# 8 large targets from the same starts: live values exceed 48 registers,
# so _emit must evict.  An earlier _evict bug handed out a register that
# was still listed as free, double-allocating it and silently destroying
# a live value (a target then never appeared in any register).
starts = [631, 889, 1205, 1563]
targets = [100855253734114, 125045864139519, 182343787866257,
           203095089825738, 234112165678129, 98765432109876,
           55555555555555, 123456789012345]
vl = 1445817928925762
t0 = time.time()
solver, prog, ok, msg, n = solve_and_verify(starts, targets, vl)
check("8-target puzzle verifies under register pressure", ok, f"({msg})")
print(f"  info 8-target: {n} instr in {time.time()-t0:.1f}s")

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
