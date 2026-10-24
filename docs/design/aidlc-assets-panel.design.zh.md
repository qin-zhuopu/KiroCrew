# 设计：资产页签（AI-DLC 过程资产）

> 对应需求：[docs/prd/aidlc-assets-panel.zh.md](../prd/aidlc-assets-panel.zh.md)
> 参考来源：`~/repo/github.com/awslabs/aidlc-workflows/docs/jereh-fork/stage-artifacts.zh.md`
>
> 解法一句话：新增**后端装配端点**，定位活跃意图后拿编排（阶段+每阶段应产出文档），**先把树结构立好，再逐个 stat 填生成状态+mtime**，返回带 `latest` 的资产树；前端资产页签默认打开、定时+手动刷新、左树显示逻辑名、右侧**多页签**打开已生成文档、**最近更新文档为激活页签并跟随**；右侧编辑复用现有文件编辑器。

## 0. 架构裁决

| 裁决点 | 选择 | 理由 |
|---|---|---|
| 树在哪算 | **后端装配**，前端只渲染 | 前端不能 shell，不该复制 aidlc 的"范围→阶段→文件名→路径"规则。装配集中后端一处（防腐层）。 |
| 运行时编排源 | **`aidlc engine graph export`**（固定 argv） | 容器实测可用；其 stage 数(35)与 citizen-prototype EXECUTE 集合与 fork 的 `stage-artifacts.json` **完全一致**。fork 的 JSON/脚本**不在运行容器里**，不能依赖。 |
| 文档清单怎么拼 | 用 export 的 `produces` + aidlc 文件名规则 | 规则极小且稳定（`name+".md"`；`traceability`→`.json`，`build-test-results`/`load-test-results`→`test-results.md`）。以 `stage-artifacts.json` 的 `documents[]` 形状为权威参照。 |
| 结构先行 | 先算完整树（阶段+文档清单），**再** stat 填状态 | 需求明确：树结构不依赖文件是否存在；stat 只决定 present/mtime。 |
| 生成状态/最新 | 后端对每个文档 `stat` 取 present + mtime，算 `latest` | present/最新都是文件系统事实，必须真探；mtime 定义"最近更新"。 |
| 子进程安全 | 照搬 git 端点沙箱链 | allow-list cwd + 敏感路径门 + SEL 审计 + `sandboxed_spawn_argv(strict)` + `popen_limited` + 输出封顶；固定 argv 不过 shell 禁令匹配器。 |
| aidlc 缺失 | 归一为 `aidlc-unavailable` 空态，不 500 | aidlc 可选。 |
| 默认打开 | 复用 `openPanelView(slot,'assets')` | 已有的按 slot 开视图的模块函数。 |
| 多页签 | 复用 SidePanel 现有 `file` 文档 tab 机制 | 右侧多份文件本就是 `tabsCtl.openFile` 的能力，不另造。 |
| 右侧编辑 | 复用 `MarkdownPanel` + `/api/file-read` + `/api/file-write` | 与「文件」页签同一套，一致的脏改保护/保存/预览。 |

**as-is/to-be**：第一版 `AssetsPanel` 用 `browse-files` 反推磁盘（as-is）。本设计换成编排驱动 + 多页签 + 默认打开 + 定时刷新 + 跟随最新（to-be）。

## 1. 领域模型

### 1.1 聚合根：AssetTree（装配上下文一致性边界）

不变式：
- **I1**：`stages` 含"当前意图范围内 EXECUTE"的阶段（含尚无任何已生成文档的"空壳"阶段，用户要显示它们），按 `number` 升序；**但排除 initialization 相位**（那三个阶段无产出文档，用户要求不显示）。
- **I2**：`stages` 不依赖文件是否存在——结构先立（FR5）。空壳阶段照常出现，其 docs 全部 `present=false`。
- **I3**：每个文档 `present`/`mtime` = 装配时刻 `stat` 的真实结果（present=false 时 mtime 为 null）。
- **I4**：装配只读，不写 `aidlc/`、不触发工作流。
- **I5**：文档 `path` 必须在 `<record>` 之内（防逃逸）。
- **I6**：`latest` = 所有 `present=true` 文档中 mtime 最大者的 `path`；无 present 文档时为 null。
- **I7**：`currentStage` = `aidlc-state.md` 标记为进行中（`[-]` / `In Progress` / `Current Stage`）的那个 EXECUTE 阶段的 slug；无（已全部完成或未开始）时为 null。前端据此高亮当前阶段。
- **I8**：产出文档中**不含** memory 与 traceability 类（逻辑名匹配 `memory` 或 `traceab`，大小写不敏感），装配时即滤除（用户定案）。被滤空的阶段仍作为空壳阶段显示（符合 I1）。

