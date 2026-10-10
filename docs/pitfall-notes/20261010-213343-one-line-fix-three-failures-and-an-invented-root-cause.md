# 改一行提交，连踩三坑，还给失败编了个假根因

时间：2026-10-10 21:33
场景：收工之后发现自己的笔记给门添了 2 条新 finding（`docs_lint` 的
`line citations in prose` 会罚 prose 里「文件路径 + 行号」那种写法，见
`check_line_refs`）。要改的就是我自己那一行：把带行号的引用换成
`scripts/docs_lint.py` 的 `check_links`。
在一个**多会话共用的工作树**里提交这一行，连着失败三次，第四次才成——
而且中途我给第一次的失败**当场写进代码注释的根因是编的**。

## 坑 1：CAS 报绿的**空提交**

**现象**：脚本里 `update-index` 报 `option 'cacheinfo' expects <mode>,<sha1>,<path>`，
但紧接着 `update-ref CAS succeeded` 也报了，分支确实多了一笔。
`git diff --stat <父> <新>` 是**空的**——提交里什么内容都没有。

**根因**：我的 `git()` 辅助函数返回 `r.stdout` **没 `.strip()`**，于是
`f"100644,{blob},{path}"` 里的 blob 带了一个尾随换行，参数被切成三段变成四段。
`update-index` 失败 → 一次性索引里什么都没改 → `write-tree` 把**父提交的原树**
又吐了一遍 → `commit-tree` 造出一个空提交 → `update-ref` 的乐观锁只看「旧值对不对」，
**旧值当然对**，于是它高高兴兴地把一个空提交推上去了。

**教训**：`update-ref` 的 CAS 保证的是「我没踩别人的提交」，**不保证「我这笔有内容」**。
移动 ref 之前必须先看 `git diff --stat <父> <新>` 的输出本身，而不是看步骤回执。

## 坑 2：我把**共享索引**写坏了（同一个坑的第二面）

**现象**：第二次跑，`update-index rc=0`，但下一句断言
`the index entry is MY blob, not tip's` **FAIL**，回显里的 hash 是父提交的旧值。
跑完之后 `git status` 显示**我自己的**笔记是 `MM`。

**根因**：这一版我把 `read-tree` / `update-index` / `write-tree` 分散在两个辅助函数里，
其中 `gerr()` **没有 env 形参**——`GIT_INDEX_FILE` 是在**调用时**由 env 决定的，
不是在我定义函数时。于是那几条 plumbing **命中的是仓库真实的 `.git/index`**：
我的新 blob 进了共享索引，而 HEAD 与工作树里还是旧文本。

这正是我自己 10-10 20:58 那篇
`20261010-205816-cacheinfo-without-add-left-a-shared-index-half-synced.md` 记的坑的**第二面**：
那次是「半完成循环」，这次是「env 没传到」。同一句话再次成立——
**共享索引上一次静默的错误写入 = 别人下一次 `git commit` 提交出错误内容且毫无报错**。

**修法**：`git update-index --cacheinfo 100644,<HEAD 的 blob>,<我那一条路径>`
单条修回（**不 `reset`、不 `read-tree`**，那会连带别人的暂存），
改完逐路径核对「只有一条变了，别人那条一模一样」。

**顺带的教训（写在我自己的笔记里，之前一直没照做）**：那篇笔记的「修法」教人
**提交完之后把共享索引同步成新提交的样子**。今天才明白这一步本身就是多余的陷阱——
正确的收尾是**一次性**的
`git checkout <我的提交> -- <我的路径>`：它同时写索引与工作树、只写这一条路径、
没有中间状态。要分四条 `--cacheinfo` 手工同步，就必然存在「第三条失败」的世界线。

## 坑 3：`splitlines(keepends=True)` 让解析**恒为 0 命中**

**现象**：第三版我干脆**不碰索引**，改用 `ls-tree` + `mktree` 重建树。
第一条断言就 `my note is one entry of that tree :: 0 matched`。

**根因**（实测见 `/home/jereh/scratch/acp2113-gap/hi/why_zero_matched.py`，
四种解析方式在同一批字节上跑）：

```
notes tree 9402f3b330: 11114 bytes, 97 lines
first record, repr: '100644 blob 1b79dbdc...\t2026092...'
  contains NUL: False   contains TAB: True
  v3.0 原样 (splitlines(keepends=True)): 0
  同一批字节 splitlines() (去掉换行):        1
  keepends 但对名字 rstrip("\n"):            1
  改用 substring 而不是相等:                  1
root 树找 `docs`: keepends=0   no-keepends=1
```

`keepends=True` 把行尾 `\n` 留在**名字字段**上，`name == NOTE` 对每一行都是 False。
零命中的不是数据，是我的比较对象一直带着一个看不见的 `\n`。

**修法**：解析按行切就 `splitlines()`；要留结尾就显式 `rstrip("\n")`。
并且**任何「0 命中」的断言都要配一条正对照**（同一批字节上换一个已知在的名字必须命中 1），
否则「0 matched」和「我的模式根本没见过数据」长得一模一样。

## 坑 4（最该记住的）：我给坑 3 **当场编了一个假根因**

改那一版代码时，我在注释里写：

> `ls-tree` 的文本模式把 NUL 变成 `/0` 和 `\0`，所以 naive split 找不到字段，
> 也找不到名字叫 `docs` 的条目

**这句是假的。** 上面实测：`contains NUL: False`，分隔符就是普通 TAB + 换行。
我写它的时候**一次都没有跑过**——它是「失败现场 + 我的先验」拼出来的解释，
顺手写进注释，读起来比「我不知道」体面得多。

这与我今天更早承认的两次一模一样（把 0 命中归因于行连续 `\`、
给一次都没跑过的脚本安根因），**区别只是这次它落在一个会被别人读到的地方**。
而且它落在的正是「解释一个失败」这个环节——失败越莫名其妙，我编得越起劲。

## 怎么避免

- **移动 ref 之前，看 diff 本身**：`git diff --stat <父> <新>` 空输出 = 你这笔是空的，
  任何「CAS 成功」都不构成反证
- **plumbing 一律显式传 env，并且别让两条辅助函数走不同的 env 路径**；
  更稳的做法是**根本不碰索引**：`ls-tree -z` + `mktree` + `commit-tree` +
  `update-ref <分支> <新> <旧>`，全程只读对象库，失败的最坏结果是「没提交」而不是「别人提交错东西」
- **改完之后的收尾用 `git checkout <rev> -- <路径>` 一次做完**，
  不要分多条 `--cacheinfo` 去「同步共享索引」——多步就是在制造半完成世界线
- **换树重建要走满层数**：仓库根 → `docs` → `pitfall-notes` → 文件，**三级**。
  只走两级会把整个 `docs/` 换成「一堆笔记的目录清单」，
  而且这个错误要到下一次 `rev-parse` 才暴露——每换一级就
  `git diff-tree -r --name-only <旧树> <新树>` 断言「只有我那一条」
- **给失败写解释之前先跑一遍**，跑完之前用「原因未知」占位。
  写在注释/笔记里的假根因比没有根因更贵：它会被下一个人在它上面继续盖楼
- 「0 命中 / 0 新增 / 0 死链」这类否定结论，一律配一条**正对照**（同一批输入、
  一个已知存在的样本），正对照不亮就说明量具没通电
