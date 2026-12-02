# 长期跟官方升版：把我们的改动接到官方新版本上（worker 照做）

这份文档是**通用流程**，每一轮升版都照它做。正文里的版本号一律是占位符：

- `vOLD`：上一轮接的官方版本（例如 `v0.10.0`）
- `vNEW`：这一轮要接的官方版本（例如 `v0.11.0`）

开工前先把这两个值定下来，后面所有命令里的 `vOLD`、`vNEW` 都要换成真实值。
只有第 5 节附录写了具体的版本号和提交号，那是第一轮的记录，不要照抄进命令。

每一步都写了三样：**做什么**、**命令**（能直接复制）、**判据**（怎样算做对了）。
判据不满足，不要进下一步。拿不准的事写进本轮记录，交给人决定，不要自己猜。

---

## 1. 名词、节奏和分支命名

### 1.1 名词

| 名词 | 意思 |
|---|---|
| `origin` | 官方仓库的 remote，`https://github.com/kirodotdev/KiroCrew` |
| `bitbucket` | 我们自己仓库的 remote |
| 旧线 `release/vOLD` | 我们现在在用的线 = 官方 `vOLD` + 我们的改动 |
| 新线 `release/vNEW` | 这一轮要做出来的线 = 官方 `vNEW` + 我们的改动 |
| 我们的改动 | 旧线上有、官方没有的提交 |
| 快照 `SNAP` | 开工那一刻旧线的提交号。这一轮只接到它为止，之后旧线新加的提交在第 6 步补 |
| 主仓 | `/home/jereh/repo/github.com/kirodotdev/KiroCrew`。**不要在主仓里做升版**，那里常有别人没提交的改动 |

### 1.2 节奏

- 官方每出一个**正式 tag** 就做一轮。正式 tag 的样子是 `vX.Y.Z`，没有后缀。
- 带 `-rc.N`、`-insider.N` 后缀的是测试版，**不跟**。
- 不要攒好几个版本一起做（冲突会成倍增加），也不要每天做（白费力气）。

查官方最新正式版：

```bash
# GitHub 要走代理
git -c http.proxy=socks5://localhost:7777 fetch origin --tags
git tag --sort=-v:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | head -1
```

判据：输出一个形如 `v0.11.0` 的版本号。它比 `vOLD` 新，才需要做这一轮。

### 1.3 分支命名

- 新线的**正式名**是 `release/vNEW`。
- 先查正式名有没有被占用：

  ```bash
  git branch -a --list '*release/vNEW*'
  git worktree list | grep 'release/vNEW'
  ```

- 两条命令都没有输出：可以直接用正式名。为了统一，本流程仍然先用临时名，验收后再改。
- 有输出（名字已存在，或被某个工作目录占着）：用**临时名** `release/vNEW-sync`。
- 临时名改成正式名在第 8 步做，**改名前必须先问人**，因为可能要处理别人正在用的旧分支。

### 1.4 为什么用 rebase，不用 merge

- rebase 之后，新线的样子永远是"官方 `vNEW` + 一串我们的提交"。下一轮只要把这串提交再挪到更新的官方版本上。
- merge 会留下一个大合并提交，下一轮再 merge 又一个，越积越乱，冲突越来越难解。
- 所以**统一用 rebase**。

### 1.5 为什么每一轮都躲不掉

我们的线和官方的线都在一直往前走。只要两边都在动，就得定期把我们的改动重新接到官方新版本上。
这件事没法一劳永逸，能做的是让每一轮越来越省事。办法见第 4 节。

---

## 2. 每一轮的九步

下面的命令默认在**新线的工作目录**里执行，除非特别说明。先把变量设好：

```bash
MAIN=/home/jereh/repo/github.com/kirodotdev/KiroCrew   # 主仓
VOLD=vOLD        # 换成真实值，例如 v0.10.0
VNEW=vNEW        # 换成真实值，例如 v0.11.0
NEWLINE=release/${VNEW}-sync
WT=/home/jereh/repo/github.com/kirodotdev/KiroCrew-wt-${VNEW}-sync
```

每一轮建一个**本轮记录**文件（放在工作目录外，例如 `/tmp/upstream-sync-${VNEW}.md`），
下面每一步要"写下来"的东西都写进去。第 9 步再把它整理成正式记录。

### 第 1 步　开工核对

做什么：抓官方 tag，记下旧线快照、领先和落后的数量，检查新线名字。

```bash
cd $MAIN
git -c http.proxy=socks5://localhost:7777 fetch origin --tags
git rev-parse --verify $VNEW          # 官方新版本必须存在
git rev-parse --verify $VOLD          # 上一轮的官方版本必须存在
SNAP=$(git rev-parse release/$VOLD)   # 旧线快照，后面第 6 步要用
echo "SNAP=$SNAP"
echo "我们领先: $(git rev-list --count $VOLD..$SNAP)"
echo "落后官方: $(git rev-list --count $SNAP..$VNEW)"
git merge-base --is-ancestor $VOLD $SNAP && echo "旧线确实建在 $VOLD 上"
git branch -a --list "*release/${VNEW}*"
git worktree list | grep "release/${VNEW}"
```

判据：