> 与上一版的变化：原 I1/I7"无产出文档的阶段不显示"已**反转**——用户要求显示后续空壳阶段；只有 initialization 相位整体不显示。新增 `currentStage`（高亮当前阶段）。

契约（后端返回 / 前端消费）：
```jsonc
{
  "status": "ok" | "no-active-intent" | "aidlc-unavailable",
  "space": "default",
  "intent": "261023-payment-shipment-saga",
  "scope": "citizen-prototype",
  "currentStage": "intent-capture",   // 高亮用；可为 null
  "latest": "/abs/.../ideation/intent-capture/intent-capture-questions.md",  // 高亮+激活用；可为 null
  "stages": [
    {
      "number": "1.1", "slug": "intent-capture",
      "name": "Intent Capture & Framing", "phase": "ideation",
      "progress": "in-progress",   // not-started | in-progress | completed | awaiting-approval | revising （来自 state 的 [ ]/[-]/[x]/[?]/[R]）
      "docs": [
        { "artifact": "intent-statement",         "path": "/abs/.../intent-statement.md",         "present": false, "mtime": null,       "kind": "doc",       "answered": null },
        { "artifact": "intent-capture-questions", "path": "/abs/.../intent-capture-questions.md", "present": true,  "mtime": 1769500000, "kind": "questions", "answered": false }
      ]
    }
  ],
  "focus": "/abs/.../ideation/intent-capture/intent-capture-questions.md"  // 优先级机制算出的"该激活的页签"；可为 null
}
```
- 文档行界面**显示 `artifact`（逻辑名）**；`path` 仅用于打开文件、算 latest/focus/高亮。
- `kind`：`"questions"`（逻辑名以 `-questions` 结尾的提问文件）或 `"doc"`（其余）。界面给 `questions` 换图标+强化样式以提升关注度。
- `answered`：仅 `kind=="questions"` 且 `present` 时有意义——`true`=所有 `[Answer]:` 都已填，`false`=还有空白答案；其余情况为 `null`。
- `focus`：**独立优先级机制**算出的"当前该作为激活页签打开的文件"（见 §1.4）。前端跟随它，取代原先直接用 `latest`。
- `progress` 顺带带上（来自 state 的 checkbox 状态），当前阶段高亮用 `currentStage`。
- `status != "ok"` 时 `stages` 空、`currentStage`/`latest`/`focus` null。

### 1.2 值对象
- StageNumber / StageSlug / PhaseName / ArtifactName（逻辑名）。
- `StageProgress`：`not-started|in-progress|completed|awaiting-approval|revising`（state checkbox → 枚举）。
- `DocKind`：`questions | doc`。
- `AssetDoc = { artifact, path, present, mtime, kind, answered }`：present/mtime/answered 是装配时刻快照（非持久权威态，重算替换）。

### 1.3 实体
无带生命周期的实体：装配是一次性只读查询，每次重算整棵树替换。

### 1.4 独立优先级机制（focus）——可维护的核心设计

用户要求"要有个独立的机制来计算优先级，方便日常维护"。因此把"该打开哪个文件"抽成一个**独立、纯函数、有显式优先级阶梯**的模块 `focus_priority`，而不是散落在装配或前端里。

**优先级阶梯**（从高到低，第一个命中的类别里再按次级键选一个）：

| 级别 | 类别 | 命中条件 | 同类多个时的次级选择 |
|---|---|---|---|
| P1 | **有未答问题的 questions 文件** | `kind=="questions" && present && answered==false` | 取 `mtime` 最新的那个 |
| P2 | **最新更新的已生成文件** | `present==true`（任意 kind） | 取 `mtime` 最新的那个（即原 `latest`） |
| （无） | 没有任何 present 文件 | — | `focus = null` |

