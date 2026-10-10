# 提交自己一篇笔记，踩出三个静默：正则的假 0、被 env 吞掉的报错、被我 restore 掉的别人的行

时间：20261010-202911 · 会话：kc-dag · 关联：ACP-2113 / ACP-2250、
[20261010-201810-shared-shard-dir-moved-under-the-merge.md](20261010-201810-shared-shard-dir-moved-under-the-merge.md)

收尾 i18n 缺口批次时，要把「我自己的填坑笔记 + 索引里我那一行」提交进去，而这篇笔记的
结论又要靠脚本核对。三个坑都长得像「工具一切正常」。

## 坑 1：我自己写的正则返回 0，我差点把它当成一条发现

核对我那笔提交往 README 加了哪几条索引，用了：

```
grep -oE '\[2026[0-9]{8}-[0-9]{6}-[a-z0-9-]+'
```

返回空。**而 diff 里那 5 行明明就在眼前**（同一轮另一条命令刚刚把它整个打出来）。
我当时的第一反应是「管道被谁吃了」，第二反应是「这笔提交真的没加索引行」——
后者更危险：它不是一个坏掉的工具，它会变成一条写进报告的假结论。

**根因**：`[0-9]` 前面那 4 个字符 `2026` 已经被字面量吃掉了，我却又写了 `{8}`——
整个模式要求日期段有 **12 位数字**，而时间戳只有 8 位。是最初级的数指头错误，
但报错形式是「0 匹配」，和「数据里确实没有」一模一样。

**修法**：写正则时不要「先写字面量再补量词」（会重复计数），要么整段都用 `[0-9]`
（`\[\d{8}-\d{6}-`），要么整段都写字面量。**并且任何「0」都要有正对照**：
同一轮里造一个已知必然命中的字符串喂给同一个模式，它不响，说明坏的是量具。
这次我造了 `t.txt` 一试，`grep -oE '\[2026[0-9]{8}'` 连一个自制样本都不匹配，
才当场定性成正则错而不是管道错。

## 坑 2：`subprocess.run(env={...})` 把报错一起吞了

为了不动主索引，用一次性索引造提交：`GIT_INDEX_FILE=<f>` + `commit-tree`。
第一次跑 `AssertionError: commit-tree produced nothing`，**git 其实把原因打出来了，
我把它扔了**——我的 `assert commit` 只看 stdout，stderr 留在 `CompletedProcess` 里没打印。

根因是 `env=` **整体替换**环境，不是合并：我只给了 `GIT_INDEX_FILE` 和 `PATH`，
`HOME` 没了 → 读不到全局 gitconfig → 没有 committer 身份 → `commit-tree` 拒写。
改成 `dict(os.environ, GIT_INDEX_FILE=idx)` 即通。

**教训不只是 env 的语义**：凡是「断言某个输出非空」的检查，失败分支必须同时打印 stderr
和退出码。我这一篇笔记的主题就是「静默的探针」，结果自己写的脚本当场又静默了一次。

## 坑 3（最贵）：我把别人正在写的共享 README `git restore` 掉了

想让提交里只含我那一条索引，最直接的做法是把 README 改回 HEAD 再加我那行。我敲了：

```
git restore --source=HEAD --staged --worktree docs/pitfall-notes/README.md
```

`--worktree` 把**盘上文件**也回滚了。这个文件是多会话共写的追加型索引：
tr-hi 刚把自己那篇（202455）的索引行追加进去且**尚未提交**，我这一回滚等于删了它的工作。

**怎么捞回来的**：因为那行曾被 `git add` 进索引，对象库里还留着整文件的 blob。
`git fsck --lost-found` 扫全库太慢（30s 超时，且 worktree 的 `.git` 是文件，
真正的对象库在 `git rev-parse --git-common-dir` 指向的主仓里），
正确姿势是**按 mtime 缩小范围**：

```bash
G=$(git rev-parse --git-common-dir)
find "$G/objects" -type f -newermt '<我动手的时间>'   # 2 个对象，秒回
git cat-file -p <那 2 个 hash> | grep -l '202455'
```

拿到 blob 后逐行还原，`md5` 自证，再确认 5 条共写索引行全在。

**教训**：
- **共写的文件不做「回滚式修改」**（`git restore --worktree`、`checkout -- <f>`、`stash` 同罪）。
  要「只提交我这一部分」，用**一次性索引**造提交（`read-tree <父>` + `update-index --cacheinfo`
  + `write-tree` + `commit-tree` + `update-ref <分支> <新> <旧>` 乐观锁），
  最后 `git reset`（mixed）同步索引——全程不碰工作树，别人永远看不到一个被裁短的 README
- 动手前先 `cp` 一份备份救了我一次，但**备份不是方案**：我备份的是 4 行的版本，
  第 5 行是备份之后才出现的，靠备份反而捞不回 202455
- 派工纪律里「共享工作树」那条说的就是这个：`docs/pitfall-notes/README.md` 这类
  索引文件在同一棵工作树里被多个会话追加，任何一次「整体重写」都在删别人

## 怎么避免

- **正则的 0 不是证据**。自带正对照：造一个必中的样本喂同一个模式
- **断言非空的地方，失败就打 stderr + rc**
- **共享文件只追加，不重写**；要产出「只含我的」提交，用一次性索引 + `update-ref` 乐观锁，
  别用任何会动工作树的回滚命令
- 顺带一条与本篇无关但同批挖到的：`jc jira issue get` 的返回是
  `{success, version, data}`，`data.status` 是**对象**不是字符串——
  `d['status']['name']`；`children` 是 `{parent,count,subtasks}`。
  解析这类 CLI 输出前先 `print(type(...))` 打一层，别照着记忆里的形状写