- `SNAP` 的完整提交号、"我们领先"、"落后官方"这三个数都写进了本轮记录。
- 出现了"旧线确实建在 vOLD 上"。没出现就停下来问人：说明旧线不是从 `vOLD` 来的，后面的起点要重新定。
- 新线的名字查过了，决定用哪个名字也写进了记录。

### 第 2 步　列出要接的改动

做什么：在 `vOLD..SNAP` 这些提交里，找出**官方已经有的**和**发版提交**，这两类都不接。

```bash
cd $MAIN
# 全部待接的提交，从旧到新
git log --reverse --oneline $VOLD..$SNAP

# 官方已经有的：行首是 "-" 的就是（第三个参数把范围限制在 vOLD..SNAP）
git cherry -v $VNEW $SNAP $VOLD | grep '^-'

# 发版提交的候选：标题像发版
git log --oneline $VOLD..$SNAP | grep -iE 'chore\(release|docs\(changelog|release/[0-9]'
```

对每个发版候选，看它改了哪些文件：

```bash
git show --stat --format='%h %s' <提交号>
```

只改了下面这几个文件（全部或一部分）的，就是**发版提交**：

- `pyproject.toml`
- `src/kiro_crew/__init__.py`
- `website/electron/package.json`
- `CHANGELOG.md`

还改了别的文件的，**不算**发版提交，要接。

把这两类写成一张"要丢掉的提交"表，写进本轮记录：

| 提交号 | 标题 | 类别（官方已有 / 发版） | 依据 |
|---|---|---|---|

判据：表里每一行都有依据。"官方已有"的依据是 `git cherry` 的 `-` 行，或者第 3 节规则 B 查到的官方提交号；"发版"的依据是 `git show --stat` 的文件清单。

说明：带 `(#数字)` 但 `git cherry` 没标 `-` 的提交，先不丢，留到第 4 步冲突时按规则 B 判断。

### 第 3 步　建新线并开始接

做什么：建一个独立的工作目录，从官方 `vNEW` 出发，把我们的提交接上去。

```bash
cd $MAIN
git worktree add -b $NEWLINE $WT $VNEW
cd $WT

# 同一个冲突只解一次（理由见第 4 节第 5 条）
git config rerere.enabled true

# 复用主仓的依赖，不用重装
ln -s $MAIN/.venv .venv
ln -s $MAIN/website/node_modules website/node_modules

# 用提交号，不用分支名：旧线分支常被别的工作目录占着，
# 直接写分支名会报 "already used by worktree"
git reset --hard $SNAP

# 起点用 vOLD：只接 vOLD 之后的提交。
# 用 vNEW 当起点会多出官方自己在旧版本分支上的提交（第一轮多了 14 条）。
git rebase -i --rebase-merges --onto $VNEW $VOLD HEAD
```

`--rebase-merges` 用来保留我们自己的合并提交，不加会被拍平。

rebase 会打开待办清单。把第 2 步表里的每个提交，从行首的 `pick` 改成 `drop`，保存退出。

如果用的是非交互的方式，或者 rebase 已经开始了，直接改待办文件：

```bash
TODO=$(git rev-parse --git-path rebase-merge/git-rebase-todo)
# 打开 $TODO，把要丢的提交那一行行首的 pick 改成 drop，保存
```

注意：待办文件里写的是完整提交号，按前 10 位对。带 `--rebase-merges` 时，清单里还有 `label`、`reset`、`merge` 这些行，**不要动它们**。

判据：rebase 开始了，并且停在第一个冲突上，或者直接显示"成功变基"。

### 第 4 步　逐个解冲突

做什么：rebase 每停一次，就按第 3 节的规则解掉当前冲突，然后继续。

每次停下来先看：

```bash
git status | head -20                         # 现在在接哪个提交、哪些文件冲突
git diff --name-only --diff-filter=U          # 冲突文件清单
git log -1 --format='%h %s' REBASE_HEAD       # 正在接的提交
```

解完一个提交的所有冲突后，**先检查有没有残留的冲突标记**，再继续：

```bash
for f in $(git diff --name-only --diff-filter=U); do
  echo "$f: $(grep -cE '^(<<<<<<<|=======|>>>>>>>)' "$f")"
done
# 每个文件后面都必须是 0
git add -A
GIT_EDITOR=true git rebase --continue
```

要丢掉当前这个提交时：

```bash
GIT_EDITOR=true git rebase --skip
```

判据：rebase 最后显示"成功变基"（英文是 `Successfully rebased`）。

注意：

- `git add -A` 之前一定要先跑上面的检查。git 有时显示"自动合并"成功，文件里却还留着冲突标记，一 add 就把坏文件提交进去了。第一轮就在这里出过错，见附录。
- 一个提交解到一半想重来：`git checkout --conflict=merge <文件>` 把这个文件恢复成冲突状态。
- 整轮想放弃：`git rebase --abort`，回到第 3 步 rebase 之前的样子。

### 第 5 步　收尾检查

做什么：rebase 完成后，整体检查一遍，把发现的问题修好合回原提交。

**5.1 全部文件里不能留冲突标记**

```bash
n=0
for f in $(git diff $VNEW..HEAD --name-only); do
  [ -f "$f" ] || continue
  if grep -qE '^(<<<<<<<|=======|>>>>>>>)( |$)' "$f"; then echo "残留: $f"; n=$((n+1)); fi
done
echo "残留文件数: $n"
```