- **可维护性设计**：阶梯是一张**数据表**（有序的"类别谓词 + 次级排序键"列表），`focus_priority(docs)` 按表逐级 `filter`，第一个非空类别里用其次级键取 `max`。加/改/调序一个优先级 = 改这张表一行，不碰装配、不碰前端。每一级都有独立单测。
- 与 `latest` 的关系：`latest`（I6）保留，作为 P2 的实现与左树"最新文件高亮"用；`focus` 是叠加在其上的、包含 P1 的更高层决策。前端的"强制跟随激活页签"改成跟随 `focus`（不是 `latest`）。
- 之所以独立成模块而非并进 `pick_latest`：两者语义不同——`latest` 回答"哪个文件最近被改"，`focus` 回答"现在最该让用户看哪个"；混在一起以后加规则（如"待批 awaiting-approval 的文档优先"）会把 `pick_latest` 撑乱。

**不变式补充：**
- **I9**：`focus` 由 `focus_priority(所有 present 文档)` 按 §1.4 阶梯唯一确定；装配只读。
- **I10**：`answered` 只对 present 的 questions 文件计算（读文件内容判 `[Answer]:` 是否全部非空）；非 questions 或未生成一律 `null`。

## 2. 分层（纯函数 vs IO）

### 2.1 基础设施（IO）`file_api/aidlc_assets.py`（新增，仿 `git_panel.py`）
- `read_pointer(path)->str|None`：读单行指针（active-space/active-intent）。
- `run_graph_export(base)->str`：固定 argv 经沙箱链跑，封顶+超时；缺失/失败抛可归一信号。
- `read_state(record_dir)->str`：读 `aidlc-state.md` 原文。
- `stat_doc(path)->(present:bool, mtime:int|None)`：worker 线程 stat。

### 2.2 防腐层（归一 aidlc 原始形态）
- `parse_graph_export(stdout)->{stages}`：取每个阶段的 `number/slug/name/phase/produces`（只用作阶段元数据与产出清单）。
- `parse_state(md)->{scope, stage_progress}`：解析 `aidlc-state.md`。
  - `scope`：`Scope` 字段。
  - `stage_progress`：**`## Stage Progress` 区块**，每行形如 `- [x] <slug> — EXECUTE|SKIP`，解析成 `{ slug: { action: EXECUTE|SKIP, state: ' '|'-'|'x'|'?'|'R'|'S' } }`。这是该意图**此刻权威的计划 + 进度**，EXECUTE 集合与每阶段进度都从这里取（比从 export 网格 + 覆盖推导更直接、更准）。

### 2.3 领域服务（纯函数，可单测，无 IO）
- `in_scope_stages(graph_stages, stage_progress)->[stage]`：取 `stage_progress` 里 `action==EXECUTE` 的 slug，用 graph 元数据补 `number/name/phase/produces`，按 `number` 排序；**排除 `phase==initialization`**（用户要求不显示）。保留空产出阶段（空壳也要显示）。
- `progress_of(state_char)->StageProgress`：`' '→not-started / '-'→in-progress / 'x'→completed / '?'→awaiting-approval / 'R'→revising`。
- `current_stage(stages, stage_progress)->slug|null`：取 state=`'-'`（in-progress）的 EXECUTE 阶段；兜底用 state 的 `Current Stage` / `In Progress` 字段。
- `artifact_filename(name)->str`：aidlc 规则（默认 `.md`；3 例外）。
- `artifact_path(record, phase, slug, filename)->str`：`<record>/<phase>/<slug>/<filename>`。
- `compare_stage_number(a,b)`：分段数值比较（`2.2 < 2.10`）。
- `build_stage_docs(stage)->[{artifact, filename, path}]`：**只建结构**，不碰磁盘（落 I2）；产出清单来自 graph 的 `produces`，显示名用 `artifact` 逻辑名。**过滤规则（用户定案）**：丢弃逻辑名匹配 `memory` 或 `traceab`（即 `traceability`、`cross-unit-traceability`）的产出文档，大小写不敏感——这些不作为资产展示。
- `pick_latest(stages)->path|null`：present 里 mtime 最大者；并列取时序靠后（I6）。
- `assemble_tree(...)->AssetTree`：组装 + 落 I1~I7（含 currentStage）。

