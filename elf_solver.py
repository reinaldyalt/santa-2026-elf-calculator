#!/usr/bin/env python3
"""Elf Calculator solver for Kaggle Santa 2026.

Builds short arithmetic programs (+, -, *, exact /) that produce a list of
target integers from a list of starting values on a 48-register machine.

Method
------
1. Small-value beam search from the starting values.  It discovers cheap
   small constants (ideally 1, 2, 3, 5, 10, ...) that later decompositions
   reuse for free.
2. Per-target recursive decomposition with memoisation.  A target is split
   into a product of factors, a sum, an overshoot-minus, or an exact
   quotient; each part is solved recursively.  The cheapest decomposition
   wins.  A binary addition-chain fallback guarantees a solution whenever
   1 (or any start value) is reachable.
3. Targets are solved smallest-first so small targets join the pool of
   reusable values for the larger ones.  Expression trees are flattened to
   instructions with register allocation over 48 registers; values whose
   last use has passed are freed, achieved targets are evicted first.

An independent referee (``verify``) replays a program under the official
rules: positive results only, exact division, no reads of empty registers,
every intermediate within ``value_limit``, at most 4096 instructions and
128 KiB of program text, every target produced at least once.

Standard library only.  No network access, no GPU, no Kaggle quota used.
"""

import csv
import json
import math
import random
import sys

N_REGISTERS = 48
MAX_INSTRUCTIONS = 4096
MAX_PROGRAM_BYTES = 128 * 1024

OPS = ("+", "-", "*", "/")


# --------------------------------------------------------------------------
# Arithmetic helpers
# --------------------------------------------------------------------------

def _is_prime(n):
    """Deterministic Miller-Rabin for n < 2**64."""
    if n < 2:
        return False
    small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for p in small:
        if n % p == 0:
            return n == p
    d = n - 1
    r = 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for a in (2, 325, 9375, 28178, 450775, 9780504, 1795265022):
        if a % n == 0:
            continue
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _pollard_rho(n, rng):
    if n % 2 == 0:
        return 2
    if n % 3 == 0:
        return 3
    while True:
        c = rng.randrange(1, n)
        x = rng.randrange(n)
        y = x
        d = 1
        while d == 1:
            x = (x * x + c) % n
            y = (y * y + c) % n
            y = (y * y + c) % n
            d = math.gcd(abs(x - y), n)
        if d != n:
            return d