判据：`残留文件数: 0`。

**5.2 翻译文件都能读**

```bash
for f in website/src/i18n/locales/*.json; do
  python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$f" && echo "OK $f" || echo "坏 $f"
done
```

判据：全部是 `OK`。

**5.3 改过的 Python 文件没有语法错误**

```bash
for f in $(git diff $VNEW..HEAD --name-only -- '*.py'); do
  [ -f "$f" ] || continue
  python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$f" || echo "语法错: $f"
done
```

判据：没有任何"语法错"输出。

**5.4 版本号是官方的 vNEW**

```bash
grep '^__version__ = "' src/kiro_crew/__init__.py
grep '^version' pyproject.toml
grep '"version"' website/electron/package.json
```

判据：三处都是 `vNEW` 的数字（不带 `v`）。如果出现旧版本号，说明有发版提交没丢掉，回第 2 步查。

**5.5 跑相关测试**

只跑和我们改动有关的测试，**不跑全量**：

```bash
# 后端：跑我们改过、或者新加的测试文件
.venv/bin/python -m pytest <测试文件> -q

# 前端：
cd website && npx vitest run <测试文件> && cd ..
```

找"相关测试"：`git diff $VNEW..HEAD --name-only -- 'test/*' 'website/src/test/*'`，以及改过的源码对应的测试。

判据：通过的写"通过"，没通过的逐条写进本轮记录的"待适配"清单（第 7 步处理），不要为了变绿去改测试。
例外：规则 G 的数量断言，按规则 G 改。

**5.6 把修正合回原提交**

收尾时改的东西，要合进引入它的那条提交，不要单独留一条"修补"提交：

```bash
# 找出最早改这个文件的我们的提交
git log --oneline $VNEW..HEAD -- <文件> | tail -1
git add <文件>
git commit --fixup=<上面找到的提交号>
GIT_SEQUENCE_EDITOR=true GIT_EDITOR=true git rebase -i --autosquash --rebase-merges $VNEW
```

autosquash 会把所有提交重放一遍，可能再撞上已经解过的冲突。开了 rerere 的话会自动套用之前的解法，
确认一下结果，然后 `git add -A && GIT_EDITOR=true git rebase --continue`。

**5.7 停在分支上**

多轮 rebase 之后可能停在"没有分支"的状态（detached HEAD），要把分支挪过来：

```bash
git rev-parse --abbrev-ref HEAD      # 输出 HEAD 说明没在分支上
git branch -f $NEWLINE HEAD
git checkout $NEWLINE
```

判据：`git rev-parse --abbrev-ref HEAD` 输出 `release/vNEW-sync`，`git status --porcelain` 没有输出。
5.1 到 5.4 全部通过；5.5 没通过的都写进了记录。

### 第 6 步　追平

做什么：升版这段时间，旧线上又加了提交，要补接到新线上。

```bash
cd $WT
git log --oneline $SNAP..release/$VOLD      # 快照之后旧线新加的提交
```

没有输出：跳过这一步。

有输出：

```bash
NEWSNAP=$(git rev-parse release/$VOLD)     # 新的快照，写进记录
git checkout --detach $NEWLINE
git rebase -i --rebase-merges --onto $NEWLINE $SNAP $NEWSNAP
# 同样先把其中的发版提交、官方已有的提交改成 drop（按第 2 步的方法判断）
# 冲突按第 3 节规则解；完成后做第 5 步的检查
git branch -f $NEWLINE HEAD && git checkout $NEWLINE
SNAP=$NEWSNAP
```

说明：

- 只要旧线一直有人在加提交，这一步就可能要做好几次。
- 要和人约定一个**冻结时间**：冻结后旧线不再加功能，再做最后一次追平，然后进第 8 步切换。

判据：`git log $SNAP..release/$VOLD` 没有输出；或者剩下的每一条都在记录里写明了为什么不接。

### 第 7 步　适配

做什么：官方改了代码结构，我们的功能要改写才能继续工作。把这些事一条一条做完。

待适配清单来自三处：

- 第 4 步按规则 E、F 留下的待办
- 第 5.5 步没通过的测试
- 改动清单里标"待适配"的功能（见第 4 节第 6 条）

每一条：

1. 写清楚：哪个功能、官方把代码挪到了哪里、我们原来改的是哪几行（`git show <我们的提交> -- <文件>`）。
2. 在官方的新位置上重新实现我们的改动。
3. 跑对应的测试，通过后用第 5.6 步的方法合回原提交。

判据：清单清空；或者剩下的每一条都写明了原因，交给人决定。

规则 F 的条目（我们的功能让给了官方实现）**必须**交给人确认，不能自己决定就算完。

### 第 8 步　切换（要人批准才做）

做什么：让新线变成正式的发布线。**这一步每个操作都要先问人。**

1. 临时名改成正式名：

   ```bash
   git branch -m release/${VNEW}-sync release/${VNEW}
   ```

   如果正式名已被占用（第 1 步查过），先问人怎么处理那个旧分支和占着它的工作目录。

2. 推到我们自己的仓库：

   ```bash
   env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy git push -u bitbucket release/${VNEW}
   ```