纯函数里不出现 `os`/子进程/`aidlc` 分支。

## 3. 后端端点

### `GET /api/project/aidlc/assets?path=<projectDir>`
注册于 `dashboard/routes/taskrunner.py`，挨着 `/api/project/git*`、`/api/project/tree`（遵守注册顺序约束）。处理器 `api_project_aidlc_assets` 照 `api_project_git_status` 骨架：

1. 取 `?path=`，空→400。
2. `_match_known_project_for(snapshot, raw)`；未知→403（cwd 只能是网关已知项目目录）。
3. `base=realpath(expanduser(project))`（worker）；`is_sensitive_path(base)`→403。
4. `_sel().log_api_access(outcome="allowed", resources=base)`（允许/拒绝都审计，跑前记）。
5. `asyncio.to_thread` 里 `_assemble(base)`：
   a. `active-space`→space；无→`no-active-intent`。
   b. `.../intents/active-intent`→intent；无→`no-active-intent`。
   c. `record = .../intents/<intent>/`。
   d. `run_graph_export(base)`；失败/缺失→`aidlc-unavailable`。
   e. `parse_state(read_state(record))`→scope + `stage_progress`；读不到 state（极少）→`aidlc-unavailable` 或退回 export 网格推 EXECUTE（标注）。
   f. 纯函数 `in_scope_stages`→排序后的 EXECUTE 阶段（排除 initialization；**含空壳阶段**）。
   g. 每阶段 `build_stage_docs`**先建结构**；每阶段带上 `progress`（来自 stage_progress）。
   h. 对每个 doc `stat_doc`→填 present/mtime。
   i. `current_stage`→currentStage；`pick_latest`→latest；`assemble_tree`→AssetTree。
6. 回显路径走既有 `redact`。
7. stat 次数=Σ produces（量级小），设总超时。

安全：固定 argv 第一方 spawn，容器=`sandboxed_spawn_argv(strict)`+`popen_limited`+封顶+超时，不过 agent shell 禁令匹配器；aidlc 缺失=`OSError`→优雅降级；cwd 消失当正常结果。

## 4. 前端

### 4.1 默认打开资产页签（FR1）
- 新建项目后进 `/chat`（现有流程，见 `createSlot`/`autoSend` 路径）。在进入该 slot 时调用模块函数 `openPanelView(slotKey, 'assets')`，并确保面板为打开态。
- 落点：新建项目的会话落地处（创建 slot 后 `navigate('/chat')` 的同一动作里）追加一次 `openPanelView(slot,'assets')`；面板打开态复用现有"活动面板默认打开"开关。**只对"新建项目"这条路径生效**，不改普通会话的默认行为（避免影响既有用户习惯）。

### 4.2 API 客户端
`website/src/api/client/files.ts` 的 `projects` 段加（`jfetch`，非裸 fetch）：
```ts
aidlcAssets: (path: string) =>
  fetch('/api/project/aidlc/assets?path=' + encodeURIComponent(path)).then(j) as Promise<AidlcAssetTree>,
```
按方法棘轮登记进 `ApiClient.refactor.surface.test.ts` 的 `API_KEY_ORDER`（随 `...files.projects` 自动上 facade）。

### 4.3 `AssetsPanel.tsx` 改造
- 数据：`useQuery(['aidlc-assets', projectDir], () => api.aidlcAssets(projectDir), { refetchInterval: 可见时 5–10s, enabled: active })` 取代原 `browse-files` 装配。面板隐藏时停轮询（`active` 门，与现有面板约定一致）。
- 右上角**手动刷新**按钮 = `refetch()`（已有按钮，改绑这个 query）。
- 左树渲染 `tree.stages`：
  - L1 阶段：标题 `name`（可带 `number`），默认展开。**当前阶段高亮**：`stage.slug === tree.currentStage` 的那一行加高亮样式（强调色左边条 / 徽标，`lucide` 一个"进行中"小标，`aria-current="step"`）。
  - L2 文档：**显示 `artifact` 逻辑名**：
    - `present`：可点，点击 → 右侧多页签打开（见 4.4）。
    - `!present`：灰显 + `aria-disabled` + 不可点（ghost 样式，虚线/空心图标 + tooltip 文案）。
    - **最新修改文件高亮**：`doc.path === tree.latest` 的那一行加高亮（与"当前阶段"不同的视觉，避免混淆：当前阶段=强调色条，最新文件=一个"最近更新"圆点/角标 + `aria-label` 说明），`aria-current` 或自定义标记。
