# 实施计划：新建文件夹只填名称 + 自动创建 ~/workspaces/<目录名>

- 需求（Spec）：[../rfc-folder-workspace-dir.md](../rfc-folder-workspace-dir.md)
- Jira：ACP-2286
- 基线分支：`release/v0.9.0`
- 写给：执行开发的会话。**照步骤做，不要自己加功能，不要改本文没提到的文件。**

---

## 0. 开工前必读（5 分钟）

1. 读需求文档 `docs/request-for-change/rfc-folder-workspace-dir.md` 全文。
2. 读仓库根 `AGENTS.md` 里「Git」「The gate before you commit」两节，以及 `website/AGENTS.md`。
3. 关键规矩：
   - 只在**你自己的 worktree** 里改，提交到你自己的分支。**不许 push，不许合并，不许 `git stash`。**
   - 不改 `CHANGELOG.md`。
   - 不加任何新的界面文字（i18n key）。
   - Python 格式化只格式化你改过的文件：`black --target-version py310 <文件>`，**不要**跑 `black src/kiro_crew test`。
   - 不许 `--no-verify`。

## 1. 现状（as-is，已核对）

| 位置 | 现在做什么 |
|---|---|
| `src/kiro_crew/dashboard/chat_folders.py` `api_chat_folder_create`（约 1463 行起） | 读 body，调 `create_folder_record(..., project_dir=str(body.get("project_dir") or ""), ...)`，201 返回记录 |
| 同文件 `create_folder_record`（约 1197 行起） | 用 `_validate_project_dir` 和 `_folder_project_overlap_denied` 校验 `project_dir`，加锁追加到 `state._folders` |
| 同文件 `_validate_project_dir`（约 545 行） | 空串直接通过；否则要求绝对路径、不敏感、目录已存在 |
| 同文件 `_folder_declared_project`（约 592 行） | 沿 `parent_id` 往上找最近一个填了 `project_dir` 的文件夹，返回原始串 |
| 同文件 `_audit_origin(request)` | 返回 `(source, caller)`；浏览器本人请求时 `source == "dashboard"` |
| 同文件 `folder_principal(state, request)` | 本人返回 `""`；应用/成员返回非空 |
| `website/src/components/FolderConfigModal.tsx` | `mode: 'create' \| 'edit'`，两种模式都渲染全部 7 个字段 |
| `website/src/pages/ChatSidebar.tsx` 约 6782 行 | 渲染 `<FolderConfigModal .../>`；`onSubmit` 的 create 分支调 `createFolderMutation.mutateAsync({...})` |
| `website/src/pages/chat-sidebar/folders.ts` 约 373 行 | `createFolderMutation`，调 `api.createChatFolder(name, parentId, config)` |
| `website/src/api/client/chatOrganization.ts` 约 50 行 | `createChatFolder(name, parentId?, config?)` POST `/api/chat/folders` |

## 2. 设计（to-be）

### 2.1 目录名规则（纯函数 `folder_dir_name`）

输入文件夹名称，输出一个安全的单级目录名：

