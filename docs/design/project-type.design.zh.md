# 设计：项目类型（AI-DLC scope）

需求见 `docs/prd/project-type.zh.md`。

## 模型
- 值对象 `ProjectType`：`"prototype" | "app"`，映射 scope：prototype→`citizen-prototype`，app→`citizen-full`。
  映射表只在后端一处：`chat_folders.PROJECT_TYPE_SCOPES`。前端只认 `prototype`/`app`。
- 文件夹记录加可选字段 `project_type`（只在 `create_workspace_dir` 建的项目上写，创建后不改）。
- 全局设置 `dashboard.default_project_type`（字符串，默认 `"prototype"`，允许值同上），走现有配置读写。

## 后端
1. `config/sections.py` DashboardConfig 加 `default_project_type`；`section_builders` 读取并校验，非法值回落 `prototype`。
   PATCH 白名单允许它（和 `tips_enabled` 同路）。
2. `POST /api/chat/folders` 接受 `project_type`：
   - 仅和 `create_workspace_dir: true` 一起有意义；缺省取配置默认值；非法 → 400 `project_type_invalid`。
   - `_init_folder_aidlc(path, scope)`：先跑 `aidlc config --harness kiro-ide --yes`，成功后再跑
     `aidlc config flags --project --default-scope <scope> --yes`（同样 60 秒超时、失败只记警告）。
   - 记录写入 `project_type`；响应带回。
3. PATCH 文件夹不接受 `project_type`（只读）。

## 前端
1. `StudioPage`：右上角（「新建项目」左边）放分段开关「默认项目类型：原型 | 应用」，读写 `dashboard.default_project_type`
   （React Query `['kirocrewConfig']`，保存走现有 config PATCH）。每个选项 `title` 用悬停说明。
2. `FolderConfigModal`：`nameOnly` 时名称下方加同样的分段开关，`draft.projectType` 初始值 = 默认类型（由调用方传 `defaultProjectType`）。
   提交时随 `create_workspace_dir` 一起发 `project_type`（Studio 页、侧边栏两处入口都改）。
3. 只读展示：Studio 列表行加一个小标签「原型/应用」；编辑模式的文件夹设置弹窗显示「项目类型：…」。
4. 文案全部进 `en.manual.json` + `zh-CN.json`。图标用 lucide；颜色用设计变量。

## 测试（只跑相关）
- 后端：`test/test_chat_folder_workspace_dir.py` 加：默认取配置、非法 400、两条 aidlc 命令按顺序、记录带 `project_type`。
- 前端：`FolderConfigModal` 渲染开关且初值正确；`StudioPage` 列表显示类型。
- CDP：`docker/dev-smoke-cdp.py` 加第 5b 步（见需求验收）。

## as-is / to-be
现在：建项目只跑第一条 aidlc 命令，记录无类型。目标：如上。老项目没有 `project_type`，列表不显示标签。
