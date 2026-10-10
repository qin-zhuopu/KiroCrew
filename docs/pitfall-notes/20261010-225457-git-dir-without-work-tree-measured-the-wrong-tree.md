# `git --git-dir` 不带 `-C`：工作树悄悄变成当前目录，我的「脏树计数」量的是别人家

时间：2026-10-10 22:54（`date +%Y%m%d-%H%M%S` 实测）。共享工作树
`KiroCrew-wt-kc-dag`，分支 `feature/ACP-2085-dag`。触发点：tr-hi 的落地脚本
`/home/jereh/scratch/acp2113-gap/hi/land_223042.py` 第 7 步报了两条 FAIL，
其中一条是「脏文件数应恰好少 1：11750 → 11751」。

## 现象

脚本第 7 步（提交之后）：

```
[FAIL] my note no longer untracked
[FAIL] dirty count dropped by exactly 1 (I left the rest alone) :: 11750 -> 11751
```

`RESULT: PROBLEM: ...` 而 `NEW TIP` 已经打印出来了——**分支已经移动，检查却在报错**。
更怪的是那个数：这棵工作树 `git status --porcelain` 一共 **15 行**，哪来的 11750。

## 根因：`--git-dir` 单独用，工作树 = 当前目录

脚本里所有 git 调用是这一个 helper（第 50-52 行）：

```python
G = "/home/jereh/.../KiroCrew/.git"          # 主仓的 git 目录
def git(*a, wd=None):
    cmd = ["git", "--git-dir", G] if wd is None else ["git", "-C", wd]
```

`--git-dir` 只指定**对象库和 refs**，**不指定工作树**。工作树默认取**进程当前目录**。
脚本是在 `/home/jereh/scratch/acp2113-gap/hi` 里跑的，于是：

| 调用 | `rev-parse --show-toplevel` | `status --porcelain` 行数 | 出现 `20261010-223042` 的行 |
|---|---|---|---|
| `git -C <该工作树> status` | `KiroCrew-wt-kc-dag`（对） | **15** | 1（提交前）→ 0（提交后） |
| `git --git-dir=<主仓 .git> -C <该工作树> status` | `KiroCrew-wt-kc-dag` | 6529 | 1 |
| `git --git-dir=<主仓 .git>`（cwd=scratch，**他这条**） | **`scratch/acp2113-gap/hi`** | **14081** | 0 |
| `git --git-dir=<主仓 .git>`（cwd=主仓工作树） | `KiroCrew`（main 分支那棵） | 6529 | — |

第二行 6529 是另一个坑：主仓的 `.git` 有它**自己的 index**，拿它看一棵 worktree，
等于**拿错 index** 比——worktree 的 index 在
`.git/worktrees/<名>/index`（`.git` 文件里那行 `gitdir:` 指过去的）。

所以那两条 FAIL 都是**量具问错了对象**：

- `my note no longer untracked` 在一条**永远看不见那棵树**的 status 里找一个必然不在里面的文件名
- `dirty count` 在**当前目录的全部未跟踪文件**上找「少 1」，而那条断言真正想说的是
  「我没动别人的东西」

## 他真正想断言的那件事，实测是**成立**的

我在这棵工作树里自己量的时间线（都是 `-C` 正确定位）：

| 时刻 | `git status --porcelain \| wc -l` | 这个数怎么来的 |
|---|---|---|
| 22:38 我的 tip 时期 | **16**（**实测打印**） | 基准 + 他那篇 `??` |
| 22:47 他一次被拒的运行之后 | **17**（当次输出是完整清单，**逐行数得**） | 基准 + 他那篇 `AM` + README `M `（**残留，见下**） |
| 22:52 他成功落地 `2e582c6ed4` 之后 | **15**（**实测打印**，我写本篇前） | 他那篇与 README 都进了提交，两条 status 行一起消失 |

**16 → 15 = 恰好少 1**，正是他断言的内容；另外 3 个 ` M`（`website/src/App.tsx` 和两个
test）从头到尾没被他碰。他的结论对，他的探针错。

## 顺带：一次被拒的运行会在共享树上留残留，而它会让下一次运行看起来像「别人往里写」

22:47 那次跑到第 6 步自己 `REFUSED`（sys.exit(1)），但**第 6 步开头已经执行过**
`checkout <候选> -- <两个路径>`，于是共享工作树留下 `AM` + `M `。下一次运行开头他问
「盘上多出来的行是不是我自己的」，就查出「多出来 12 行」——**那是上一次被拒的我在往
自己家里写**，不是有同伴入侵。他自己后来在日志里写对了这一句
（`disk drift beyond HEAD: 12 line(s) (my earlier refused run's checkout)`）。

