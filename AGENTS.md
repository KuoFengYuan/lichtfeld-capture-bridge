# Capture Bridge working agreement

English · [繁體中文](AGENTS.zh-TW.md)

## Delivery workflow

The repository owner authorizes the following workflow for requested changes. A later explicit instruction from the owner takes precedence.

1. Read the applicable repository instructions and inspect the worktree, index and current branch. Preserve unrelated edits and other worktrees. Fetch `origin`. When safe, fast-forward `main` to `origin/main` and start a task branch from it. Reuse an existing branch for the same unfinished task.
2. Choose a case-sensitive prefix and a lowercase, hyphenated description.

   | Purpose | Example |
   | --- | --- |
   | New capability | `Feature/import-photo-sequences` |
   | Defect fix | `Bugfix/preserve-existing-output` |
   | Performance, UX, documentation or maintenance | `Enhance/bilingual-project-docs` |

   Avoid `codex/`, lowercase prefixes and extra long-lived branches.
3. Complete the implementation, documentation and validation below. Stage only task changes. Check the complete diff against `origin/main`, the staged diff and `git diff --cached --check`. Exclude private scans, local paths, secrets, caches, builds and generated reconstructions from Git and release archives.
4. Use a concrete English commit subject beginning with `feat:`, `fix:`, `enhance:` or `docs:`. Example — `fix: preserve existing reconstructions when retrying an import`. Push the task branch and open a PR targeting `main`. Attach the PR to the current task when supported.
5. Describe the behavior, tradeoffs, test commands, results and outstanding hardware checks in English first, followed by a Traditional Chinese summary. Keep commits, PRs and project text free of automated authorship credits, generator notices and tool co-author trailers. Preserve upstream copyrights.
6. Check mergeability, required reviews and CI on the current PR head. Fix failures and rerun affected checks. Merge the verified head, normally by squash with the PR number `(#N)` in the subject. Never push directly to `main`, bypass reviews, disable protections or use administrator overrides. If an external gate blocks merging, name the gate and leave the PR and branch intact.
7. Verify the merged PR head and merge commit. Delete only that task's remote branch, switch back to `main`, fast-forward from `origin/main`, and remove the local task branch. Use `git branch -D` only for a verified squash merge with a clean worktree and matching local and merged head SHAs. Prune stale remote-tracking refs. Verify branch state and report the PR link, merge commit, changes, tests and any remaining work.

## Documentation and sources

- Keep [README.md](README.md) as the English landing page. Link it to [README.zh-TW.md](README.zh-TW.md) and link back. Update both languages together, including examples, limitations and sources.
- Credit upstream software, algorithms, adapted code and assets at the point of use. Give the original author or project, direct source link, version or revision, applicable license and local modifications. Preserve required notices. Distinguish the bridge's work from [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) and the [COLMAP model format](https://colmap.github.io/format.html).
- For measurements, identify the dataset source, processing steps, versions, settings, sample size and metric. Mark synthetic inputs, derived views and real captures separately. Keep private data and identifying metadata local.

## Plugin boundaries

- Use [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) as the architecture reference. Check the matching local checkout, plugin template, Capture handoff and trainer before changing interfaces. Follow the [adapter contract](docs/design.md). Never commit anything from `test-data/` or `runs/`, including generated fixtures and checksums.
- Keep the panel local to the loaded plugin. Avoid host source changes. Run preparation off the UI thread, leave scene changes to Studio and auto-import only into the unchanged empty project. Keep training an explicit user action.
- Treat inputs as read-only. Store private captures under `test-data/local/` and development outputs under `runs/`. Keep raw data and logs out of public issues and PRs.
- Run official model packages in the isolated local worker after setup and model-specific terms checks. Do not bundle model code, weights, access credentials or other plugins. Update [notices](THIRD_PARTY_NOTICES.md) when dependencies change.

## Validation

- Run `python3 -m unittest discover -s tests -v` and `python3 tools/check_project.py`. Verify both languages, examples and source links. Build the ZIP with `python3 package_plugin.py` and inspect its contents when distribution changes.
- For capture changes, exercise the affected photo, perspective video or 360° video paths. Use a fresh output directory. Verify the resulting model references existing images and retries preserve earlier runs. Match optional depth and normals by image name, allowing gaps in frame numbers.
- For plugin changes, check loading and unloading in an isolated LichtFeld Studio session. Report reconstruction, import and training separately. A short training run verifies startup only. Explicitly identify untested hardware and the limits of synthetic tests.
