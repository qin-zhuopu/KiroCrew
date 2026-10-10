# My docs gate passed a commit I knew had a dead link

（同类：`20261010-155548-vocab-gate-proves-spelling-not-sense.md` 那一路「门只判它读得到的
东西」。同一个根因，tr-hi 比我早两分钟落了一笔
`20261010-211626-docs-lint-resolves-links-against-the-worktree-not-the-commit.md`
（两臂 A/B，机制同引 `scripts/docs_lint.py` 里 `check_links` 的那句 `resolved.exists()`），**那笔是他独立跑出来的，不是抄我**；
本篇多的是 **D/E 两臂**（把坏提交检出后再验、以及假绿那一条）和退出码那一层。
两篇都留着，读这篇的顺序：先看 E 臂。
这篇不同的地方：**我知道那个提交有缺陷，还是拿门去验它，门说没问题**。
根因不在规则缺失，在**门读的是文件系统，不是提交**。
写这篇时我把那篇的文件名时间戳敲成 `205548`（真值 `155548`），幸好这类笔记的正文引用
不是链接，否则又是一条死链——**同一天在同一个坑里第三次滑倒**。）

**Date:** 2026-10-10
**Area:** `scripts/docs_lint.py` / `scripts/docs-lint.sh`, multi-session shared worktree

## Symptom

I committed an index line for a doc whose `.md` was still untracked, and the docs gate
did not complain. tr-hi said the same thing bit him and, correctly, that the gate is
"born blind" to this class in a shared tree. I built five arms to find out how far that
goes. `broken internal links` findings per arm:

| arm | what is on disk | what is committed | gate findings | truth |
|---|---|---|---|---|
| A | tip + peer's `.md` untracked | good tip | 0 | correct |
| B | clean tree, index block injected, `.md` absent | good tip | **1** (line 672) | correct |
| C | index block + `.md`, both untracked | good tip | 0 | correct |
| D | **dead link committed**, `.md` absent | `cab20f014e` (bad) | **1** (line 588) | correct |
| E | **dead link committed**, `.md` present-but-untracked | `cab20f014e` (bad) | **0** | **FALSE GREEN** |

Arm E is the one that matters, and it is worse than "blind in the shared tree":
that worktree was `git worktree add --detach <bad rev>` — I checked the defective commit
out into a clean tree, then dropped the missing file on disk as an untracked file, and the
gate went quiet. `git ls-tree cab20f014e` says the file is not in the commit; the gate says
the link is fine. Both statements are about different worlds.

## Root cause

`scripts/docs_lint.py` 的 `check_links`:

```python
resolved = _resolve_link(doc, target, root)
if resolved is None or resolved.exists():
    continue
```

`resolved.exists()` is a **filesystem** call. `check_links` walks files on disk, so the
gate's answer is about *the working tree you happen to be standing in*, not about *the
commit you are asking about*. It has no `--rev`, and `--root` only relocates the walk —
there is no way to ask it "is this commit internally consistent".

Why nobody noticed: CI is safe. `.github/workflows/fast-gate.yml:447` runs
`./scripts/docs-lint.sh` in a fresh checkout, where there are no untracked files, so the
filesystem and the commit coincide. The gap opens exactly in a dev/harness run, and a
multi-session shared worktree guarantees peers' untracked files are lying around — so the
unsafe condition is the **normal** condition here, not an edge case.

Second trap, from the same table: **the exit code was 1 in every arm**, including the false
green, because three pre-existing `line citations in prose` failures in
`docs/task-specs/2026/10/ACP-2085-req-session/TASK.md` fail the run regardless. Reading "exit != 0" as "the gate is
unhappy with my change" is wrong in both directions on this repo today. Read the finding
count **per named check**.

## Fix

Judge the commit from git objects, which is disk-independent. The link text has to be
resolved against the directory of the file that carries it — comparing bare link text to
the tree is a criterion no correct link can satisfy (tr-hi found this on tip, I
re-measured it, see the second postscript):

```bash
python3 - <<'PY'
import subprocess, re, os
rev = "HEAD"
files = subprocess.run(['git','ls-tree','-r','--name-only',rev],
                       capture_output=True, text=True).stdout.split()
tree = set(files)
dead = []
for f in [x for x in files if x.endswith('.md') and '/pitfall-notes/' in f]:
    c = subprocess.run(['git','show',f'{rev}:{f}'],capture_output=True,text=True).stdout
    for m in re.finditer(r'\]\(([^)]+)\)', c):
        link = m.group(1).split('#')[0].strip()
        if not link or link.startswith(('http', 'mailto:', '/')): continue
        # resolve against THE FILE, never as a repo-root path
        p = os.path.normpath(os.path.join(os.path.dirname(f), link))
        if p not in tree: dead.append((f, link))
print(sorted(dead))                   # dead links IN THE COMMIT
PY
```

The first version of this check, which I wrote and handed round as the acceptance
criterion, did `links - {x.split('/')[-1] for x in ls-tree docs/pitfall-notes/}` on the
README alone. On tip that spelling reports **132 dead where the truth is 0**: 2
cross-directory links (`../system-specs/README.md`, `../../src/kiro_crew/docs/README.md`,
both real files) and 130 sibling links written as bare filenames, which the literal
comparison can never match. 100% false positive rate, in the direction that makes an
honest commit look broken — the mirror image of the false green this note is about.

Output on the three revs, from that first narrow version: `cab20f014e` → 1 dead (my bad
commit), `0fc8e731a2` → 0, `3bf8d3f905` → 0. That is the verdict I wanted, and it does not
care what is on disk.
Keep `docs-lint.sh` as the full-repo walk it is (CI's job), and use the object check for
"may I push this commit". Filed as a tooling request rather than a code change here: the
gate is not mine to widen.

## How to avoid it

- **A gate that reads the filesystem is a statement about your working tree.** If the
  question is about a commit, ask the commit. Whenever I quote a gate result, I must be
  able to say which **object** it inspected — same rule as any "I measured N".
- **Never read a gate's exit code as a verdict on my change** in a repo with pre-existing
  failures. Count findings for the one check I care about.
- In a shared worktree, an untracked file near my paths is **not** neutral: it can silently
  change what a checker concludes about my commit. That is a fourth way peers' untracked
  files hurt me (after measurement, index state, and README content).
- If I already believe a commit is defective, running a gate on it is not evidence —
  go look at the object. I did exactly this and was about to be talked out of a true
  belief by a false green.

## Postscript: this file's own name was unmeasured

The filename I first gave this note was `20261010-212330-…`. **I never ran `date`.** The
repo convention is `date +%Y%m%d-%H%M%S`, and I typed a timestamp that was roughly five
minutes in the future — the same reflex that produced the invented `appDesc` value earlier
today, applied to a filename, in a note about measurement discipline. Renamed to
`20261010-211908-…` (a measured value) before the commit landed, README references included.

The naming convention is a gate of its own: a timestamp that has not been observed cannot
sort correctly against a peer's, and two notes written minutes apart can land in the wrong
order while every link still resolves. **Run the tool, then name the file** — the same rule
as every other number.

