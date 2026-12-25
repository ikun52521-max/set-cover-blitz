"""Exact minimum set cover, tuned for least CPU.

Reads the single batch file in the input directory and writes one
answer per instance (fewest subsets covering the universe, or -1)
to the matching file in the output directory.
"""

import os
import sys
from math import ceil

sys.setrecursionlimit(10000)

BIT = [1 << i for i in range(64)]


def solve_one(universe, subsets):
    """Return the size of a smallest cover, or -1 if none exists."""
    if universe == 0:
        return 0
    full = (1 << universe) - 1
    union = 0
    for s in subsets:
        union |= s
    if union != full:
        return -1

    # Drop empty and duplicate subsets, then any subset contained in a
    # strictly larger one (it can never beat the larger one in a cover
    # counted by number of subsets).  Sorting by size first means each
    # subset only has to be checked against larger kept subsets.
    uniq = list({s for s in subsets if s})
    uniq.sort(key=lambda s: -s.bit_count())
    sets = []
    larger = []
    group = []
    prev_size = None
    for s in uniq:
        size = s.bit_count()
        if prev_size is not None and size < prev_size:
            larger.extend(group)
            group = []
        prev_size = size
        if larger and any(s | t == t for t in larger):
            continue
        sets.append(s)
        group.append(s)
    if sets[0] == full:
        return 1

    # elem[e]: subsets covering e, largest first; deg[e]: how many.
    elem = [[] for _ in range(universe)]
    elem_idx = [[] for _ in range(universe)]
    deg = [0] * universe
    for si, s in enumerate(sets):
        m = s
        while m:
            b = m & -m
            e = b.bit_length() - 1
            deg[e] += 1
            elem[e].append(s)
            elem_idx[e].append(si)
            m ^= b
    max_size = sets[0].bit_count()
    lower = (universe + max_size - 1) // max_size
    # Fractional-packing (LP dual) lower bound.  Weights w[e] >= 0 with
    # sum of w over every subset <= 1 imply any cover of a set of
    # elements needs at least the total weight of those elements.
    # Start from w[e] = 1 / (largest subset holding e), which is
    # feasible, then raise weights greedily (coordinate ascent) in two
    # orders and keep the better vector.
    base_w = [1.0 / elem[e][0].bit_count() for e in range(universe)]
    base_sums = [0.0] * len(sets)
    for si, s in enumerate(sets):
        m = s
        total = 0.0
        while m:
            b = m & -m
            total += base_w[b.bit_length() - 1]
            m ^= b
        base_sums[si] = total
    weight = base_w
    weight_total = sum(base_w)
    orders = (
        sorted(range(universe), key=lambda e: deg[e]),
        sorted(range(universe), key=lambda e: -base_w[e]),
    )
    for order in orders:
        w = base_w[:]
        sums = base_sums[:]
        for e in order:
            delta = 1.0
            for si in elem_idx[e]:
                slack = 1.0 - sums[si]
                if slack < delta:
                    delta = slack
            if delta > 1e-12:
                w[e] += delta
                for si in elem_idx[e]:
                    sums[si] += delta
        total = sum(w)
        if total > weight_total:
            weight_total = total
            weight = w
    lower = max(lower, ceil(weight_total - 1e-9))

    # Packing lower bound: greedily pick elements no two of which share
    # a subset; each such element forces a distinct subset in any cover.
    co = [0] * universe
    for s in sets:
        m = s
        while m:
            b = m & -m
            co[b.bit_length() - 1] |= s
            m ^= b
    rest = full
    packed = 0
    for e in sorted(range(universe), key=lambda e: co[e].bit_count()):
        if rest >> e & 1:
            packed += 1
            rest &= ~co[e]
            if not rest:
                break
    if packed > lower:
        lower = packed
    # Cumulative masks of elements by degree, so the search can pick
    # an uncovered element covered by the fewest subsets (the smallest
    # branching factor) with a few big-int ANDs instead of a scan.
    deg_masks = []
    for d in sorted(set(deg)):
        mask = 0
        for e in range(universe):
            if deg[e] <= d:
                mask |= BIT[e]
        deg_masks.append(mask)

    # prefix[k]: most elements any k subsets can hold (sum of the k
    # largest subset sizes); a counting bound for the search.
    prefix = [0]
    for s in sets:
        prefix.append(prefix[-1] + s.bit_count())

    failed = {}

    def search(uncovered, k, weight_left, elem=elem, deg_masks=deg_masks,
               failed=failed, weight=weight, prefix=prefix):
        """Can `uncovered` be covered by at most k more subsets?"""
        if not uncovered:
            return True
        bits = uncovered.bit_count()
        if bits > prefix[k] or weight_left > k + 1e-9:
            return False
        if failed.get(uncovered, -1) >= k:
            return False
        # Branch on a least-covered uncovered element: every cover
        # uses at least one subset holding it, so try each of those.
        # (Any subset holding an uncovered element is still unused.)
        e = 0
        for mask in deg_masks:
            inter = uncovered & mask
            if inter:
                e = (inter & -inter).bit_length() - 1
                break
        need_bits = bits - prefix[k - 1]
        need_weight = weight_left - (k - 1)
        candidates = []
        for s in elem[e]:
            inter = s & uncovered
            gain = inter.bit_count()
            if gain < need_bits:
                continue
            if gain == bits:
                return True
            gain_weight = 0.0
            m = inter
            while m:
                b = m & -m
                gain_weight += weight[b.bit_length() - 1]
                m ^= b
            if gain_weight >= need_weight - 1e-9:
                candidates.append((-gain_weight, s, gain_weight))
        candidates.sort()
        for _, s, gain_weight in candidates:
            if search(uncovered & ~s, k - 1, weight_left - gain_weight):
                return True
        if failed.get(uncovered, -1) < k:
            failed[uncovered] = k
        return False

    # Iterative deepening from the lower bound: the first k that works
    # is the minimum.  Failed states are remembered across rounds.
    k = lower
    while not search(full, k, weight_total):
        k += 1
    return k


def solve_batch(data):
    """Parse one batch (T, then per instance U M and M subset lines)."""
    numbers = list(map(int, data.split()))
    if not numbers:
        return ""
    pos = 1
    answers = []
    bit = BIT
    for _ in range(numbers[0]):
        universe = numbers[pos]
        count = numbers[pos + 1]
        pos += 2
        subsets = []
        for _ in range(count):
            size = numbers[pos]
            pos += 1
            mask = 0
            for e in numbers[pos:pos + size]:
                mask |= bit[e]
            pos += size
            subsets.append(mask)
        answers.append(str(solve_one(universe, subsets)))
    return "\n".join(answers) + "\n"


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = []
    if os.path.isdir(in_dir):
        names = [n for n in sorted(os.listdir(in_dir))
                 if n.endswith(".in")]
    if not names:
        # Local fallback only; the graders always mount one input file.
        sys.stdout.write(solve_batch(sys.stdin.buffer.read()))
        return
    for name in names:
        with open(os.path.join(in_dir, name), "rb") as fh:
            result = solve_batch(fh.read())
        os.makedirs(out_dir, exist_ok=True)
        out_name = name[:-3] + ".out"
        with open(os.path.join(out_dir, out_name), "w") as fh:
            fh.write(result)


if __name__ == "__main__":
    main()