- 两种高亮并存时各管各的（当前阶段是 L1、最新文件是 L2，视觉层级不同，不冲突）。
- 空态：`no-active-intent` / `aidlc-unavailable` 两种文案；不渲染空树、不报错。

### 4.4 右侧多页签 + 跟随最新（FR8/FR9/FR10）
复用 SidePanel 现有 `file` 文档 tab 机制（`tabsCtl.openFile(path, …)` 已支持同时多份、各自编辑/保存）。本页签内的"右侧"用同一套：
- 打开一份已生成文档 = `openFile(doc.path)`（新开一个文档 tab 或切到已开的）。
- **强制跟随最新**（用户定案：直跟，不做"手动切后暂停"）：监听 `tree.latest`：
  - 首次装配：若 `latest` 非空，`openFile(latest)` 并置为激活。
  - 每次刷新：比较 `latest` 与上次（用 ref 记 `prevLatest`）。变了 → 若该 path 已在页签中则 `setActive`，否则 `openFile(latest)`（新开并激活）。**即使用户此刻手动停在别的页签，也强制切到最新**（需求如此；后期可与聊天事件绑定触发，减少"打断用户"的突兀感）。
  - 用户手动切到别的页签后，下一次 `latest` 再变仍**强制**切换（用户定案）。
- mtime 相等的并列冲突：取 `stages` 时序里更靠后的那个（稳定、可复现）。

### 4.5 i18n
新增键（`en.manual.json` + `zh-CN.json` + 伪语言重生成）：
`pages.chat.assets.no_active_intent`、`pages.chat.assets.aidlc_unavailable`、`pages.chat.assets.ghost_not_generated`（ghost 行 tooltip）、`pages.chat.assets.current_stage`（当前阶段徽标/`aria`）、`pages.chat.assets.latest_updated`（最新文件角标/`aria`）。其余复用第一版已加键。

## 5. 首版范围与取舍（诚实清单）

- 覆盖：EXECUTE 阶段（**排除 initialization**、**含后续空壳阶段**）+ 时序 + 每阶段 `progress` + present/mtime + latest + **当前阶段高亮** + **最新文件高亮** + 多页签 + 强制跟随 + 默认打开 + 定时刷新。
- EXECUTE 集合与进度来源：**`aidlc-state.md` 的 `## Stage Progress` 区块**（权威、含意图级覆盖与实时进度）；`graph export` 只补阶段元数据与 `produces`。
- **首版不覆盖**（标注，不假装）：
  - `other_files`（引擎没登记但会生成，如原型 `index.html`、`business-flow.md`）：用户定案**只列 `graph export` 包含的**，故首版不列。
  - construction per-unit 阶段（`produces_kinds`/`for_each`，一阶段多单元多份文档）：首版按单一路径，可能漏列单元级实例。待后续。
  - codekb 类（`reverse-engineering`，产出落空间级 codekb 不在 record）：首版可能误标未生成。待后续。
- 性能：每次装配一次 `graph export`（百毫秒级）+ 几十次 stat；可见时 5–10s 轮询，隐藏停。后期优化：刷新改为**与聊天事件绑定**触发（agent 刚产出文档时才刷），减少无谓轮询。

## 6. 测试点

后端纯函数（无 IO）：
- `artifact_filename`：3 例外 + 默认。
- `compare_stage_number`：`2.2<2.10`、`1.1<1.4<2.1`。
- `parse_state`：从 `## Stage Progress` 正确解出每 slug 的 action(EXECUTE/SKIP) + state(` `/`-`/`x`/`?`/`R`/`S`)，以及 scope。
- `in_scope_stages`：只取 EXECUTE；**排除 initialization**；**保留空产出阶段**（空壳也在）；按 number 排序。
- `current_stage`：取 `-`(in-progress) 阶段；兜底 `Current Stage` 字段；全完成→null。
- `build_stage_docs`：只建结构、不碰磁盘（I2）；逻辑名正确；**过滤掉 memory/traceability（I8）**——给含 `traceability`/`cross-unit-traceability`/`memory` 的 produces，断言结果里没有它们；若一个阶段 produces 全被滤掉，仍产出空壳阶段。
- `pick_latest`：mtime 最大者；无 present→null；mtime 并列取时序靠后（I6）。
- `assemble_tree`：I1~I7 各一例（含 I5 路径逃逸被拒、I7 currentStage）。

