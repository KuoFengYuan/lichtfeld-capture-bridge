# SPDX-License-Identifier: GPL-3.0-or-later
"""Presentation for the docked status strip. No Studio, file or model access."""

import re
import time


def clock(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02d}:{seconds:02d}"


def empty_summary():
    return dict(stage=1, source_label="", recon_label="", train_label="", title="", caption="", badge="",
                activity_label="", show_actions=False, show_preview=False, show_track=False,
                can_open=False, can_build=False, reason="", warning=False, guide_label="", submit_label="", interactive_label="",
                preview_label="", preview_hint="", review_label="", review_hint="", track_label="",
                progress_pct=-1, ready=False, alert=False,
                key1="", value1="", key2="", value2="", key3="", value3="")


def _detail(part, tr):
    if part.endswith(" KF"):
        return tr("{n} keyframes").format(n=part[:-3])
    if part.endswith(" pts"):
        return tr("{n} map points").format(n=part[:-4])
    if part.endswith(" groups"):
        return tr("{n} groups").format(n=part[:-7])
    if re.fullmatch(r"[\d,]+(?: / [\d,]+)? views", part):
        return tr("{n} views").format(n=part[:-6])
    if part.endswith(" pairs"):
        return tr("{n} pairs").format(n=part[:-6])
    return tr(part)


def activity(flow, tr):
    # The most recent worker event is already visible in the progress card.
    events = list(flow.history)
    if flow.state == "working":
        events = events[:-1]
    if flow.state in ("training", "starting", "paused", "finishing"):
        return []
    rows = []
    for seconds, title, detail in reversed(events):
        # Old percentages and ETAs can look like stalled jobs after a stage ends.
        parts = [_detail(part, tr) for part in detail.split(" · ")
                 if part and not (part.startswith("ETA ") or re.fullmatch(r"\d+%", part))]
        if title == "Some clips have no exported views":
            title = "Clips with views"
        rows.append(dict(stamp=clock(seconds), label=tr(title), detail=" · ".join(parts)))
    return rows


def _progress(data, flow, tr, metrics, step):
    title, _, detail = flow.message.partition(" · ")
    data.update(stage=2, title=tr("Cancelling") if flow.cancel.is_set() else tr(title))
    parts = []
    for part in detail.split(" · "):
        if part.endswith("%") and part[:-1].isdigit():
            if step:
                # A new extractor or matcher starts at zero. Keep the job bar
                # on its milestone and label this percentage separately.
                metrics.append((tr("This step"), part))
            else:
                data.update(progress_pct=int(part[:-1]), badge=part)
        elif part.endswith(" fps"):
            metrics.append((tr("Speed"), part))
        elif part.startswith("ETA "):
            value = part[4:].replace("m:", ":").replace("s", "")
            metrics.append((tr("Remaining"), clock(int(value)) if value.isdigit() else value))
        elif part:
            parts.append(_detail(part, tr))
    if step:
        n, total = step
        data.update(progress_pct=round(100 * n / total), badge=tr("Step {n} of {total}").format(n=n, total=total))
    # Loading, inference and cache messages replace the current batch title.
    in_batch = title in ("Loading model on GPU", "LoopMap refinement", "VGGT-Omega inference", "Reusing batch")
    if flow.section and (in_batch or title in ("LoopMap batch", "VGGT-Omega batch")):
        metrics.append((tr("Section"), flow.section))
        # All sections in a normal plan have the same size, including the anchor pass.
        section = re.fullmatch(r"(\d+) / (\d+)", flow.section)
        batch = re.fullmatch(r"(\d+) / (\d+)", flow.batch or "")
        if section and batch:
            i, count = map(int, section.groups())
            j, size = map(int, batch.groups())
            metrics.append((tr("Overall batch"), f"{(i - 1) * size + j} / {count * size}"))
    elif in_batch and flow.batch:
        metrics.append((tr("Overall batch"), flow.batch))
    if flow.views and flow.views != detail:
        parts.append(flow.views)
    data["caption"] = " · ".join(parts)