3. 以后出镜像、开发都改用新线。镜像版本号换成 `vNEW` 的前缀，例如 `vNEW` 是 `v0.11.0`，镜像就从 `v0.11.<N>` 开始。

4. 改掉所有写着"当前发布分支是 release/vOLD"的说明，至少包括：

   - 工作区 steering：`.kiro/steering/kirocrew-dev-containers.md`
   - `docker/release-prod.md`
   - `docker/release-prod.sh` 里如果写死了分支名或版本前缀，也要改

   查漏：

   ```bash
   grep -rn "release/${VOLD}" .kiro/steering docker fork-ops
   ```

5. 旧线冻结，只修紧急问题。紧急修复要同时修到新线上。

判据：出镜像的说明里写的是新线；上面的 grep 只剩历史记录里的引用。

### 第 9 步　记录

做什么：把本轮经过写下来，让下一轮的人只看文档就能做。

1. 在 `docs/pitfall-notes/` 新建一篇小结，文件名 `<YYYYMMDD-HHMMSS>-upstream-sync-<vOLD>-to-<vNEW>.md`（北京时间），内容包括：
   - 本轮的 `vOLD`、`vNEW`、`SNAP`、领先和落后的数量
   - "要丢掉的提交"表
   - 遇到的冲突，各按哪条规则解的
   - 待适配清单和结果
   - 没做完的事
2. 在 `docs/pitfall-notes/README.md` 的索引里加一行。
3. 遇到第 3 节没写到的新冲突类型，补成一条新规则。
4. 本文件第 5 节附录里加一小节，链接到这篇小结。

判据：下一轮的人只看本文件和这篇小结，就知道该怎么做、上一轮留下了什么。

---

## 3. 冲突规则

每条规则都写了：**怎么认出来**、**怎么确认**、**怎么处理**。

看冲突时记住：rebase 里 `<<<<<<< HEAD` 那一边是**官方的**（加上我们已经接好的提交），
`=======` 下面到 `>>>>>>> <提交>` 那一边是**我们正在接的这条提交**。
`git show :2:<文件>` 是官方那一边的整个文件，`git show :3:<文件>` 是我们这一边的整个文件。

### 规则 A　发版提交

- 怎么认：只改了 `pyproject.toml`、`src/kiro_crew/__init__.py`、`website/electron/package.json`、`CHANGELOG.md`；
  标题多半带 `chore(release)` 或 `docs(changelog)`。冲突通常就出在版本号那一行和 CHANGELOG 开头。
- 怎么确认：`git show --stat <提交号>`，确认没有改别的文件。
- 怎么处理：第 2 步就标成 `drop`。漏掉的话，冲突时 `GIT_EDITOR=true git rebase --skip`，并补进"要丢掉的提交"表。

### 规则 B　官方已经有的提交

- 怎么认：标题里带 `(#数字)`，常常是两个编号，例如 `(#19243) (#19309)`：
  前一个是官方主线上的原始改动，后一个是它被搬到旧版本分支上的那次。
- 怎么确认：

  ```bash
  git log --oneline $VNEW | grep '#19243'     # 换成标题里的第一个编号
  ```

  查到了，再看一眼两边改的是不是同一件事：`git show --stat <官方提交号>`。
- 怎么处理：`GIT_EDITOR=true git rebase --skip`，写进"要丢掉的提交"表，依据写官方的提交号。
- git 自己认出来的，会提示"补丁内容已在上游"（英文 `patch contents already upstream`）并自动丢掉，不用管，记下来就行。

### 规则 C　翻译文件冲突

- 怎么认：冲突文件在 `website/src/i18n/locales/` 下面，是 `.json`。
- 怎么确认：不用确认，这类文件一律按下面处理。
- 怎么处理：**不要手动改括号和逗号**，用三方合并。以官方的为底，补进我们独有的条目；同一个条目两边都有时，以官方的为准。

  把下面整段复制执行，把 `F` 换成冲突的文件：

  ```bash
  F=website/src/i18n/locales/zh-CN.json
  git show :2:"$F" > /tmp/i18n.base.json      # 官方那一边
  git show $SNAP:"$F" > /tmp/i18n.old.json    # 旧线上的完整版本（我们全部的条目）
  git show :3:"$F" > /tmp/i18n.this.json      # 正在接的这条提交的版本
  git show $VNEW:"$F" > /tmp/i18n.vnew.json   # 官方新版本，备用
  python3 - "$F" <<'PY'
  import json, sys
  out = sys.argv[1]
  def load(p):
      try:
          return json.load(open(p, encoding="utf-8"))
      except Exception as e:
          print(f"读不出 {p}: {e}")
          return None
  base = load("/tmp/i18n.base.json")
  if base is None:
      # 官方那一边都读不出来，说明前一条提交已经被带坏了，改用官方新版本做底
      print("改用官方新版本做底，记得在第 5 步全量检查")
      base = load("/tmp/i18n.vnew.json")
  def merge(a, b):
      added = 0
      for k, v in b.items():
          if k not in a:
              a[k] = v
              added += 1
          elif isinstance(a[k], dict) and isinstance(v, dict):
              added += merge(a[k], v)
      return added
  n = 0
  for p in ("/tmp/i18n.old.json", "/tmp/i18n.this.json"):
      extra = load(p)
      if extra is not None:
          n += merge(base, extra)
  with open(out, "w", encoding="utf-8") as fh:
      json.dump(base, fh, ensure_ascii=False, indent=2)
      fh.write("\n")
  json.load(open(out, encoding="utf-8"))
  print(f"合并完成，补入 {n} 个我们独有的条目")
  PY
  grep -cE '^(<<<<<<<|=======|>>>>>>>)' "$F"     # 必须是 0
  ```

  合并后条目的先后顺序会变，不影响使用。官方仓库如果有检查翻译文件格式或顺序的测试，在第 5.5 步跑一下。