集成（可注入替身）：
- 真实意图目录→正确 AssetTree（present/mtime 与磁盘一致、latest/currentStage 正确、空壳阶段在、initialization 不在）。
- 无 active-intent→`no-active-intent`；aidlc 不存在→`aidlc-unavailable`；均不 500。
- 安全：未知项目 403、敏感路径 403、SEL 有审计、全程不写 `aidlc/`。

前端：
- 新建项目路径→面板默认打开在资产页签（FR1）。
- 左树显示逻辑名；present 可点、ghost 不可点；**当前阶段高亮**、**最新文件行高亮**。
- 多页签：连开两份→两个 tab；mtime 最新者为激活 tab。
- 跟随：刷新后 latest 变→激活 tab **强制**切到/打开新文档（即便用户手动停在别的 tab）。
- 两种空态文案；定时刷新面板隐藏时停。

## 7. 改动文件清单（附录）

- 新增 `src/kiro_crew/dashboard/file_api/aidlc_assets.py`（装配+纯函数+端点）。
- `src/kiro_crew/dashboard/handlers.py`：re-export `api_project_aidlc_assets`。
- `src/kiro_crew/dashboard/routes/taskrunner.py`：注册 `GET /api/project/aidlc/assets`。
- `website/src/api/client/files.ts`：加 `aidlcAssets`；`ApiClient.refactor.surface.test.ts` 登记。
- `website/src/pages/chat/AssetsPanel.tsx`：树来源改 `aidlcAssets`、逻辑名显示、ghost、空态、定时刷新、右侧多页签 + 跟随 latest。
- 新建项目落地处：进 slot 时 `openPanelView(slot,'assets')` + 面板默认打开（仅新建路径）。
- i18n：`en.manual.json` / `zh-CN.json`（+ 伪语言）。
- 后端单测 `test/test_aidlc_assets_*.py`；前端测试 `website/src/test/assetsPanel*.test.tsx`。
- 本设计与 PRD 同 commit 更新两个 README 索引。

## 8. 实现记录（as-built，2026-10-24）

落地时与设计一致，另记两处实证细节：

- **EXECUTE 集合 + 每阶段进度都从 `aidlc-state.md` 的 `## Stage Progress` 区块解析**（`parse_stage_progress`），`graph export` 只提供阶段元数据与 `produces`。该区块内部还被 `### <PHASE> PHASE` 三级小标题再分段——解析时**只把二级标题 `## ` 当段落边界，三级 `### ` 不算**，否则第一个相位小标题之后的所有 stage 行会被漏掉（已加回归测试 `test_parse_stage_progress_survives_h3_phase_subheadings`）。
- **默认打开资产页签**走的是既有 `ONE_CHAT_PER_PROJECT` 首次激活 effect（原本开 Files 页签），把它从 `openView('files')` 改为 `openView('assets')` 即满足 FR1，无需新增 StudioPage 耦合或一次性 sessionStorage 通道；"关闭后尊重用户选择"的语义沿用原 effect。
- 真实意图（`citizen-prototype` 的 `261023-todo-list`）端到端验证通过：initialization 不显示、SKIP 不显示、1.1→1.4→2.3→2.4→2.5→2.6 时序、空壳阶段显示、ghost/present 正确、traceability 被滤除、currentStage=intent-capture、latest 指向唯一已生成文件。
- 后端装配端点作为 `handlers.files` 的 owner 模块接入（`compose()` 契约），因此契约测试 `test_dashboard_files_composition_contract.py` 的注册表（owner 列表、函数/常量清单、计数、shape 摘要、re-export 计数）与 `test_no_config_dir_in_async.py` 的受检文件清单同步更新。