def _ready(data, flow, tr, metrics, name, elapsed):
    titles = {"prepared": tr("Dataset ready"), "ready": tr("Ready to train"), "done": tr(flow.message)}
    data.update(stage=2 if flow.state == "prepared" else 3, ready=True, caption=name, title=titles[flow.state])
    if flow.state == "done":
        data.update(caption=f"{name} · {flow.iteration:,} / {flow.iterations:,}",
                    ready=flow.message == "Training complete", alert=flow.message == "Training failed")
        if flow.total_seconds is not None:
            metrics.append((tr("Total"), clock(flow.total_seconds)))
        metrics.extend([(tr("Train"), clock(flow.train_seconds)), (tr("Splats"), f"{flow.splats:,}")])
        return
    if flow.state == "ready" and flow.lens_action:
        data.update(ready=False, title=tr("Choose lens correction"))
    if elapsed and flow.history:
        metrics.append((tr("Preparation"), elapsed))
    if inputs := re.fullmatch(r"\d+ × \d+ = (\d+) \((\d+)px\)", flow.views):
        metrics.insert(0, (tr("Input views"), inputs[1]))
        metrics.append((tr("Input edge"), f"{inputs[2]} px"))
    outcomes = []
    for title, detail in flow.reconstruction_summary.items():
        if title == "Exported views":
            metrics.insert(0, (tr("Views"), detail.split(" · ")[0]))
        if title == "Tracked frames" and (m := re.search(r"([\d.]+ px) RMSE", detail)):
            metrics.append(("RMSE", m[1]))
        if title == "Some clips have no exported views":
            data.update(alert=True, ready=False, title=tr("Partial reconstruction"),
                        caption=tr("Views from {count} clips. Check overlap and keyframe settings.").format(count=detail))
        kept = title in ("Kept original face poses", "Kept original poses")
        if kept or title in ("Faces aligned", "Poses refined"):
            outcomes.append(tr(title))
            if kept and detail:
                outcomes.extend(tr(part) for part in detail.split(" · "))
        if title == "RoMa extra points":
            outcomes.extend((tr(title), detail))
        if title == "LoopMap points added":
            outcomes.append(tr("+{n} LoopMap points").format(n=detail))
        if title == "LoopMap skipped":
            outcomes.append(tr(title))
    if outcomes:
        data.update(caption=" · ".join(outcomes))


def summary(flow, tr, name, engine, plan, step=None):
    data = empty_summary()
    data.update(source_label=tr("Source"), recon_label=tr("Reconstruction"), train_label=tr("Train"),
                activity_label=tr("Recent activity"),
                title=name or tr("New capture"), badge=engine, caption=plan)
    stage = flow.state
    elapsed = clock((flow.finished or time.monotonic()) - flow.started) if flow.started is not None else ""
    metrics = []
    if stage in ("working", "opening"):
        metrics.append((tr("Elapsed"), elapsed))
        _progress(data, flow, tr, metrics, step)
    elif stage in ("prepared", "ready", "done"):
        _ready(data, flow, tr, metrics, name, elapsed)
    elif stage in ("training", "starting", "paused", "finishing"):
        data.update(stage=3, title=tr("Training"), caption=tr(flow.message))
        if flow.iterations:
            percent = min(100, int(100 * flow.iteration / flow.iterations))
            data.update(progress_pct=percent, badge=f"{percent}%",
                        title=f"{flow.iteration:,} / {flow.iterations:,}")
            seconds = time.monotonic() - flow.since
            metrics.append((tr("Elapsed"), clock(seconds)))
            if stage == "training" and seconds >= 2 and flow.iteration:
                metrics.append((tr("Speed"), f"{flow.iteration / seconds:.0f} it/s"))
            metrics.append((tr("Splats"), f"{flow.splats:,}"))
    elif flow.busy:
        data.update(stage=2, title=tr("Importing dataset"), caption=tr(flow.message))
    elif flow.message in ("Cancelled", "Follow tracking and export in Studio Capture."):
        data.update(caption=tr(flow.message))
    elif flow.message not in ("Select a capture or an existing COLMAP folder.", "Source or settings changed."):
        data.update(alert=True, title=tr("Check settings"), caption=tr(flow.message))
    for index, (key, value) in enumerate(metrics[:3], 1):
        data[f"key{index}"] = key
        data[f"value{index}"] = value
    return data
