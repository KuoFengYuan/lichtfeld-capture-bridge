# SPDX-License-Identifier: GPL-3.0-or-later
"""Share memory estimates and window counts with Studio without importing the model runtime."""

from math import ceil


def budget_for(free_bytes, edge, *, engine="loopmap", group=1):
    """Initial estimate before loading weights. Shrink further on a CUDA allocation failure."""
    gib = free_bytes / 2**30
    if engine == "omega":
        if group > 1:
            return 24
        # Omega needs more weight and activation memory even for a small window.
        if edge > 384:
            return 24 if gib >= 9 else 12
        if gib >= 11:
            return 96
        if gib >= 9:
            return 48
        return 24 if gib >= 8 else 12
    if edge > 384:
        return 24 if gib >= 6 else 12
    # On 384 px virtual faces a 96-view pass used about 6.7 GiB above baseline.
    if gib >= (9 if group > 1 else 10):
        return 96
    if gib >= 7:
        return 64
    return 48 if gib >= 6 else 24


def group_capacity(budget, group):
    """Round down to complete panoramas while retaining room for overlap."""
    return budget if group == 1 else max(3 * group, budget // group * group)


def initial_budget(count, budget, group):
    if group not in (1, 6, 8) or count % group:
        raise ValueError("Incomplete panorama group.")
    return min(count, group_capacity(budget, group))


def section_size(count, budget, group):
    """Hold a bounded number of full-size depth predictions per local solve."""
    # Ten or more panoramas per batch give enough global anchors for a whole recording of this
    # length. Sections would repeat the anchor and overlap passes without improving the path.
    if group > 1 and budget >= 60 and count <= 22 * budget:
        return count
    size = min(576, max(128, budget * 8)) // group * group
    return count if count <= size else min(size, ceil(count / (2 * group)) * group)


def window_gaps(count, budget):
    return ceil((count - budget) / max(1, 2 * budget // 3))


def estimated_batches(count, budget, group):
    """Count both global anchor passes and overlapping windows, before retries or cache hits."""
    if count < 2 * group:
        return 0
    budget = initial_budget(count, budget, group)
    size = section_size(count, budget, group)

    def passes(views, cap):
        return 1 if views <= cap else 2 + window_gaps(views // group, cap // group)

    return passes(count, size) * passes(size, budget)