def factorize(n, rng=None):
    """Return {prime: exponent} for n >= 1."""
    rng = rng or random.Random(12345)
    out = {}
    if n <= 1:
        return out
    # Trial division up to 10_000 first (fast path for smooth numbers).
    d = 2
    while d <= 10_000 and d * d <= n:
        while n % d == 0:
            out[d] = out.get(d, 0) + 1
            n //= d
        d += 1 if d == 2 else 2
    if n == 1:
        return out
    stack = [n]
    while stack:
        m = stack.pop()
        if _is_prime(m):
            out[m] = out.get(m, 0) + 1
        else:
            f = _pollard_rho(m, rng)
            stack.append(f)
            stack.append(m // f)
    return out


def divisors_from_factors(factors):
    """All divisors of n given its prime factorisation, as a sorted list."""
    divs = [1]
    for p, e in factors.items():
        cur = []
        mul = 1
        for _ in range(e + 1):
            cur.extend(d * mul for d in divs)
            mul *= p
        divs = cur
    return sorted(divs)


def binary_chain_expr(v, one_expr):
    """Expression building v from 1 by doubling + adding (binary method).

    Cost is floor(log2 v) + popcount(v) - 1 instructions.
    one_expr is the expression node holding the value 1.
    """
    if v == 1:
        return one_expr
    bits = bin(v)[3:]  # skip '0b1'
    expr = one_expr
    for b in bits:
        expr = mk("+", expr, expr)  # double
        if b == "1":
            expr = mk("+", expr, one_expr)
    return expr


# --------------------------------------------------------------------------
# Expression nodes
# --------------------------------------------------------------------------
# A node is ("start", value) | (op, left, right, value); see mk().



def mk(op, left, right):
    """Build an op node, computing and storing its value at construction.

    Expression trees share subtrees by reference (the binary chain doubles
    the same node), so values must be O(1) to read: hashing or walking a
    shared tree is exponential.  Op nodes are 4-tuples (op, l, r, value);
    start nodes are ("start", value).
    """
    a, b = val(left), val(right)
    if op == "+":
        v = a + b
    elif op == "-":
        v = a - b
    elif op == "*":
        v = a * b
    else:
        assert b != 0 and a % b == 0, "inexact division in mk"
        v = a // b
    return (op, left, right, v)


def val(node):
    return node[1] if node[0] == "start" else node[3]


def eval_expr(node):
    """Value of an expression node (O(1): stored at construction)."""
    return val(node)


def expr_cost(node, solver, free_values):
    """Instructions this tree would add, given values already available.

    Values in ``free_values`` (starts + already-solved targets) cost 0.
    Other pool values cost their known build cost (``pool_cost``), counted
    once per distinct value.  Anything else costs 1 per fresh node.

    The accounting follows emission order (post-order, left child first):
    a value is free only if an earlier, independent subtree already built
    it.  A child that happens to share its parent's value is NOT free --
    the parent does not exist yet when the child is built.  (An earlier
    version deduped by value globally and scored phantom decompositions
    such as 99 = 198 - 99 as nearly free; the emitted programs were far
    longer than the estimate.)
    """
    done = set(free_values)

    def mark_subtree(n):
        stack = [n]
        while stack:
            x = stack.pop()
            if x[0] == "start":
                continue
            done.add(eval_expr(x))
            stack.append(x[1])
            stack.append(x[2])

    def rec(n):
        if n[0] == "start":
            return 0
        v = eval_expr(n)
        if v in done:
            return 0
        if v in solver.pool:
            c = solver.pool_cost.get(v, 0)
            mark_subtree(n)
            return c
        c = 1 + rec(n[1]) + rec(n[2])
        done.add(v)
        return c

    return rec(node)


# --------------------------------------------------------------------------
# Solver
# --------------------------------------------------------------------------

class ElfSolver:
    def __init__(self, starts, value_limit, beam_cap=200_000,
                 beam_depth=6, beam_width=3000, node_budget=12000):
        self.starts = list(starts)
        self.value_limit = value_limit
        self.beam_cap = beam_cap
        self.beam_depth = beam_depth
        self.beam_width = beam_width
        self.node_budget = node_budget
        self.max_depth = 7
        self.nodes_used = 0
        self.rng = random.Random(20261128)
        # pool: value -> cheapest expression node known (not yet emitted)
        self.pool = {s: ("start", s) for s in self.starts}
        self.pool_cost = {s: 0 for s in self.starts}
        self._memo = {}
        self._free_values = set(self.starts)  # already in registers: cost 0
        self._build_small_pool()

    # -- small-value beam -------------------------------------------------
    def _build_small_pool(self):
        """Beam search for cheap small values (<= beam_cap)."""
        frontier = dict(self.pool)  # value -> expr
        for _depth in range(self.beam_depth):
            cands = {}  # value -> (cost, expr)
            vals = sorted(frontier)
            # Partners are bounded: starts + the cheapest small pool
            # values.  Pairing the whole pool with itself would explode.
            partners = sorted(
                set(self.starts) | {v for v in self.pool if v <= 4096},
                key=lambda v: (self.pool_cost.get(v, 99), v),
            )[:256]
            for a in vals:
                for b in partners:
                    for op, x, y, v in _combine(a, b, self.beam_cap):
                        if v <= 0 or v in self.pool:
                            continue
                        cost = self.pool_cost[a] + self.pool_cost[b] + 1
                        old = cands.get(v)
                        if old is None or cost < old[0]:
                            cands[v] = (cost, mk(op, self.pool[x],
                                                self.pool[y]))
                    if len(cands) > 4 * self.beam_width:
                        break
                if len(cands) > 4 * self.beam_width:
                    break
            if not cands:
                break
            # Keep the cheapest beam_width candidates.
            ranked = sorted(cands.items(), key=lambda kv: (kv[1][0], kv[0]))
            new_frontier = {}
            for v, (cost, expr) in ranked[: self.beam_width]:
                if v not in self.pool:
                    self.pool[v] = expr
                    self.pool_cost[v] = cost
                    new_frontier[v] = expr
            frontier = new_frontier

    # -- recursive target solver ------------------------------------------
    def solve_value(self, v, depth=0):
        """Cheapest expression node for v (memoised per puzzle state)."""
        if v in self._memo:
            return self._memo[v]
        self.nodes_used += 1
        if self.nodes_used > self.node_budget or depth > self.max_depth:
            return self._fallback(v, depth)
        if v <= 0 or v > self.value_limit:
            raise ValueError(f"value {v} out of range")
        best = None  # (cost, node)
        best_cost = None

        def consider(node):
            nonlocal best, best_cost
            if node is None:
                return
            if eval_expr(node) != v:
                return
            c = expr_cost(node, self, self._free_values)
            if best_cost is None or c < best_cost:
                best, best_cost = node, c

        # Seed with the known construction, if any.  A value already in
        # registers is free and needs no search; otherwise the beam's
        # construction may still lose to a route through a target solved
        # earlier (e.g. 5 = 4 + 1 once 4 is free), so keep searching.
        if v in self.pool:
            node = self.pool[v]
            if v in self._free_values:
                self._memo[v] = node
                return node
            consider(node)

        # 1) Factorisation: v = d * (v//d).
        try:
            divs = divisors_from_factors(factorize(v, self.rng))
        except Exception:
            divs = []
        for d in divs:
            if d <= 1 or d >= v:
                continue
            other = v // d
            if other == 1:
                continue
            if d > 10**7 and other > 10**7:
                continue  # both huge: recursion rarely pays
            try:
                nd = self.solve_value(d, depth + 1)
                no = self.solve_value(other, depth + 1)
                consider(mk("*", nd, no))
            except ValueError:
                continue
            if best_cost is not None and best_cost <= 3:
                break

        # 2) Sum with a pool value: v = a + (v - a).
        if best_cost is None or best_cost > 2:
            for a in self._sum_candidates(v):
                b = v - a
                if b <= 0:
                    continue
                try:
                    na = self.solve_value(a, depth + 1)
                    nb = self.solve_value(b, depth + 1)
                    consider(mk("+", na, nb))
                except ValueError:
                    continue

        # 3) Overshoot and subtract: v = (v + b) - b, b small/pool.
        if best_cost is None or best_cost > 2:
            for b in self._small_pool_values(64):
                a = v + b
                if a > self.value_limit:
                    continue
                try:
                    na = self.solve_value(a, depth + 1)
                    nb = self.solve_value(b, depth + 1)
                    consider(mk("-", na, nb))
                except ValueError:
                    continue

        # 4) Exact division: v = (v * b) / b, b small/pool.
        if best_cost is None or best_cost > 2:
            for b in self._small_pool_values(32):
                if b <= 1:
                    continue
                a = v * b
                if a > self.value_limit:
                    continue
                try:
                    na = self.solve_value(a, depth + 1)
                    nb = self.solve_value(b, depth + 1)
                    consider(mk("/", na, nb))
                except ValueError:
                    continue

        # 5) Multiply-add from a start: v = s*q + r.
        if best_cost is None or best_cost > 3:
            for s in self.starts:
                if s <= 1 or s >= v:
                    continue
                q, r = divmod(v, s)
                if q <= 1:
                    continue
                try:
                    nq = self.solve_value(q, depth + 1)
                    ns = self.pool[s]
                    prod = mk("*", ns, nq)
                    if r == 0:
                        consider(prod)
                    else:
                        nr = self.solve_value(r, depth + 1)
                        consider(mk("+", prod, nr))
                except ValueError:
                    continue

        if best is None:
            best = self._fallback(v, depth)
        self._memo[v] = best
        return best

    def _fallback(self, v, depth=0):
        """Binary addition chain from 1 if present, else divmod from a start."""
        if 1 in self.pool:
            return binary_chain_expr(v, self.pool[1])
        s = min(self.starts)
        if v == s:
            return self.pool[s]
        if v < s:
            # v smaller than every start: difference of two pool values.
            for a in self.pool:
                if a - v in self.pool and a != a - v:
                    return mk("-", self.pool[a], self.pool[a - v])
            raise ValueError(f"cannot build small value {v}")
        # v = s*q + r with q < v: terminates in O(log) steps.
        q, r = divmod(v, s)
        prod = mk("*", self.pool[s], self.solve_value(q, depth + 1))
        if r == 0:
            return prod
        return mk("+", prod, self.solve_value(r, depth + 1))

    def _sum_candidates(self, v):
        """Pool values worth trying as the `a` in v = a + (v - a)."""
        cands = set()
        for a in self.pool:
            if 0 < a < v:
                cands.add(a)
                if len(cands) > 400:
                    break
        # Prefer: values close to v/2, divisors-ish, and cheap values.
        scored = sorted(
            cands,
            key=lambda a: (abs(a - v // 2), self.pool_cost.get(a, 99), a),
        )
        return scored[:12]

    def _small_pool_values(self, cap):
        return sorted(a for a in self.pool if 1 < a <= cap)[:cap]

    # -- whole puzzle ------------------------------------------------------
    def solve_puzzle(self, targets):
        """Return (program, stats): program is a list of [op, i, j, d]."""
        self._memo = {}
        program = []
        emitted = {}   # value -> register holding it right now
        free_regs = list(range(len(self.starts), N_REGISTERS))
        achieved = set()
        stats = {"targets": list(targets), "per_target": []}
        for t in sorted(targets):
            node = self.solve_value(t)
            before = len(program)
            self._emit(node, program, emitted, free_regs, achieved)
            # The target must sit in a register at some point; _emit
            # guarantees the root value is materialised.
            achieved.add(t)
            # After the target has appeared, its register may be reused.
            stats["per_target"].append((t, len(program) - before))
            # Refresh memo: new pool value (the target) is now free to use.
            self.pool[t] = node
            self.pool_cost[t] = 0
            self._free_values.add(t)
            self._memo = {}
        stats["total_instructions"] = len(program)
        return program, stats

    def _emit(self, node, program, emitted, free_regs, achieved,
              protected=frozenset()):
        """Emit instructions for node; return register holding its value.

        ``protected`` holds values that are operands of instructions not
        emitted yet (an ancestor's already-emitted child): eviction must
        never pick them.  An earlier version evicted freely, so emitting a
        right subtree could destroy the left child's register while the
        parent instruction still needed it -- programs then computed wrong
        values (a target never appeared in any register).
        """
        v = eval_expr(node)
        if v in emitted:
            return emitted[v]
        if node[0] == "start":
            reg = self.starts.index(v)
            emitted[v] = reg
            return reg
        op, left, right = node[0], node[1], node[2]
        ri = self._emit(left, program, emitted, free_regs, achieved,
                        protected)
        rj = self._emit(right, program, emitted, free_regs, achieved,
                        protected | {eval_expr(left)})
        # Allocate a destination register.
        if free_regs:
            rd = free_regs.pop(0)
            assert rd not in emitted.values(), "register double-allocated"
        else:
            rd = self._evict(emitted, free_regs, achieved, protected)
        program.append([op, ri, rj, rd])
        emitted[v] = rd
        return rd

    def _evict(self, emitted, free_regs, achieved, protected=frozenset()):
        """Free a register by evicting a value that already served.

        Never evicts a ``protected`` value (an operand of an instruction
        not emitted yet) or a start value.  The returned register is
        removed from ``free_regs`` as well: an earlier version returned a
        still-listed free register, so the same register was later handed
        out twice -- the second write silently destroyed a value
        ``emitted`` still claimed was live.
        """
        cands = [val for val in emitted
                 if val not in self.starts and val not in protected]
        # Prefer achieved targets (they already appeared once: job done).
        achieved_cands = [val for val in cands if val in achieved]
        pool = achieved_cands or cands
        if not pool:
            raise RuntimeError("out of registers with nothing evictable")
        victim = max(pool)  # largest value first: least likely reusable
        del emitted[victim]
        # Reuse the victim's register number next; recover it by tracking
        # registers in use.
        used = set(emitted.values())
        for r in range(len(self.starts), N_REGISTERS):
            if r not in used:
                if r in free_regs:
                    free_regs.remove(r)
                return r
        raise RuntimeError("register accounting error")


def _combine(a, b, cap):
    """(op, x, y, value) results of combining a and b within (0, cap].

    x, y are the operands IN ORDER: for subtraction the larger comes
    first, for division the dividend comes first.  (An earlier version
    returned only (op, value), so a swapped division built a/b when the
    value was b/a -- and mk() rightly refused the inexact division.)
    """
    out = []
    if a + b <= cap:
        out.append(("+", a, b, a + b))
    if a != b:
        out.append(("-", max(a, b), min(a, b), abs(a - b)))
    if a * b <= cap:
        out.append(("*", a, b, a * b))
    if b != 0 and a % b == 0:
        out.append(("/", a, b, a // b))
    if a != 0 and b % a == 0:
        out.append(("/", b, a, b // a))
    return out


# --------------------------------------------------------------------------
# Referee (independent verification under the official rules)
# --------------------------------------------------------------------------

def verify(program, starts, targets, value_limit,
           n_registers=N_REGISTERS):
    """Replay a program.  Return (ok, message, instructions_used)."""
    if len(program) > MAX_INSTRUCTIONS:
        return False, f"too many instructions: {len(program)}", len(program)
    cell = json.dumps(program, separators=(",", ":"))
    if len(cell.encode()) > MAX_PROGRAM_BYTES:
        return False, "program text over 128 KiB", len(program)
    regs = [None] * n_registers
    for i, s in enumerate(starts):
        regs[i] = s
    seen = set(starts)
    for step, ins in enumerate(program):
        if not (isinstance(ins, (list, tuple)) and len(ins) == 4):
            return False, f"step {step}: malformed {ins}", len(program)
        op, i, j, d = ins
        if op not in OPS:
            return False, f"step {step}: bad op {op!r}", len(program)
        for x in (i, j, d):
            if not isinstance(x, int) or isinstance(x, bool):
                return False, f"step {step}: bad register {x!r}", len(program)
            if not 0 <= x < n_registers:
                return False, f"step {step}: register {x} out of range", len(program)
        if regs[i] is None or regs[j] is None:
            return False, f"step {step}: read of empty register", len(program)
        a, b = regs[i], regs[j]
        if op == "+":
            v = a + b
        elif op == "-":
            v = a - b
        elif op == "*":
            v = a * b
        else:
            if b == 0 or a % b != 0:
                return False, f"step {step}: inexact division", len(program)
            v = a // b
        if v <= 0 or v > value_limit:
            return False, f"step {step}: value {v} out of range", len(program)
        regs[d] = v
        seen.add(v)
    missing = [t for t in targets if t not in seen]
    if missing:
        return False, f"targets never produced: {missing[:5]}", len(program)
    return True, "ok", len(program)


# --------------------------------------------------------------------------
# Naive baseline (binary addition chain per target, no sharing)
# --------------------------------------------------------------------------

def naive_baseline(starts, targets, value_limit):
    """Independent binary-method program per target; returns (program, n).

    Builds each target from 1 (or from the smallest start via repeated
    addition when 1 is unavailable) with no reuse between targets.
    """
    total = 0
    for t in targets:
        # Binary method from 1: doublings + adds.
        bits = bin(t)[2:]
        n = (len(bits) - 1) + (bits.count("1") - 1)
        total += max(n, 1)
    return total


def write_submission(rows, path):
    """rows: list of (id, program).  Writes the official CSV format."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid, prog in rows:
            cell = json.dumps(prog, separators=(",", ":"))
            assert len(prog) <= MAX_INSTRUCTIONS
            assert len(cell.encode()) <= MAX_PROGRAM_BYTES
            w.writerow([pid, cell])


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Elf Calculator solver")
    ap.add_argument("--puzzles", help="puzzles.csv (id,starting_values,"
                    "targets,value_limit,...)")
    ap.add_argument("--out", default="submission.csv")
    ap.add_argument("--limit", type=int, default=0,
                    help="solve only the first N puzzles (0 = all)")
    args = ap.parse_args(argv)
    if not args.puzzles:
        ap.error("--puzzles is required")
    rows = []
    total = 0
    with open(args.puzzles, newline="") as f:
        reader = csv.DictReader(f)
        puzzles = list(reader)
    if args.limit:
        puzzles = puzzles[: args.limit]
    for row in puzzles:
        starts = json.loads(row["starting_values"])
        targets = json.loads(row["targets"])
        vlimit = int(row["value_limit"])
        solver = ElfSolver(starts, vlimit)
        prog, stats = solver.solve_puzzle(targets)
        ok, msg, _ = verify(prog, starts, targets, vlimit)
        if not ok:
            print(f"{row['id']}: INVALID: {msg}", file=sys.stderr)
            sys.exit(1)
        total += len(prog)
        rows.append((row["id"], prog))
        print(f"{row['id']}: {len(prog)} instr, targets={len(targets)}")
    write_submission(rows, args.out)
    print(f"TOTAL: {total} instructions over {len(rows)} puzzles -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