- 注意：旧线版本里有我们**后面提交才加**的条目，提前补进来不会出错，只是那几条提交接的时候不会再冲突。

### 规则 D　其它语言的文件

- 怎么认：冲突类型是"修改/删除"（英文 `modify/delete`）：官方改了某个语言文件，我们的提交把它删了。
- 怎么确认：我们只保留中英文四个文件：`en.json`、`en.manual.json`、`en-XA.json`、`zh-CN.json`。不在这四个里的就是。
- 怎么处理：

  ```bash
  git rm website/src/i18n/locales/<语言>.json
  ```

  官方新加的语言文件（我们的提交里没提到的）不会冲突，会被留下。第 5 步之后检查一下：

  ```bash
  ls website/src/i18n/locales/
  ```

  多出来的语言文件，以及 `website/src/i18n/style/` 里对应的说明和测试，按同样的决定删掉，删除写成一条单独的提交，标题说明"只保留中英文"。

### 规则 E　官方把代码挪了地方或拆开了

- 怎么认：冲突里官方那一边很短（一个函数调用、一行 import、一行赋值），我们这一边是一大段旧代码。
  例如官方那边只有 `{folderModal && renderFolderModal(scope, folderModal)}`，我们这边是几十行内联的组件。
- 怎么确认：找出我们这条提交**真正改了**哪几行：

  ```bash
  git show REBASE_HEAD -- <文件> | grep -E '^[+-]' | grep -vE '^(\+\+\+|---)'
  ```

  通常只有几行。冲突块里剩下的几十行都是旧代码，不是我们写的。

  再找官方把那段代码挪到了哪里：

  ```bash
  git grep -n '<官方那一边调用的函数名>' -- src website/src
  ```

- 怎么处理：
  1. 冲突块用官方那一边，我们那一边整段删掉。
  2. 把我们真正改的那几行，加到官方的新位置上。
  3. 检查没有**重复定义**（我们那一边带过来的函数，官方已经从别的文件 import 了）：

     ```bash
     git grep -n 'function <名字>\|const <名字> =\|def <名字>' -- <相关文件>
     ```

  4. 检查没有**引用已经删掉的名字**：删掉的变量、函数，`git grep` 一下还有没有地方在用。
  5. 有些改动在官方新结构里**找不到地方放**（官方把那个值改成了从别处算出来的），不要硬塞，写进待适配清单，第 7 步处理。

### 规则 F　官方已经正式做了我们做过的功能

- 怎么认：我们写过的一个函数，官方那边有一个**功能相同但名字不同**的版本，而且冲突的地方两边都在调用各自的函数。
  例如我们的 `_agents_dir_for(...)` 和官方的 `resolve_projected_spec(...)`，都是"先找用户级、再找项目里的助手"。
- 怎么确认：读两个函数的说明和代码，确认做的是同一件事。我们的提交里**另外**还有什么官方没有的东西，要单独列出来。
- 怎么处理：
  1. 用官方的实现，删掉我们的旧函数和调用。
  2. 删掉**只测旧函数**的测试文件，或其中的测试函数。删之前确认 `git grep -n '<旧函数名>'` 没有别的地方在用。
  3. 我们独有、官方没有的部分**保留**。
  4. **必须**写进待适配清单，标"让给官方，待人确认"，第 7 步交给人看。

### 规则 G　测试里写死的数量

- 怎么认：冲突里两边只差一个数字，例如一边是 `== 139`，另一边是 `== 155`。
- 怎么确认：这个数是"某个文件里有多少个函数"之类的统计，会随我们加的东西变。
- 怎么处理：
  1. 冲突时先用官方那一边的数字，继续 rebase。
  2. 全部接完后，跑这个测试：

     ```bash
     .venv/bin/python -m pytest <测试文件>::<测试函数> -q
     ```

     报错里会写真实的数，例如 `assert (36 + 130) == 139`，真实值就是 166。
  3. 把数字改成真实值，用第 5.6 步的方法合回最早改这个测试的那条提交。

### 规则 H　每条提交都冲突的文件

有些文件我们几乎每条提交都顺手改一点，官方也一直在改，结果每条提交都冲突。

现在知道的：

**`docs/system-specs/modules/learn-cron-dashboard.md`**

