# Pitfall notes

Post-mortems for bugs whose root cause was NOT readable from the error message
(found by trial-and-error, or caused by undocumented behavior). Each note is
symptom → root cause → fix → how to avoid. These are history, not contracts:
code changes never need to update them.

## Index

- [20261022-090540-recover-dirty-worktree-stuck-in-merge](20261022-090540-recover-dirty-worktree-stuck-in-merge.md) — backing up a dirty, mid-merge, diverged working tree without `git stash`, then resetting to `origin/main`.
- [20261022-113000-docker-dev-chat-session-new-timeout](20261022-113000-docker-dev-chat-session-new-timeout.md) — Docker dev container chat hangs on `session/new` 90s timeout: kiro-cli blocks downloading the MiniLM model through a slow proxy; seed the model + use a working proxy.
