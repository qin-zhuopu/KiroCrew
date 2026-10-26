# 设计：工作模式（AI-DLC scope）统一命名与实时一致

> 对应需求：`docs/prd/aidlc-work-mode.zh.md`。本文件讲解空间（怎么实现），通用语言与需求见 PRD。

## 1. 架构裁决

- **中文名码表放后端还是前端？** 放**后端**一处，作为唯一真相；前端通过已有 API 字段拿到**已翻好的显示名**，不自己维护第二份码表。
  - 理由：卡片（Studio）和资产面板（会话）两处都要用同一张表；放后端一处避免两份真相漂移。前端只负责渲染后端给的 `workModeLabel`。
  - 反面教训对齐：现有前端 `projectTypeLabel` 只认两个 scope、其余裸露英文，正是"前端各自为政只覆盖一部分"的后果。收敛到后端一张全量表根治。
- **卡片的工作模式来源从 `defaultScope` 改成"当前活跃意图的 Scope"**：与资产面板同源，满足"实时一致"。读不到当前意图时回落 `defaultScope`，再读不到则无标签。
- **状态读取逻辑放哪？** 资产面板走 `file_api/aidlc_assets.py`（已有 `parse_scope` + active-intent 解析）；卡片走 `chat_folders.py` 的 `read_project_scope`。两者都需要"读当前意图 Scope"，但 `chat_folders` 不应 import dashboard 组合层（`handlers.files` 的 owner 模块在其全局上运行，跨层 import 不干净）。因此在 `chat_folders.py` 内放一个**自包含的小读取器**，用同一套指针/字段约定（指针文件 `active-space`/`active-intent`、状态文件 `aidlc-state.md` 的 `**Scope**:` 行）。这是**刻意的少量重复**：跨模块共享一个纯函数需要跨层依赖，代价比复制一个 10 行的正则读取更大。两处各有单测锁住同一行为。
- **中文名码表放后端哪个模块？** 放一个共享常量模块，卡片侧（`chat_folders.py`）和资产面板侧（`aidlc_assets.py`）都能 import，避免码表自身出现两份。选址见 §3。

## 2. 领域模型

- **值对象 `WorkMode`（概念，不建类）**：由 `scope` slug 唯一标识；其显示名是 slug → 中文名的纯映射（`WORK_MODE_LABELS`）。映射缺失时显示名 = slug（回落）。不可变、无生命周期。
- **"当前工作模式"的解析**（领域规则，纯函数可测）：
  1. 由项目根解析活跃空间：读 `aidlc/active-space`（单行指针）。
  2. 解析活跃意图：读 `aidlc/spaces/<space>/intents/active-intent`（单行指针）。
  3. 读该意图 `aidlc-state.md` 的 `- **Scope**: <slug>` 行 → 当前 scope。
  4. 任一步失败 → `None`（调用方回落 `defaultScope`）。
- **卡片显示值的派生规则**：`current_scope(project) or default_scope(project)`；都无 → 不显示标签。

## 3. 实现改动（文件级）

### 3.1 新增：工作模式中文名码表（后端唯一真相）
- 位置：`src/kiro_crew/dashboard/work_modes.py`（新小模块），导出：
  - `WORK_MODE_LABELS: dict[str, str]` —— PRD §5 的 13 条。
  - `work_mode_label(scope: str | None) -> str` —— slug→中文名，缺失回落 slug，`None`→`""`。
- 两处 import 它：`chat_folders.py`（卡片）与 `file_api/aidlc_assets.py`（面板）。
- 为什么独立模块：避免码表写进某一处后另一处再拷一份；小而无依赖，两层都能干净 import。

### 3.2 后端：卡片来源改为"当前工作模式"，回落默认
- `chat_folders.py`：
  - 新增自包含读取器 `read_current_intent_scope(project_dir) -> str | None`：按 §2 的 1→3 步读当前意图的 `Scope`。用 `os.path`+一次小读，`Scope` 行正则 `^\s*-\s*\*\*Scope\*\*:\s*(\S+)`，与 `aidlc_assets.parse_scope` 同一写法；读失败/缺文件一律 `None`（不抛）。
  - 改 `read_project_scope`：语义保持"给卡片用的工作模式 slug"，实现改为 `read_current_intent_scope(dir) or <defaultScope 读取>`。即优先当前意图、回落默认。
  - `_folders_with_history_counts` 里 `project_scope` 不变地仍调 `read_project_scope`，但现在它返回"当前工作模式"（或回落）。
  - 另加派生字段 `project_scope_label`：`work_mode_label(project_scope)`，供前端直接显示（前端不再本地翻译）。
- 影响面：`project_scope` 的取值从"建时默认"变为"当前意图实际"。筛选器（FR7）依赖它，天然跟着一致。

### 3.3 后端：资产面板措辞与中文名
- `file_api/aidlc_assets.py`：`_assemble` 的返回里，除现有 `scope`（原始 slug，保留给前端作稳定值）外，增加 `scopeLabel = work_mode_label(scope)`。`parse_scope` 不变。
- 组合契约：`aidlc_assets` 新增对 `work_mode_label` 的依赖是 import 另一后端模块（非 owner 组合函数），不进 `_BASE_OWNERS`/`_OWNER_CONSTANTS`（那些只登记本模块定义的名字）。`work_mode_label` 在 `aidlc_assets` 里是被调用的外部符号，不是本模块 owner 名。确认不触发 digest 变化（digest 只覆盖 owner 名签名）。