- 冲突块总是三行，依次是 `**Follow-up suggestions**`、`**Pull-request sources**`、`**Chat Folders**` 开头的三个超长段落。
- 处理规则，逐行比较两边：
  - 两边完全一样：照用。
  - `Follow-up` 和 `Pull-request` 两行：用官方那一边（官方一直在更新这两段，我们没改过）。
  - `Chat Folders` 这一行：用我们这一边（我们的文件夹功能一直在往这一段里加内容）。
  - 拿不准时：看我们这条提交在这个文件里改了什么，`git show REBASE_HEAD -- docs/system-specs/modules/learn-cron-dashboard.md`，改了哪一行，那一行就用我们的，其余用官方的。
- 段落太长，屏幕上看不清，用 python 按行号截断着看：

  ```bash
  python3 - <<'PY'
  L = open("docs/system-specs/modules/learn-cron-dashboard.md", encoding="utf-8").read().split("\n")
  for i, l in enumerate(L, 1):
      if l.startswith(("<<<<<<<", "=======", ">>>>>>>")) or (i > 1 and L[i-2].startswith(("<<<<<<<", "======="))):
          print(i, l[:150])
  PY
  ```

**`docs/pitfall-notes/README.md`**、**`docs/request-for-change/README.md`**

- 冲突是两边各在索引里加了几行。
- 处理：两边的行都留下，去掉冲突标记。

新发现的同类文件，补进这里。

### 通用注意

- **嵌套冲突**：冲突块里又出现了别的提交的标记（例如 `>>>>>>> <上一条提交>`），说明前一条提交已经被带坏提交了。
  当前这个文件按规则处理（翻译文件按规则 C，会自动改用官方新版本做底），并在第 5.1 步全量扫一遍，把坏的修好合回去。
- **autosquash 重放会再撞冲突**：第 5.6 步会把所有提交重放一遍。开了 `rerere` 就会自动套用之前的解法；没开就要再解一遍，按同样的规则。
- **输出太长**：冲突块几百行时，不要一次全打印。用 `grep -nE '^(<<<<<<<|=======|>>>>>>>)' <文件>` 先看标记在哪几行，再用 `sed -n '<起>,<止>p' <文件>` 分段看。单行特别长的文件用上面规则 H 的 python 截断着看。
- **规则都套不上**：停下来，把冲突块、我们这条提交改了什么（`git show REBASE_HEAD -- <文件>`）写进记录，问人。不要自己发明解法。

---

## 4. 治本建议

下面这些改动能让每一轮越来越省事。每条写了：问题、怎么改、改完的好处。
这些都是**单独的改动**，不要在升版这一轮里顺手做；要做就按正常的开发流程另开任务。

### 4.1 版本号不写死在代码里

- 问题：我们每次出 0.9.x 都要改 `src/kiro_crew/__init__.py`、`pyproject.toml`、`website/electron/package.json` 里的版本号，还要写 CHANGELOG。这些提交每一轮都和官方冲突，最后还要全部丢掉（规则 A）。
- 怎么改：我们自己出镜像时，版本号只在打包时填进去（`docker build --build-arg KIROCREW_VERSION=...` 已经有这个口子），源码里的版本号永远保持官方的。我们自己的更新记录写在 `fork-ops/` 下，不碰官方的 `CHANGELOG.md`。
- 好处：不再有发版提交，规则 A 这一类冲突消失。

### 4.2 我们自己的翻译单独放一个文件

- 问题：我们新功能的翻译直接加在官方的 `en.manual.json`、`zh-CN.json`、`en-XA.json` 里。官方也一直在加，每一轮都要做三方合并（规则 C），还容易把文件带坏。
- 怎么改：我们的翻译放进单独的文件（例如 `website/src/i18n/locales/fork.zh-CN.json`、`fork.en.json`），在加载翻译的地方或打包时合并进去。
- 好处：官方的翻译文件我们一行不改，规则 C 这一类冲突基本消失。

### 4.3 我们的功能接在官方代码外面

- 问题：我们直接改官方函数内部（例如在 `ChatSidebar.tsx`、`ChatPage.tsx` 的大函数里插几行）。官方一重构，这几行就没地方放（规则 E），或者整段被官方替换（规则 F）。
- 怎么改：新功能尽量写在我们自己的新文件里，通过官方已有的扩展点接进去（组件参数、钩子、配置开关）。实在要改官方函数，把改动压到最少的几行，并在那几行旁边注释 `fork:` 说明原因。
- 好处：官方重构时，我们的代码大多不受影响；要搬的时候，`git grep 'fork:'` 一下就能找全。

### 4.4 每次都冲突的文档，我们的内容拆到自己的文件

- 问题：`docs/system-specs/modules/learn-cron-dashboard.md` 这类官方大文档，我们几乎每条提交都在里面加一点，每条都冲突（规则 H）。
- 怎么改：我们功能的说明写在自己的文件里（例如 `fork-ops/specs/<功能>.md`），官方文档里最多加一行链接。
- 好处：规则 H 这一类冲突消失。

### 4.5 开 `git rerere`

- 问题：同一个冲突要解好几次。第 5.6 步 autosquash 重放、第 6 步追平，都会再撞上已经解过的冲突。第一轮就因此重解了好几次。
- 怎么改：每个升版工作目录开工就执行 `git config rerere.enabled true`（第 3 步已经写进去了）。
- 好处：git 记住解法，同样的冲突自动套用，只需要确认一下。

### 4.6 维护一份改动清单