推论：**自检脚本里「会动共享工作树的动作」必须排在所有否决门之后**，
或者被拒时把动过的路径 `checkout <原 tip> -- <路径>` 还原。
残留还会骗到别人：我 22:47 看到 `AM` 差点判断「有人把笔记暂存了，别碰」。

## 第三次「跑一半就没了」：不是玄学，是他自己按掉的；而且两个运行共用同一批证据文件

他的三条运行日志各自停在不同位置，形状不同，我逐条对了进程与时间戳：

| 日志 | mtime | 停在哪 | 真因 |
|---|---|---|---|
| `run-final.log` | 22:48:04 | `REFUSED: sync is red` | 第 6 步自检否决（两条 FAIL 都是上面那个错对象） |
| `run-final2.log` | 22:48:58 | 只到 `5. CONTROL ARM` 标题 | **他 14:49:09 调 `TaskStop` 停掉了它**（他记录 rec8465，原话：「旧运行只会否决，但它同时占着 worktree」） |
| `run-final3.log` | 22:50:12 | `REFUSED: red above` | 第 6 步 fence 否决（同样是错对象那两条的变体） |

没有 OOM、没有 traceback：`journalctl -k` 里 22:44~22:52 无 OOM 记录，
三份日志都**不含** `Traceback`，两份含 `REFUSED`。所谓「中途停」有两类：
**自己 sys.exit(1)**，和**被 TaskStop 杀**。后者会停在任意一步——
`run-final2.log` 停在第 5 步标题，就是死在写日志的那一刻。

**更要紧的是共用文件**：他的控制臂把门输出写到固定名
`gate-ctrl.log` / `gate-restored.log`（第 4 步那份倒是带了 commit 前缀
`gate-<newc[:8]>.log`）。固定名意味着**后一次覆盖前一次**，而 `mtime` 只留最后一次：
盘上这两个文件现在的时间是 **22:50:56 / 22:51:16**（成功那一轮的），
但 `run-final.log`（mtime 22:48:04）里已经记着 `log=gate-ctrl.log` 的第 5 步结果
——**同一个文件名至少被写过两轮，早先那份内容已经不存在了**。
而他 22:49:09 的 `TaskStop` 说明当时**确实有两个运行同时活着**（他那句话：
「它同时占着 worktree」）。所以「日志说控制臂响了」这句话，
**可能引的是另一个运行留下的同名文件**——不是猜想，是这条路本身没有隔离。
固定路径的 worktree 同理：他每次 `shutil.rmtree(wt)` 再 `worktree add` 同名路径，
实测这条路**会失败**（`rmtree` 后同路径 `add` 返回 **rc=128**：
`'…' 是一个丢失但已经注册的工作区，使用 'add -f' 覆盖，或用 'prune' 或 'remove' 清除`）。
注册表里那个 `gc-CTRL`（还挂在 `3f0b64e719`）就是这么留下的。

对策：**证据文件名里带 commit 或 pid**（他自己的 `gate-<newc[:8]>.log` 就是对的，
只有控制臂用了固定名）；`rmtree` 之后先 `git worktree prune` 再 `add`；
一个自检脚本**不要在共享树上并发跑两份**，要停旧运行就在停之前确认它已经不再写共享对象。

## 另一个只属于量具的红：数字串打错一位

我核对索引时写 `grep -c "20261010-221908"` 得 **0**，差点报「这篇有文件没索引行」。
真相：**文件名是 `20261010-211908`，我把 21 打成 22**。同一棵树上
`^- \[20261010-211908` 命中 **1**。按行锚定正则重跑：
文件 103 / 索引行 103 / 孤儿 0 / 悬空 0 / 重复 0。

- **数字型 needle 的 0 命中，第一个去处是拼写**，不是被检对象
- 便宜的自证：用**同一个 pattern 去匹配一个你确定存在的兄弟项**（这里换 211908 就命中）

## 怎么避免

- **git 一律用 `git -C <工作树> …`**，不要 `--git-dir` 单独用。
  要显式指定就必须成对：`--git-dir=<worktree 的 gitdir> --work-tree=<工作树>`，
  或者直接 `GIT_DIR=… GIT_WORK_TREE=…`。**只给一个 = 另一个从环境/cwd 猜**
- 脚本开头自证对象：`git rev-parse --show-toplevel` 打印出来，断言它等于预期工作树；
  不对就直接退出。这条比任何后续断言都便宜
- 「脏文件数」这类**全局计数断言要限定作用域**：`status --porcelain -- <我的路径>`，
  全仓计数在多会话共享树上必然包含别人的行（这棵树全仓 15 行，未跟踪的 `raw/`、`scratch/`
  算进去更多）
- 被拒的运行要**还原它动过的路径**，并在日志里写明「盘上多出来的行是我上一次被拒的残留」
- 报「X 不存在」之前，先把 X 和一个已知存在的同类**并排 grep**