1. `strip()` 去首尾空白。
2. 把 `/`、`\`、以及所有 `ord(c) < 32` 的控制字符换成 `-`。
3. 把连续空白（`\s+`）换成一个 `-`。
4. 去掉首尾的 `.` 和 `-`（`strip(".-")`）。
5. 截断到 100 个字符。
6. 结果是空串、`.` 或 `..` 时，返回 `"folder"`。
7. 中文等 Unicode 字符**保留**。

例子：`"todo"→"todo"`；`"  my app  "→"my-app"`；`"a/b"→"a-b"`；`".."→"folder"`；`"订单 系统"→"订单-系统"`；`"..hidden"→"hidden"`。

### 2.2 目录位置规则（`_plan_folder_workspace_dir`）

1. `base`：用 `_folder_declared_project(folders, parent_id)` 找最近上级的 `project_dir`；
   找到且 `_validate_project_dir(raw)` 无错，就用校验后的路径；否则
   `base = os.path.realpath(os.path.expanduser(FOLDER_WORKSPACE_ROOT))`。
2. `name = folder_dir_name(文件夹名称)`。
3. 已占用集合 `taken = { 所有文件夹记录里非空的 project_dir }`。
4. 候选：`os.path.join(base, name)`；若它在 `taken` 里，依次试 `name-2`、`name-3` …… 到 `name-99`；
   都占用就抛 `FolderCreateError("no free directory name", "workspace_dir_exhausted")`。
5. 返回候选路径（此时**不**建目录）。

常量：在 `chat_folders.py` 顶部常量区加

```python
#: Default parent directory for the project directory a sidebar folder create
#: makes when ``create_workspace_dir`` is set (rfc-folder-workspace-dir).
FOLDER_WORKSPACE_ROOT = "~/workspaces"
```

### 2.3 接口行为（`POST /api/chat/folders` 新字段）

新的可选 body 字段 `create_workspace_dir`：

| 情况 | 结果 |
|---|---|
| 字段不存在或 `false` | 和现在完全一样，不建目录 |
| 不是 bool（如 `"true"`、`1`） | 400，`code: "create_workspace_dir_invalid"` |
| `true` 且 body 里 `project_dir` 非空 | 400，`code: "create_workspace_dir_conflict"` |
| `true` 且调用方不是本人（`rl_source != "dashboard"` 或 `request_app != ""`） | 403，`code: "create_workspace_dir_forbidden"`，并写 SEL denied |
| `true` 且是本人 | 算路径 → 建目录 → 把路径作为 `project_dir` 传给 `create_folder_record` |

建目录：`os.makedirs(path, exist_ok=True)`。记下「这次之前目录是否已存在」。
文件系统操作（realpath、isdir、makedirs、rmdir）**一律**用 `await asyncio.to_thread(...)`，不能直接在事件循环里调。

失败回滚：`create_folder_record` 抛任何异常时，如果目录是**这次新建的**，并且是空的
（`not os.listdir(path)`），就 `os.rmdir(path)`（异常吞掉只记日志），然后让原异常继续走原有的 except 分支。

成功后写一条 SEL：

```python
sel().log_api_access(
    caller=caller,
    operation="chat.folder_workspace_dir",
    outcome="allowed",
    source=source,
    resources=path,
)
```

### 2.4 前端行为

- `FolderConfigModal` 加一个可选 prop：`nameOnly?: boolean`（默认 `false`）。
  当 `mode === 'create' && nameOnly` 时，**只**渲染：出错提示 `ErrorNotice`、只读「位置」面包屑、名称输入框。
  颜色、图标、标签、项目目录、额外引导目录、默认智能体 6 块都不渲染。其余逻辑（提交、IME、回车提交）不变。
- `ChatSidebar.tsx` 渲染 `FolderConfigModal` 时加 `nameOnly={folderModal.mode === 'create'}`；
  create 分支提交时，额外传 `createWorkspaceDir: true`。
- `folders.ts` 的 `createFolderMutation` 参数类型加 `createWorkspaceDir?: boolean`，
  调接口时把 `create_workspace_dir: v.createWorkspaceDir ? true : undefined` 放进 config。
- `chatOrganization.ts` 的 `createChatFolder` 的 `config` 类型加 `create_workspace_dir?: boolean`。
- `SchedulePage.tsx` **不改**（它不传 `nameOnly`，行为不变）。

## 3. 开发步骤（按顺序，每步做完跑它的检查）

### 步骤 1：后端纯函数 + 常量

文件：`src/kiro_crew/dashboard/chat_folders.py`

1. 在模块顶部常量区（如 `MAX_FOLDER_STEERING_DIRS` 附近）加 `FOLDER_WORKSPACE_ROOT`（见 §2.2）。
2. 在 `_validate_project_dir` 函数**下面**加：

```python
_DIR_NAME_BAD_CHARS = re.compile(r"[/\\\x00-\x1f]")
_DIR_NAME_SPACES = re.compile(r"\s+")


def folder_dir_name(name: str) -> str:
    """Map a folder name to one safe directory segment (rfc-folder-workspace-dir §2.1)."""
    out = _DIR_NAME_BAD_CHARS.sub("-", name.strip())
    out = _DIR_NAME_SPACES.sub("-", out)
    out = out.strip(".-")[:100]
    if out in ("", ".", ".."):
        return "folder"
    return out


def _plan_folder_workspace_dir(
    folders: list[dict[str, Any]], parent_id: str, name: str
) -> str:
    """Pick the directory a ``create_workspace_dir`` folder create makes (§2.2).

    Blocking (realpath/isdir): call through ``asyncio.to_thread``.
    """
    base = ""
    raw_parent, err = _folder_declared_project(folders, parent_id) if parent_id else (None, None)
    if raw_parent and not err:
        resolved, verr = _validate_project_dir(raw_parent)
        if not verr:
            base = resolved
    if not base:
        base = os.path.realpath(os.path.expanduser(FOLDER_WORKSPACE_ROOT))
    taken = {
        str(f.get("project_dir") or "")
        for f in folders
        if isinstance(f, dict) and f.get("project_dir")
    }
    stem = folder_dir_name(name)
    for i in range(1, 100):
        candidate = os.path.join(base, stem if i == 1 else f"{stem}-{i}")
        if candidate not in taken:
            return candidate
    raise FolderCreateError("no free directory name", "workspace_dir_exhausted")
