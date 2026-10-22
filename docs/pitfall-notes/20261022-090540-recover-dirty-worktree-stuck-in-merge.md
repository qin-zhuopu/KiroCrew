# Recovering a dirty working tree stuck mid-merge, then resetting to origin/main

- Date: 2026-10-22 09:05 (CST)
- Area: git working tree / local recovery

## Symptom

The `main` working tree was badly dirty and `git status` reported:

- "已解决所有冲突但您仍处于合并中" — an unfinished merge was in progress
  (`.git/MERGE_HEAD` present, pointing at `4a5973cbdf...`).
- The branch had DIVERGED from `origin/main`: 130 local commits ahead,
  3122 behind.
- Thousands of staged/unstaged/untracked changes: `git status --porcelain`
  counted ~2492 added, ~72 deleted, ~3712 modified, 17 renamed, plus one
  file both staged and dirty (`src/kiro_crew/cli_server.py`).

The ask was: back everything up safely, then update to the latest origin code.

## Root cause

This is not a single error line — it is an entanglement of three states at
once (unfinished merge + large uncommitted change set + divergence from the
remote). The trap is reaching for `git stash`: the repo rule forbids it
because every worktree shares ONE stash list, and a stash would also NOT
capture the in-progress merge state cleanly. The naive `git merge --abort`
also fails here ("Entry '...cli_server.py' not uptodate. Cannot merge.")
because a file is dirty in the working tree.

## Fix (what actually worked)

Back up WITHOUT stash — fix everything into git objects first, so nothing can
be lost, then hard-reset:

1. Pin the 130 local commits on a branch:
   `git branch backup/main-<stamp>` (at current HEAD).
2. Snapshot the ENTIRE working tree (staged + unstaged + untracked, mid-merge)
   into a commit without touching the live index/worktree, using a throwaway
   index file:
   ```bash
   cp .git/index /tmp/bk-index
   GIT_INDEX_FILE=/tmp/bk-index git add -A
   TREE=$(GIT_INDEX_FILE=/tmp/bk-index git write-tree)
   SNAP=$(git commit-tree "$TREE" -p HEAD -m "WIP snapshot (merge-in-progress) backup <stamp>")
   git branch backup/worktree-snapshot-<stamp> "$SNAP"
   rm -f /tmp/bk-index
   ```
   This is the key move: `commit-tree` + a temp `GIT_INDEX_FILE` captures a
   mid-merge dirty tree with zero disruption to the current state.
3. Belt-and-suspenders tarball of the merge-state files to OUTSIDE the repo:
   `tar czf ~/backups/kirocrew-gitstate-<stamp>.tar.gz -C .git MERGE_HEAD MERGE_MSG ORIG_HEAD index`.
4. Fetch origin through the GitHub proxy (large: ~56k objects, slow link —
   run it in the background, it took ~15 min here):
   `git -c http.proxy=socks5://localhost:7777 -c https.proxy=socks5://localhost:7777 fetch origin`
5. Reset to the remote. `git merge --abort` errored on the dirty file, but
   `git reset --hard origin/main` succeeds anyway — it force-replaces index +
   working tree AND clears the merge state (`.git/MERGE_HEAD` gone). Verified
   clean afterwards: HEAD == origin/main, 0 ahead / 0 behind.

## How to avoid / recover next time

- NEVER `git stash` in this repo to park a dirty tree (shared stash list;
  and it won't hold a mid-merge state well). Use branch + `commit-tree`.
- To back up a dirty mid-merge tree non-destructively, the `GIT_INDEX_FILE`
  temp-index + `commit-tree` recipe above captures everything (including
  untracked, via `add -A`) without disturbing the live checkout.
- `git reset --hard <ref>` both aborts a stuck merge and resets the tree, so
  you do NOT need `merge --abort` to succeed first.
- GitHub traffic must go through `socks5://localhost:7777`; the plain fetch
  times out. A 3000+ commit catch-up fetch takes many minutes — background it.
- Recovery handles: branches `backup/main-<stamp>` and
  `backup/worktree-snapshot-<stamp>`, tarball under `~/backups/`.