- 问题：我们有几十条改动，散在一长串提交里。每一轮都要一条条去猜这条提交是做什么的、还需不需要、怎么验证。
- 怎么改：新建 `fork-ops/patch-ledger.md`（本文件只提出，清单另外写），按**功能**列：

  | 功能 | 相关提交 | 改了哪些文件 | 靠什么验证 | 本轮状态（保留 / 让给官方 / 待适配） |
  |---|---|---|---|---|

  每一轮第 7 步按它逐个核对，第 9 步更新它。
- 好处：升版从"猜每条提交"变成"对一张表"，也能看出哪些功能已经可以交还给官方。

### 4.7 我们的提交打上标记

- 问题：第 2 步要靠标题和文件去猜哪些是我们的、哪些是官方搬过来的。
- 怎么改：我们自己的提交，标题里统一带工单号，例如 `feat(assets): ... (ACP-2286)`，或者在提交说明最后加一行 `Fork-Feature: <功能名>`。
- 好处：`git log --grep='Fork-Feature'` 一下就能列出全部我们的改动，还能直接按功能分组，配合 4.6 的清单使用。

---

## 5. 附录：第一轮（v0.9.0 到 v0.10.0）的实际记录

下面的事实都在 2026-10-30（北京时间）用只读的 git 命令核对过。
这一轮是**先做后写**的，有几处做法和上面的流程不一样，已经注明。

### 5.1 基本数据

| 项 | 值 |
|---|---|
| `vOLD` | `v0.9.0` |
| `vNEW` | `v0.10.0` = `7b5d9b3857` |
| 旧线 | `release/v0.9.0` |
| 快照 `SNAP` | `76884c8bbb` |
| 领先（`v0.10.0..SNAP`） | 93 条 |
| 只算 `v0.9.0..SNAP` | 79 条 |
| 落后官方（`SNAP..v0.10.0`） | 1271 条 |
| 新线 | 临时名 `release/v0.10.0-sync`，提交 `38f21dc55e` |
| 新线工作目录 | `/home/jereh/repo/github.com/kirodotdev/KiroCrew-wt-v0.10-sync` |
| 新线上我们的提交 | 79 条（`git rev-list --count v0.10.0..release/v0.10.0-sync`） |
| 新线版本号 | `0.10.0` |

和流程不一样的地方：这一轮的起点用的是 `v0.10.0`（`--onto v0.10.0 v0.10.0`），所以待办里有 92 条，多出来的是官方自己在 0.9.0 分支上的提交，靠规则 A、B 一条条丢掉。
用 `v0.9.0` 当起点只有 79 条，更干净。下一轮按第 3 步，用 `vOLD` 当起点。

### 5.2 为什么用了临时名

| 分支 | 提交 | 情况 |
|---|---|---|
| 本地 `release/v0.10.0` | `cb1d5853c6` | 已存在，被工作目录 `/home/jereh/repo/github.com/kirodotdev/KiroCrew-wt-v0.10` 占着 |
| 官方 `origin/release/0.10.0` | `294fa0696b` | 官方的 0.10.0 分支，和 tag `v0.10.0` 不是同一个提交 |

所以新线先叫 `release/v0.10.0-sync`。

### 5.3 丢掉的提交

发版提交（规则 A），在待办里改成 `drop`：