```

   - 确认文件顶部已经 `import re`、`import os`、`from typing import Any`；没有就加。
   - `FolderCreateError` 在本文件里已定义，直接用；如果它定义在 `_plan_folder_workspace_dir` 之后，
     把这两个函数挪到 `FolderCreateError` 定义之后。

检查：`python3 -c "from kiro_crew.dashboard.chat_folders import folder_dir_name as f; print(f('a/b'), f('..'), f('  my app '))"`
应输出 `a-b folder my-app`（在 venv 里跑：`.venv/bin/python`）。

### 步骤 2：后端接口

文件同上，函数 `api_chat_folder_create`。在 `parent_id = str(body.get("parent_id") or "")` 这一行**之后**、
`try: folder = await create_folder_record(` **之前**插入：

```python
    raw_flag = body.get("create_workspace_dir", False)
    if not isinstance(raw_flag, bool):
        return web.json_response(
            {"error": "create_workspace_dir must be a boolean", "code": "create_workspace_dir_invalid"},
            status=400,
        )
    project_dir_in = str(body.get("project_dir") or "")
    made_dir = ""  # set only when THIS request created the directory
    if raw_flag:
        if project_dir_in.strip():
            return web.json_response(
                {
                    "error": "create_workspace_dir cannot be combined with project_dir",
                    "code": "create_workspace_dir_conflict",
                },
                status=400,
            )
        if rl_source != "dashboard" or request_app:
            sel().log_api_access(
                caller=request_app or rl_caller,
                operation="chat.folder_workspace_dir",
                outcome="denied",
                source="not_person",
                resources=f"parent={parent_id}",
                error="only the person may create a folder workspace directory",
            )
            return web.json_response(
                {
                    "error": "only the dashboard owner may create a folder directory",
                    "code": "create_workspace_dir_forbidden",
                },
                status=403,
            )
        folders_snapshot = [dict(f) for f in state._folders]
        try:
            planned = await asyncio.to_thread(
                _plan_folder_workspace_dir,
                folders_snapshot,
                parent_id,
                str(body.get("name") or ""),
            )
        except FolderCreateError as exc:
            return web.json_response({"error": str(exc), "code": exc.code}, status=400)
        existed = await asyncio.to_thread(os.path.isdir, planned)
        try:
            await asyncio.to_thread(os.makedirs, planned, exist_ok=True)
        except OSError as exc:
            return web.json_response(
                {"error": f"cannot create directory: {exc}", "code": "workspace_dir_create_failed"},
                status=400,
            )
        if not existed:
            made_dir = planned
        project_dir_in = planned
```

然后把下面 `create_folder_record(` 调用里的
`project_dir=str(body.get("project_dir") or ""),` 改成 `project_dir=project_dir_in,`。

再把整个 `try: folder = await create_folder_record(...) ... except ...` 包上回滚：
最简单的做法是在**每一个** `except ... as exc:` 分支的第一行加 `await _drop_made_dir(made_dir)`。
在文件里（`_plan_folder_workspace_dir` 下面）加这个辅助函数：

```python
async def _drop_made_dir(path: str) -> None:
    """Remove a directory THIS request created, only while it is still empty."""
    if not path:
        return

    def _rm() -> None:
        try:
            if os.path.isdir(path) and not os.listdir(path):
                os.rmdir(path)
        except OSError:
            logger.warning("could not remove unused folder directory %s", path, exc_info=True)

    await asyncio.to_thread(_rm)
```

（确认文件里有 `logger = logging.getLogger(__name__)`；没有就用 `logging.getLogger(__name__).warning(...)`。）

在函数末尾 `return web.json_response(folder, status=201)` **之前**，如果 `raw_flag` 为真，写成功 SEL：

```python
    if raw_flag:
        sel().log_api_access(
            caller=caller,
            operation="chat.folder_workspace_dir",
            outcome="allowed",
            source=source,
            resources=project_dir_in,
        )
```

（`source, caller = _audit_origin(request)` 这一行已经在 return 前面，放在它之后。）

**注意 `folder.get("reused")` 那个 200 分支**：它只在非本人调用时出现，本人路径走不到；不用处理。

检查：`.venv/bin/python -c "import kiro_crew.dashboard.chat_folders"` 不报错。

### 步骤 3：后端测试

新建 `test/test_chat_folder_workspace_dir.py`。**照抄** `test/test_chat_folder_icons.py` 里的
`_state`、`_make_app`、`HEADERS` 三个辅助（复制到新文件，名字不变）。先确认 `HEADERS`
发出的请求在 `_audit_origin` 里算 `"dashboard"`（看 `_audit_origin` 实现）；如果不是，用不带内部密钥头的普通请求。

每个用例开头：

```python
    root = tmp_path / "workspaces"
    monkeypatch.setattr(chat_folders, "FOLDER_WORKSPACE_ROOT", str(root))
```

要写的用例（每个都用 `TestClient(TestServer(_make_app(state)))`，`@pytest.mark.asyncio`）：

1. `test_flag_creates_top_level_dir`：POST `{"name": "todo", "create_workspace_dir": True}` →
   201；`(root / "todo").is_dir()`；返回体 `project_dir == os.path.realpath(root / "todo")`。
2. `test_no_flag_creates_nothing`：POST `{"name": "todo"}` → 201；`not root.exists()`；`project_dir` 为空或不存在。
3. `test_nested_under_parent_project_dir`：先建 `parent_dir = tmp_path / "proj"; parent_dir.mkdir()`，
   POST `{"name": "p", "project_dir": str(parent_dir)}` 拿到 id；再 POST
   `{"name": "api", "parent_id": <id>, "create_workspace_dir": True}` → `(parent_dir / "api").is_dir()`。
4. `test_same_name_gets_suffix`：连续两次 POST `{"name": "todo", "create_workspace_dir": True}` →
   第二次 `project_dir` 以 `todo-2` 结尾，两个目录都存在。
5. `test_existing_unlinked_dir_is_reused`：先 `(root / "todo").mkdir(parents=True)` 并在里面写个文件，
   POST 带开关 → 201，文件还在。
6. `test_flag_must_be_bool`：`"create_workspace_dir": "true"` → 400，`code == "create_workspace_dir_invalid"`。
7. `test_flag_conflicts_with_project_dir`：开关 + `project_dir` → 400，`code == "create_workspace_dir_conflict"`，`not root.exists()`。
8. `test_failed_create_removes_new_dir`：用 `patch.object(chat_folders, "create_folder_record", AsyncMock(side_effect=chat_folders.FolderCreateError("boom")))`
   → 400，并且 `not (root / "todo").exists()`。

外加纯函数参数化测试 `test_folder_dir_name`，覆盖 §2.1 的 6 个例子。

检查（必须全过）：

```bash
.venv/bin/python -m pytest test/test_chat_folder_workspace_dir.py -q
.venv/bin/python -m pytest test/test_chat_folder_icons.py test/test_chat_folder_steering_dirs.py test/test_chat_folder_ownership.py test/test_chat_folder_audit_origin.py test/test_chat_folder_scaffold.py -q -n auto --dist loadgroup
```

### 步骤 4：前端 API 与 mutation

1. `website/src/api/client/chatOrganization.ts` 约 50 行：`createChatFolder` 的 `config` 类型里加
   `create_workspace_dir?: boolean`。实现不用改（已经 `...(config ?? {})`）。
2. `website/src/pages/chat-sidebar/folders.ts` 约 373 行：`mutationFn` 参数类型加
   `createWorkspaceDir?: boolean`；传给 `api.createChatFolder` 的对象里加一行
   `create_workspace_dir: v.createWorkspaceDir ? true : undefined,`。

### 步骤 5：前端弹窗

文件：`website/src/components/FolderConfigModal.tsx`

1. `interface Props` 里加：

```ts
  /** create only: show just the name field; the server creates the folder's
   *  directory (rfc-folder-workspace-dir). Ignored when mode='edit'. */
  nameOnly?: boolean
```

2. 函数参数解构里加 `nameOnly`。
3. 在 `const trimmedName = ...` 附近加：`const minimal = mode === 'create' && !!nameOnly`。
4. 在 JSX 里，把下面 6 块各自用 `{!minimal && ( ... )}` 包起来（**不要**删代码，只包一层）：
   颜色（`{/* Color — ...` 那个 div）、图标（`{/* Icon — ...` 那个 label 以及它后面的 iconErr 提示所在的同一个 label）、
   标签（`{availableTags === undefined ? ... }` 整个三元表达式）、项目目录（`{/* Project directory */}` 那个 div）、
   额外引导目录（`{/* Extra steering directories ...` 那个 div）、默认智能体（`{/* Default agent ...` 那个 div）。
5. 名称输入框、位置面包屑、`ErrorNotice`、footer 按钮**不动**。

### 步骤 6：侧边栏接线

文件：`website/src/pages/ChatSidebar.tsx` 约 6782 行的 `<FolderConfigModal`：

1. 加 prop：`nameOnly={folderModal.mode === 'create'}`。
2. `onSubmit` 里 `if (folderModal.mode === 'create') { await createFolderMutation.mutateAsync({ ... })`
   的对象里加一行 `createWorkspaceDir: true,`（其余字段保持不变）。

### 步骤 7：前端测试

文件：`website/src/test/FolderConfigModal.test.tsx`（已存在，照它现有用例的渲染方式写）。加两个用例：

1. `nameOnly` + `mode="create"`：能找到 `data-testid="folder-config-name"`；
   找不到 `folder-config-project-dir`、`folder-config-color-reset`、`folder-config-icon`、`folder-config-browse`、
   `folder-config-steering-add`（用 `queryByTestId(...)` 断言为 `null`）。
2. `nameOnly` + `mode="edit"`（传一个 folder）：`folder-config-project-dir` **仍然存在**。

不要用 sleep / `waitForTimeout`；遵守 `website/AGENTS.md` 的确定性规则。

检查：

```bash
cd website && npx vitest run src/test/FolderConfigModal.test.tsx
cd website && npx tsc -p tsconfig.app.json --noEmit
```

### 步骤 8：更新系统规格（同一个提交里）

文件：`docs/system-specs/modules/learn-cron-dashboard.md`，「**Chat Folders**」那一大段里
`POST /api/chat/folders (create; body {name, parent_id?, project_dir?, default_agent?, color?, icon?, tags?}` 处：

- body 列表里加 `create_workspace_dir?`。
- 紧跟在 create 的描述后面加一句（英文，和这段一致）：
  "`create_workspace_dir: true` (person callers only, else 403 `create_workspace_dir_forbidden`; a non-bool is 400 `create_workspace_dir_invalid`; combined with a non-empty `project_dir` it is 400 `create_workspace_dir_conflict`) makes the server create the folder's project directory before the record is stored: `<nearest ancestor project_dir>/<dir name>`, else `~/workspaces/<dir name>` (`FOLDER_WORKSPACE_ROOT`), where the dir name is `folder_dir_name(name)` and a directory another folder already holds gets a `-2`…`-99` suffix; an existing unlinked directory is reused, a directory this request created is removed again (only while empty) when the create fails, and renaming or deleting the folder never touches the directory. The sidebar's New folder modal shows only the name field (`FolderConfigModal` `nameOnly`) and always sends the flag; Folder settings (edit) and the Schedule page are unchanged. See `docs/request-for-change/rfc-folder-workspace-dir.md`."

### 步骤 9：提交前检查（全部要过）

```bash
python3 scripts/check_black_formatting.py
black --target-version py310 src/kiro_crew/dashboard/chat_folders.py test/test_chat_folder_workspace_dir.py
isort src/kiro_crew/dashboard/chat_folders.py test/test_chat_folder_workspace_dir.py
flake8 src/kiro_crew/dashboard/chat_folders.py test/test_chat_folder_workspace_dir.py
mypy src/kiro_crew/dashboard/chat_folders.py
bash scripts/docs-lint.sh
```

（工具不在 PATH 就用 `.venv/bin/<工具>`。）

### 步骤 10：提交（只提交，不 push）

只 stage 这些文件：

```
src/kiro_crew/dashboard/chat_folders.py
test/test_chat_folder_workspace_dir.py
website/src/api/client/chatOrganization.ts
website/src/pages/chat-sidebar/folders.ts
website/src/components/FolderConfigModal.tsx
website/src/pages/ChatSidebar.tsx
website/src/test/FolderConfigModal.test.tsx
docs/system-specs/modules/learn-cron-dashboard.md
```

提交信息：

```
feat: create a folder's project directory when it is created

The sidebar New folder form keeps only the name field and asks the
server to create ~/workspaces/<name> (or a child of the parent folder's
directory) and link it as the folder's project_dir, so chats filed in
the folder run there. Folder settings and the Schedule page are
unchanged. ACP-2286.
```

## 4. 完成报告要写清楚

1. 每一步做了什么、改了哪些文件。
2. 步骤 3、7、9 每条命令的结果（通过/失败，失败贴最后 30 行）。
3. 提交的 commit id（`git log --oneline -1`）。
4. 做不到或和本文不一致的地方，逐条列出原因。不要自己改需求。

## 5. 不在本次范围（再说一遍）

不改编辑弹窗、不改日程页、不加配置项、不加界面文字、不处理改名/删除文件夹时的目录、不迁移老文件夹。
