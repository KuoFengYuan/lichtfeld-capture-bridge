# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded output for ordered model views and refinement images."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import os


def write_images(save, tasks, total):
    """Bound decoded images in flight and stop submitting work on the first error."""
    if total < 1:
        raise ValueError("Empty image sequence.")
    workers = min(4, os.cpu_count() or 1, total)
    remaining = iter(tasks)
    pending = set()
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while completed < total:
            while len(pending) < workers and completed + len(pending) < total:
                task = next(remaining, None)
                if task is None:
                    break
                pending.add(pool.submit(save, *task))
            if not pending:
                raise ValueError("Incomplete image sequence.")
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                future.result()
            completed += len(done)
            if completed == total and next(remaining, None) is not None:
                raise ValueError("More images than expected.")
            yield completed