| 提交 | 标题 |
|---|---|
| `13a24b1159` | chore(release): start the 0.9.0 insider line (0.9.0-rc.1 and its CHANGELOG) (#18356) |
| `1aa92dcd0a` | chore(release): drop the rc suffix for the 0.9.0 stable cut (#20949) |
| `8983b62091` | docs(changelog): cover the 0.9.0 release-branch backports (#20950) |
| `6900ea7cde` | docs(changelog): date 0.8.0 by its stable release, 2026-10-08 |

git 自动认出官方已有、直接丢掉的（规则 B）：

| 提交 | 标题 |
|---|---|
| `a6971256a5` | test: pin host free memory in the cron and eager-spawn tests |
| `3b9bcacd36` | test: give the readiness poll-gate tests their own model catalog cache |
| `7cb49e9493` | ci(release): give macOS notarization a 60 minute budget |
| `380e7f4029` | ci(release): upload release assets one at a time |
| `c2a5bb0b8a` | test(crew-log): stop two registry tests from retaining a write lease |
| `dbdb3e7848` | fix(update): stop the wheel fetch failing on a finished Content-Length body (#18200) (#19189) |
| `99e62538dd` | ci(release/0.9.0): backport stapler staple and validate retries (#21082) |

冲突时按 PR 编号查到官方已有、手动跳过的（规则 B）：

| 我们的提交 | 官方已有的提交 |
|---|---|
| `b4cf148542` fix(kas): run a reserved-id crewmate under a wire alias, not a refusal (#19243) (#19309) | `df801ca39e`（#19243），在 `v0.10.0` 里 |
| `a9ec7fc6c3` fix(mcp): park waiting tools off the worker so a wait stalls nobody (#18841) (#20631) | `d9990a26fe`（#18841），在 `v0.10.0` 里 |

### 5.4 各条规则的实例

- **规则 C（翻译文件）**：`en.manual.json`、`zh-CN.json` 是官方加了 `guideLayer`、我们加了 `projectType` 和 `studioPage`；`en-XA.json` 用三方合并，从旧线补入 175 个我们独有的条目。
- **规则 D（其它语言）**：`cdf18123d2`（feat: run aidlc config in a new folder's workspace directory）删掉了 bn、de、es、fr、hi、it、ja、ko、pt、ru 十个语言文件和 `website/src/i18n/style/` 里对应的说明与测试。新线现在只有 `en.json`、`en.manual.json`、`en-XA.json`、`zh-CN.json`。
- **规则 E（官方挪了代码）**：
  - 文件夹弹窗：官方改成 `website/src/pages/chat-sidebar/folderModal.tsx` 的 `renderFolderModal`。我们的 `nameOnly`、`createWorkspaceDir`、`defaultProjectType`、`projectType` 搬进了这个文件；`defaultProjectType` 还要加进 `website/src/pages/chat-sidebar/scope.ts` 的 `SidebarScope` 和 `ChatSidebar.tsx` 组装 `scope` 的那一处。
  - 应用面板：官方改成 `website/src/pages/chat/page/panelTabs.ts` 的 `useAppPanelReveal`。我们在它后面加回"每个聊天打开时自动开资产面板"的那段。
  - 输入框草稿：`ComposerDraftSync` 挪到了 `website/src/pages/chat/page/composerHost.ts`，`ChatPage.tsx` 里我们带过来的本地定义要删掉，否则重复定义。
  - 网关启动：`src/kiro_crew/slack/gateway.py` 里官方只剩 `run = _boot.run`，检查更新的启动挪到了 `src/kiro_crew/slack/gateway_runtime/service_boot.py`。我们的 `KIROCREW_DISABLE_UPDATE_CHECK` 判断搬到了那里。
  - 会话栏开关：`ChatPage.tsx` 里的 `sidebarOpen` 官方改成从一个 hook 里拿，我们"一个项目一个聊天就隐藏会话栏"的改动找不到地方放，留作待适配。
- **规则 F（让给官方）**：我们的 `_agents_dir_for` 换成官方 `src/kiro_crew/acp/harness/kas.py` 的 `resolve_projected_spec`（还有 `src/kiro_crew/acp/runtime.py` 里的调用），删掉了只测旧函数的 `test/test_kas_harness_project_agent.py`。我们独有的 `KAS_WORKSPACE_HOOKS_ENV` 和工作区 hooks 声明保留。背景见 `docs/pitfall-notes/20261022-171500-kas-project-agent-and-workspace-hooks.md`。
- **规则 G（写死的数量）**：`test/test_dashboard_files_composition_contract.py` 的 `test_every_base_definition_is_in_exactly_one_place`，冲突时两边是 139 和 155、161、165，最后跑测试得到真实值 166（`36 + 130`）。
- **规则 H（每条都冲突的文件）**：`docs/system-specs/modules/learn-cron-dashboard.md` 我们有 6 条提交改过它，每条都冲突，`docs/pitfall-notes/README.md` 冲突了两次。

### 5.5 被带坏后修好的

- `website/src/api/client/files.ts`：一条提交显示"自动合并"，文件里却留着冲突标记（官方的 `ProjectAwsProfile` 和我们的 `AidlcAsset*` 几个类型定义缠在一起），被 `git add -A` 带进了提交。收尾扫描时发现，用 fixup 修回 `feat: orchestration-driven AI-DLC assets panel with multi-tab viewer` 那条提交。
- `website/src/i18n/locales/en-XA.json`：同一条提交里也留了标记，下一条提交冲突时出现嵌套标记，改用官方新版本做底合并修好。
- 教训已经写进第 4 步的"注意"和第 3 节的"嵌套冲突"。

### 5.6 还没做完的事

1. `test/test_dashboard_files_composition_contract.py` 里 3 个测试没通过：
   - `test_the_moved_names_keep_their_base_shapes`
   - `test_every_global_an_owner_function_reads_is_bound_on_the_facade`
   - `test_the_routes_and_the_package_reach_the_facade_objects`

   原因：官方把 `src/kiro_crew/dashboard/handlers/files.py` 改成了"一个总入口 + 几个分文件"的结构，我们的 AI-DLC 资产代码（`aidlc_assets` 及它用到的 `combined_label`、`work_mode_label` 等）还是按老结构写的。属于第 7 步的适配。
2. "一个项目一个聊天"隐藏左边会话栏的那处（`sidebarOpen`），官方挪了地方，我们的改动还没接上。属于第 7 步的适配。
3. 快照之后旧线又加了提交，没有接进来：
   - 写计划时是 20 条（`76884c8bbb..5fa209d54e`）
   - 2026-10-30 核对时 `release/v0.9.0` 已到 `1bfda7cbd0`，`76884c8bbb..release/v0.9.0` 共 52 条

   属于第 6 步的追平。旧线还在持续加提交，需要先约定冻结时间。
4. 临时名 `release/v0.10.0-sync` 还没改成 `release/v0.10.0`，因为正式名被 `KiroCrew-wt-v0.10` 占着。属于第 8 步，要人决定。
5. 前端测试和完整的后端相关测试都还没跑。属于第 5.5 步。
6. 本轮小结还没写进 `docs/pitfall-notes/`。属于第 9 步。
