# 设计：项目类型（AI-DLC scope）

需求见 `docs/prd/project-type.zh.md`。

## 模型
- 值对象 `ProjectType`：`"prototype" | "app"`，映射 scope：prototype→`citizen-prototype`，app→`citizen-full`。
  映射表只在后端一处：`chat_folders.PROJECT_TYPE_SCOPES`。前端只认 `prototype`/`app`。
- **不持久化**到文件夹记录。事实源 = `<project_dir>/aidlc.settings.json` 的 `flags.defaultScope`（实测格式：`{"schemaVersion":1,"flags":{"schemaVersion":1,"defaultScope":"citizen-full"}}`）。
- 全局设置 `dashboard.default_project_type`（字符串，默认 `"prototype"`，允许值同上），走现有配置读写。

## 后端
1. `config/sections.py` DashboardConfig 加 `default_project_type`；`section_builders` 读取并校验，非法值回落 `prototype`。
   PATCH 白名单允许它（和 `tips_enabled` 同路）。
2. `POST /api/chat/folders` 接受 `project_type`：
   - 仅和 `create_workspace_dir: true` 一起有意义；缺省取配置默认值；非法 → 400 `project_type_invalid`。
   - `_init_folder_aidlc(path, scope)`：先跑 `aidlc config --harness kiro-ide --yes`，成功后再跑
     `aidlc config flags --project --default-scope <scope> --yes`（同样 60 秒超时、失败只记警告）。
   - 不写进记录。
3. `GET /api/chat/folders` 给每个有 `project_dir` 的文件夹加计算字段 `project_scope`（读上面的文件，离线程、按文件 mtime 缓存，读不到为 null），和现有计算字段 `history_count` 同样「不持久化」。前端把 `citizen-prototype`→原型、`citizen-full`→应用，其它显示原名。
4. 任何 PATCH 都不接受类型；界面不提供修改入口。

## 前端
1. `StudioPage`：右上角（「新建项目」左边）放分段开关「默认项目类型：原型 | 应用」，读写 `dashboard.default_project_type`
   （React Query `['kirocrewConfig']`，保存走现有 config PATCH）。每个选项 `title` 用悬停说明。
2. `FolderConfigModal`：`nameOnly` 时名称下方加同样的分段开关，`draft.projectType` 初始值 = 默认类型（由调用方传 `defaultProjectType`）。
   提交时随 `create_workspace_dir` 一起发 `project_type`（Studio 页、侧边栏两处入口都改）。
3. 只读展示：Studio 列表行加一个小标签「原型/应用」；编辑模式的文件夹设置弹窗显示「项目类型：…」。
4. 文案全部进 `en.manual.json` + `zh-CN.json`。图标用 lucide；颜色用设计变量。

## 测试（只跑相关）
- 后端：默认取配置、非法 400、两条 aidlc 命令按顺序；`project_scope` 跟随文件（改文件后再 GET 变化）、文件缺失为 null。
- 前端：`FolderConfigModal` 渲染开关且初值正确；`StudioPage` 列表显示类型。
- CDP：`docker/dev-smoke-cdp.py` 加第 5b 步（见需求验收）。

## as-is / to-be
现在：建项目只跑第一条 aidlc 命令。目标：如上。老项目没设 scope 就没有 `defaultScope`，列表不显示标签，不用补数据。