### 3.4 前端：术语"工作模式"，显示后端给的中文名
- `components/ProjectTypeSwitch.tsx`：`projectTypeLabel` 不再只认两个 scope。保留它用于**建项目 UI 的两个选项**（原型/完整应用，仍只两项，FR6）。卡片显示改用后端 `project_scope_label`（见下）。
- `pages/StudioPage.tsx`：卡片标签从 `projectTypeLabel(folder.project_scope)` 改为直接用后端 `folder.project_scope_label`（已翻好）；无值则不渲染标签。筛选器 `project_scope` 过滤逻辑不变（值已变为当前工作模式）。
- `api/client/files.ts`：资产树类型加 `scopeLabel: string`；`AssetsPanel.tsx` 头部那行用 `scopeLabel`，标签文案 i18n key 从"范围"改为"工作模式"。
- `types` / 文件夹类型：`ChatFolder` 增加 `project_scope_label?: string`。
- i18n：资产面板 `scope_label` 的值改为"工作模式"（12 语言，中文"工作模式"，英文"Work mode"）。建项目/卡片涉及 scope 的"类型/项目类型"文案按是否要统一为"工作模式"评估——`components.projectType.*` 保持"原型/完整应用"两个选项名不动（它们是选项标签，不是"scope"这个词）；"项目类型"这个分类词若出现在卡片/筛选处则改"工作模式"。

## 4. 纯函数与可测点

| 函数 | 位置 | 测什么 |
|---|---|---|
| `work_mode_label` | `work_modes.py` | 13 个 slug 各自中文名；未知 slug 回落自身；`None`→`""` |
| `read_current_intent_scope` | `chat_folders.py` | 正常读到 Scope；无指针/无 state/无 Scope 行 → None；不抛 |
| `read_project_scope`（改后） | `chat_folders.py` | 有当前意图取当前；无当前意图回落 defaultScope；都无 → None |
| `_assemble` 的 `scopeLabel` | `aidlc_assets.py` | ok 树里 scopeLabel = `中文(English)`；未知 scope 回落 slug |

- 前端：`ProjectTypeSwitch` 仍只两选；`StudioPage` 卡片用 `project_scope_label` 渲染、无值不渲染；`AssetsPanel` 头部显示 `scopeLabel` 且文案为"工作模式"。

## 5. as-is vs to-be

| 方面 | as-is | to-be |
|---|---|---|
| 术语 | 资产面板"范围"，卡片"项目类型" | 统一"工作模式" |
| 卡片来源 | `defaultScope`（建时固定） | 当前活跃意图 `Scope`，回落 `defaultScope` |
| 中文名覆盖 | 仅 2 个 scope，其余英文 | 全 13 个中文名，未知回落 slug |
| 两处一致 | 可能不一致（原型 vs classic） | 同源、一致 |
| 建项目选项 | 两个 | 两个（不变） |
| 后期改 scope | 面板显示英文 slug | 两处都显示中文名 |

## 6. 验证计划

- 后端单测：`work_modes` 码表、`read_current_intent_scope`、`read_project_scope` 回落、`aidlc_assets` 的 scopeLabel。
- 前端单测：卡片用 `project_scope_label`、无值不渲染；`AssetsPanel` 头部"工作模式"+中文名；`ProjectTypeSwitch` 仍两选。
- 门禁：flake8 / mypy / isort / black；tsc / eslint / i18n-check / vitest；组合契约测试。
- 实证（容器）：对真实 `todo`（当前 `Scope=classic`）跑后端装配，确认卡片与面板都给"标准(Classic)"；改 `Scope=mvp` 后两处都变"最小可用版(MVP)"。

## 7. 显示格式：`中文(English)` 双名（2026-10 增补）

需求：卡片与资产面板里凡显示 scope / 阶段 / 资产文件名之处，统一成 `中文名(English名)`，让中英文一眼对照。

- **唯一组装点**：`work_modes.combined_label(zh, en)` 是**唯一**拼 `中文(English)` 的地方，三处显示名都走它，保证格式一致：
  - 两侧都有且不同 → `中文(English)`；
  - 只有一侧，或两侧相同（未翻译、中文回落成了英文）→ 只显示该名，不出现空括号、不出现 `x(x)`；
  - 两侧都空 → `""`。
- **scope（工作模式）**：新增 `WORK_MODE_LABELS_EN`（13 条英文名，与中文表同键）。`work_mode_label` 改为返回 `combined_label(中文, 英文)`。卡片（`chat_folders`）与面板头（`aidlc_assets` 的 `scopeLabel`）都调它，自动统一。
- **阶段 / 资产文件**：`parse_name_table` 改为返回 `{slug: (中文, English)}`（英文取 org.md 表的第 3 列，原先被丢弃）。`_assemble` 用 `combined_label` 拼 `stage.name` 与 `doc.label`，英文侧缺失时回落到 graph 的英文名（`stage.name` / `artifact`）。
- **前端不改渲染**：所有显示名仍是后端给的单字符串，前端照常渲染 `stage.name` / `doc.label` / `scopeLabel` / `project_scope_label`，无需在每个渲染点各写一遍拼接逻辑（延续 §1"中文名放后端一处"的裁决）。
- **契约 digest**：`parse_name_table` 返回类型从 `dict[str, str]` 变为 `dict[str, tuple[str, str]]`，`test_dashboard_files_composition_contract` 的 `_BASE_SHAPE_DIGEST` 随之重捕。
- 可测点新增：`combined_label` 的四种退化情形；`work_mode_label` 返回 `原型(Prototype)` 等；`parse_name_table` 返回成对名。
