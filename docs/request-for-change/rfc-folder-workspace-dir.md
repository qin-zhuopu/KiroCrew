---
title: 新建侧边栏文件夹时只填名称，并自动在 ~/workspaces 下创建它的项目目录
status: draft
author: master (Jira ACP-2286)
created: 2026-10-22
last-audited: 2026-10-22
audited-at: 707e9336c0
doc-pr: null
implementation-prs: []
tracking-issues: [ACP-2286]
supersedes: []
superseded-by: []
---

# 新建侧边栏文件夹时只填名称，并自动创建它的项目目录

实施计划（怎么做、改哪些文件、怎么测）：
[plans/2026-10-22-folder-workspace-dir.md](plans/2026-10-22-folder-workspace-dir.md)。

## 1. 背景与问题

用户在聊天侧边栏点「新建文件夹」，建了 `todo`，在里面开会话，发现会话的工作目录还是
`~/.kiro/crew/workspace`，不是一个叫 `todo` 的目录。原因（核对过代码与磁盘数据）：

- 侧边栏「文件夹」只是一个分组标签，存在 `~/.kiro/crew/folders.json` 里，**不会在磁盘上建目录**
  （`api_chat_folder_create` → `create_folder_record`，`src/kiro_crew/dashboard/chat_folders.py`）。
- 文件夹要「挂」一个已经存在的 `project_dir`，里面新开的会话才会用它
  （`api_chat_slot_create`，`src/kiro_crew/dashboard/chat_handlers.py` 约 2373–2399 行）。没挂就退回
  `dashboard.default_project`，再退回 workspace 默认目录 `~/.kiro/crew/workspace`。
- 新建表单（`website/src/components/FolderConfigModal.tsx`）一次摆出 名称、颜色、图标、标签、项目目录、
  额外引导目录、默认智能体 共 7 项，而界面上又**没有任何新建磁盘目录的办法**：用户得先去终端
  `mkdir`，再回来在「项目目录」里选。实际结果是大家都不挂目录，所有项目挤在同一个 workspace 目录里。

证据：本机容器 `folders.json` 里 `todo`、`cmdb` 两条记录的 `project_dir` 都是 `""`；
`/home/kirocrew/todo` 和 `~/.kiro/crew/workspace/todo` 都不存在。

## 2. 目标与非目标

目标：

1. 侧边栏「新建文件夹」的表单只保留**名称**一项（外加原有的只读「位置」面包屑和出错提示）。
2. 点「创建」时，后台自动创建一个磁盘目录，并把它记成这个文件夹的 `project_dir`：
   - 顶层文件夹：`~/workspaces/<目录名>`。
   - 子文件夹：如果上级（含更上级）挂了项目目录，就建在**最近那个上级目录**里面
     （`<上级目录>/<目录名>`）；上级都没挂，就还是 `~/workspaces/<目录名>`。
3. 之后在这个文件夹里新开的会话，自动在这个目录里干活（复用现有的继承逻辑，不改它）。

非目标（这次不做）：

- 「文件夹设置」（编辑已有文件夹）表单**不变**，仍显示全部字段，用户仍能改项目目录。
- 日程页（`SchedulePage.tsx`）里用同一个弹窗建的文件夹**不变**。
- 不给 `~/workspaces` 这个根目录加配置项（先写死成常量，以后要每用户不同再加）。
- 改文件夹名称**不会**改目录名；删除文件夹**绝不**删除目录（目录里是用户的文件）。
- 已经存在、没挂目录的老文件夹（如 `todo`、`cmdb`）不做迁移。
- 不加任何新的界面文字（避免 12 种语言的翻译工作）。
- 智能体 / 应用（非本人）通过接口建文件夹时，**不**自动建目录。

## 3. 通用语言

| 词 | 意思 | 别混用成 |
|---|---|---|
| 侧边栏文件夹（folder） | `folders.json` 里的一条分组记录 | 不是磁盘目录 |
| 项目目录（project_dir） | 文件夹记录上挂的磁盘绝对路径；会话在里面干活 | 不是 workspace |
| 工作区（workspace） | 智能体配置（`cfg.workspaces`），自带一个兜底目录 | 不是项目目录 |
| 文件夹目录根（folder workspace root） | `~/workspaces`，自动建目录时的默认上级 | 不是 `~/.kiro/crew/workspace` |
| 目录名（dir name） | 由文件夹名称换算出的安全目录名（规则见计划 §2.1） | 不等于文件夹名称原文 |
| 自动建目录（create_workspace_dir） | 新建文件夹请求里的开关，`true` 才建目录 | — |

## 4. 涉及的上下文

- **侧边栏 UI**（`ChatSidebar.tsx` + `FolderConfigModal.tsx`）：决定表单显示哪些字段，提交时带上开关。
- **文件夹接口**（`api_chat_folder_create`）：判断是不是本人、算目录、建目录、再走原有的
  `create_folder_record` 存记录。
- **会话创建**（`api_chat_slot_create`）：**不改**，它本来就会从文件夹继承 `project_dir`。

## 5. 领域规则（不变式）

1. 只有本人（浏览器里的主人，`_audit_origin` 返回 `"dashboard"` 且 `folder_principal` 为空）才能用
   `create_workspace_dir: true`；其他调用方用它返回 403。
2. `create_workspace_dir: true` 和非空 `project_dir` 不能同时出现，否则 400。
3. 自动建出的目录必须通过现有的同一套检查（`_validate_project_dir`：绝对路径、已存在、不敏感；
   `_folder_project_overlap_denied`：不与数据目录重叠）。检查不过就不存记录。
4. 一个已经被**别的**文件夹挂着的目录不会被再分给新文件夹：自动加后缀 `-2`、`-3`……
5. 目录已经存在、但没有文件夹挂着它：直接复用，不报错，不清空。
6. 如果是这次请求**新建**的空目录，而文件夹记录最终没存成功，要把这个空目录删掉；
   原本就存在的目录永远不删。

## 6. 验收标准

1. 在侧边栏点「新建文件夹」，弹窗里只有「位置」面包屑和「名称」输入框，没有颜色、图标、标签、
   项目目录、额外引导目录、默认智能体。
2. 输入 `todo` 点「创建」后：磁盘上出现 `~/workspaces/todo`；`folders.json` 里这条记录的
   `project_dir` 是它的绝对路径。
3. 在 `todo` 里新开会话，输入框下方的项目按钮显示 `todo`，右侧「文件」标签里看到的是这个目录。
4. 再建一个也叫 `todo` 的顶层文件夹，得到 `~/workspaces/todo-2`。
5. 在挂了目录 `~/workspaces/todo` 的文件夹下建子文件夹 `api`，得到 `~/workspaces/todo/api`。
6. 打开已有文件夹的「文件夹设置」，所有字段照旧都在。
7. 日程页新建文件夹的表单照旧。
8. 后端、前端的新测试都通过；原有文件夹相关测试不退化。

## 7. 待确认问题

- `~/workspaces` 是否需要做成配置项（每个用户容器不同）？本次先写死，记为以后的工作。

## 修订（2026-10-22）

- 目录一律 `~/workspaces/<名称>`，不再跟随上级文件夹的项目目录，也不加 `-2` 后缀；目录已存在就直接用。
- 名称即目录名，必须小写字母开头、只含小写字母/数字/减号（`^[a-z][a-z0-9-]{0,99}$`），否则 400 `folder_dir_name_invalid`。
