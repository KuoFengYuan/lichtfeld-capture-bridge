# SPDX-License-Identifier: GPL-3.0-or-later
"""Progress for worker stages that process a known number of items."""


def track_items(title, items, report, *, total=None, stride=1):
    """Count an item only after the caller has finished or skipped it."""
    if total is None:
        total = len(items)
    if not total:
        return
    report(f"{title} · 0 / {total:,} · 0%")
    for done, item in enumerate(items, 1):
        yield item
        if done == total or done % stride == 0:
            report(f"{title} · {done:,} / {total:,} · {100 * done // total}%")
