# worktree 里 `.venv` 是符号链接：裸 `python -c` 量的是主仓，不是我这棵树

- 时间：2026-10-22
- 任务：ACP-2286 新建文件夹时自动创建项目目录（`feature/folder-workspace-dir`）
- 现象耗时：约 20 分钟（一次报错 + 一次「测试全绿但可能验错对象」的怀疑与验证）

## 现象

计划文档第 1 步给的检查命令：

```bash
.venv/bin/python -c "from kiro_crew.dashboard.chat_folders import folder_dir_name as f; ..."
```

报错：

```
ImportError: cannot import name 'folder_dir_name' from 'kiro_crew.dashboard.chat_folders'
  (/home/jereh/repo/github.com/kirodotdev/KiroCrew/src/kiro_crew/dashboard/chat_folders.py)
```

注意路径：**不是**我的 worktree（`KiroCrew-wt-folder-wsdir`），而是主仓。我刚刚明明在
worktree 的文件里加了这个函数。

更险的是：计划第 3 步的 `pytest test/test_chat_folder_workspace_dir.py` 同样不带
`PYTHONPATH`，它**全绿 14 passed**。全绿而代码可能没被加载——这是假绿的形状。

## 根因

1. worktree 的 `.venv` 是**符号链接**，指向主仓的 venv：

   ```
   .venv -> /home/jereh/repo/github.com/kirodotdev/KiroCrew/.venv
   ```

2. 那个 venv 里是 **editable 安装**，`.pth` 文件写的是**绝对路径**，指向主仓的 `src`：

   ```
   $ cat .venv/lib/python3.12/site-packages/__editable__.kirocrew-0.9.0.pth
   /home/jereh/repo/github.com/kirodotdev/KiroCrew/src
   ```

   `import kiro_crew` 就按这一行进主仓，与我当前在哪个目录无关。所以裸 `python -c`
   永远加载主仓那份代码，`ImportError` 是**必然**的，与我的改动无关。

3. pytest 不犯这个错，纯属巧合中的巧合（但是可证的）：`setup.cfg` 里

   ```ini
   pythonpath = src
   ```

   是**相对 rootdir** 解析的，而 rootdir 是我的 worktree（pytest 输出里
   `rootdir: /home/jereh/.../KiroCrew-wt-folder-wsdir`）。`src` 排在 `sys.path` 最前，
   盖过 `.pth` 里的主仓路径 → 加载的是我这棵树。

## 验证（不是猜的，两条都跑了）

同一批用例，带与不带 `PYTHONPATH=src` 都是 14 passed；再用**正对照 + 负对照**确认这把尺有效：

```bash
# 负对照：主仓那份代码里根本没有这个特性
$ grep -c "FOLDER_WORKSPACE_ROOT" /home/jereh/.../KiroCrew/src/kiro_crew/dashboard/chat_folders.py
0
```

主仓 0 命中，而测试全绿 → 说明 pytest 加载的确实不是主仓那份，否则第一个用例就红。
裸 `python -c` 则相反：它 ImportError，正说明它加载的是 0 命中的那一棵树。

## 修法

- **裸 `python -c` / 任何不经 pytest 的导入检查**，一律加 `PYTHONPATH=src`，并在输出里
  打印 `m.__file__` 自证是哪棵树：

  ```bash
  PYTHONPATH=src .venv/bin/python -c "import kiro_crew.dashboard.chat_folders as m; print(m.__file__)"
  # → .../KiroCrew-wt-folder-wsdir/src/kiro_crew/dashboard/chat_folders.py
  ```

- pytest 侧照计划的命令跑即可（`pythonpath = src` 已经把它们隔开），但**第一次跑要在
  输出里确认 `rootdir` 是自己的 worktree**。

- 顺带一条同类坑：`scripts/check_black_formatting.py` 用系统 `python3` 跑会
  `ModuleNotFoundError: No module named 'black'` 然后以 123 退出——**看着像格式门禁红了**，
  其实是量具没装工具。用 `.venv/bin/python scripts/check_black_formatting.py`。

## 怎么避免

- 在 worktree 里做「导入级」验证之前，先跑一次 `PYTHONPATH=src <py> -c "import <mod>; print(<mod>.__file__)"`，
  确认打印出来的路径在这个 worktree 里。**任何「我验过了」的结论，都要能在输出里指出它跑的是哪棵树。**
- 不要相信 worktree 里的 `.venv` 是「本地的」——它可能是符号链接，venv 内的 editable `.pth`
  里那个绝对路径才是真相：`cat .venv/lib/python*/site-packages/__editable__*.pth`
- 测试全绿 ≠ 加载了你的代码。判据是**负对照**：被审特性在主仓里 0 命中，测试还全绿，才算数。
