# 需求：资产页签（AI-DLC 过程资产）

> 一句话：新建项目进入会话后，右侧活动面板**默认打开在「资产」页签**。左边按**编排好的阶段**列出每个阶段**应该产出的文档**（提前把树的结构立好），再去探每个文档是否已生成：已生成的能点开、在右侧**多页签**里看/改，没生成的是"虚的"（灰、不能点）。资产会**定时刷新 + 手动刷新**，**最近更新的那份文档**自动成为右侧**当前激活页签**，并随更新**跟随切换**。
>
> 参考来源：`~/repo/github.com/awslabs/aidlc-workflows/docs/jereh-fork/stage-artifacts.zh.md`（fork 里的 `gen-stage-artifacts.ts` 生成的权威"阶段→产出文档"清单，与引擎同一份阶段图）。

## 1. 背景与目标

### 背景
- KiroCrew 的项目里装了 AI-DLC（aidlc-workflows）。它跑工作流时，按**提前编排好**的阶段（stage）顺序推进，每个阶段**预先就定好了要产出哪些文档**。
- 已有一个「资产」页签（第一轮做的）是**从磁盘已有文件反推**树 —— 只能看到"已生成"，看不到"本该产出、但还没生成"的文档，看不出进度和缺口。
- 新建项目的流程：建好后**直接进入项目会话页并发送第一句话**，右侧活动面板默认打开 —— 这正是展示 AI-DLC 进度的最佳位置。

### 目标
1. **进入即见**：新建项目进会话页时，活动面板默认打开，且默认停在「资产」页签。
2. **结构先行**：资产树第一层=阶段，第二层=该阶段应产出的文档（**来自编排**，不是磁盘反推）；**先把完整结构立好，再去填每个文档的状态**。
3. **状态可见**：每个文档标"已生成/未生成"，未生成的虚化、不可点。
4. **时序正确**：阶段按工作流真实时序排列；只展示当前活跃意图所属范围（scope）里会执行的阶段。
5. **会刷新**：定时自动刷新 + 右上角手动刷新按钮，刷新即调后端重新装配。
6. **多页签编辑**：右侧用多页签，可同时打开多份文档；看/改复用现有文件编辑器。
7. **跟随最新**：**最近更新的那份已生成文档**自动在右侧打开并成为**当前激活页签**；刷新发现"最近更新"变了，激活页签**跟随切换**到新的那份。
8. **逻辑名显示**：资产树里文档显示**逻辑名**（如 `intent-statement`），不显示文件名。

### 非目标
- 不触发/推进工作流（agent 的事）；本页签只读地展示编排 + 让用户看/改已生成文档。
- 不新建文档、不"占位生成"未生成文档。
- 不改 aidlc 任何行为。
- 不做跨意图对比（一次只看当前活跃意图）。

## 2. 通用语言（Ubiquitous Language）

一词一义，代码/文档/界面一致。

| 名称 | 定义 | 同义/禁用 |
|---|---|---|
| 项目目录（project dir） | 当前会话绑定的项目根目录，前端已有 `projectDir`，aidlc 的东西在它下的 `aidlc/`。 | 禁用"工作区"指代它 |
| 空间（space） | aidlc 隔离命名空间，默认 `default`，`aidlc/spaces/<space>/`。 | — |
| 活跃空间（active space） | 当前生效空间，由单行指针 `aidlc/active-space` 指明。 | — |
| 意图（intent） | 一次工作流实例，目录 `aidlc/spaces/<space>/intents/<intent-dir>/`。 | 不叫"任务/项目" |
| 活跃意图（active intent） | 当前推进的那一个意图，**有且只有一个**，由 `.../intents/active-intent` 指针指明。 | — |
| 记录目录（record / `<record>`） | 活跃意图自己的目录，阶段产出文档落在它下面。 | — |
| 范围（scope） | 意图选的工作流档位（`citizen-prototype`/`mvp`/`enterprise`…），**决定哪些阶段执行/跳过**，记在 `aidlc-state.md`。 | — |
| 阶段（stage） | 工作流步骤：slug、编号 `number`（`1.1`）、显示名 `name`、相位。 | — |
| 相位（phase） | 阶段大分组：`initialization`/`ideation`/`inception`/`construction`/`operation`。 | 不与 stage 混用 |
| 时序（stage order） | 执行先后，由 `number` 数值分段决定（`1.1<1.4<2.3<2.10`）。 | — |
| 执行/跳过（EXECUTE/SKIP） | 某范围下某阶段是否执行；范围默认 + 意图级覆盖共同决定。 | — |
| 产出文档（document） | 阶段应产出的文档：逻辑名 `artifact`（`intent-statement`）、文件名 `file`（`intent-statement.md`）、落盘路径。 | 界面叫"文档/资产"，显示用逻辑名 |
| 逻辑名（artifact name） | 产出文档的登记名，**界面显示它**。 | 禁用文件名做显示 |
| 已生成（present） | 产出文档对应文件在磁盘真实存在 → 可点开。 | — |
| 未生成（ghost/虚） | 被编排进来但磁盘还没有 → 灰显不可点。 | 禁用"缺失/错误"——不是错，是还没到 |
| 最近更新文档（latest） | 当前所有**已生成**文档中，磁盘修改时间（mtime）最新的那一份。 | 见 §7 口径 |
| 当前阶段（current stage） | `aidlc-state.md` 标为进行中（`[-]`/`In Progress`/`Current Stage`）的那个 EXECUTE 阶段。界面高亮它。 | — |
| 排除项（excluded） | 不作为资产展示的产出：memory 类、traceability 类（`traceability`/`cross-unit-traceability`）、整个 initialization 相位。 | 用户定案 |
| 编排（plan） | "范围→阶段→顺序→产出文档"的权威定义，来自 aidlc（见 §数据源）。 | — |

## 3. 限界上下文与关系

### 3.1 AI-DLC 编排上下文（aidlc 侧，只读事实源）
- 职责：定义"范围→阶段→产出文档"的权威编排，以及活跃空间/意图/范围。
- 只读产物（见 §数据源）：阶段清单（含每阶段 `documents[]` = 逻辑名/文件名/路径、`scopes`、`other_files`）、指针文件、`aidlc-state.md`、产出文档落盘位置 `<record>/<phase>/<slug>/<file>`、以及每个已生成文件的 **mtime**。
- 边界：我方只读，绝不写/触发/改 aidlc。

### 3.2 资产装配上下文（KiroCrew 后端）
- 职责：把上面装配成一棵带状态的"资产树"交给前端。步骤：
  1. 定位活跃空间 + 活跃意图 + 记录目录。
  2. 取编排（该 scope 会执行的阶段，按时序；每阶段的产出文档逻辑名/文件名/路径）。
  3. 读 `aidlc-state.md` 的 scope 与意图级 EXECUTE/SKIP 覆盖。
  4. **先确立结构**：算出阶段集合 + 每阶段文档清单（此时还不管生成没生成）。
  5. **再填状态**：对每个文档路径 `stat` → `present` + `mtime`（已生成才有 mtime）。
  6. 算出 `latest`（所有 present 文档里 mtime 最大者）。
  7. 返回带状态的树（结构见设计）。
- 边界：装配只在后端、只读；前端不自己 shell、不拼编排规则。

### 3.3 资产浏览上下文（前端 活动面板）
- 职责：渲染资产树（左）；右侧**多页签**打开已生成文档看/改；未生成虚化不可点；定时 + 手动刷新；按 `latest` 自动开/切激活页签。
- 边界：不解析 aidlc 文件、不拼文件名规则；文档读/存复用 `/api/file-read`、`/api/file-write`。

### Context Map
```
AI-DLC 编排上下文 ──(只读: 阶段清单/指针/state/磁盘 stat+mtime)──▶ 资产装配上下文(后端)
资产装配上下文 ──(HTTP: 带状态+latest 的资产树 JSON)──▶ 资产浏览上下文(前端)
资产浏览上下文 ──(复用 /api/file-read, /api/file-write)──▶ 文件读写(既有)
```
编排=Supplier；装配=Customer+防腐层（把 aidlc 多种原始形态归一成树）；前端=纯消费者。解析/装配只在后端一处，不与前端重叠。

## 数据源（权威编排从哪来）

参考 fork 文档 `aidlc-workflows/docs/jereh-fork/stage-artifacts.zh.md`：fork 里 `gen-stage-artifacts.ts` 能生成 `build/stage-artifacts.json`，含 `stages[].documents[]`（artifact/file/path）、`other_files[]`、`scopes`，与引擎同一份阶段图。

- 已核实：该 JSON 的 stage 数(35)、citizen-prototype 的 EXECUTE 集合，与**运行容器里 `aidlc engine graph export`** 的输出**完全一致**。
- 关键事实：**运行容器里没有这份 JSON，也没有该脚本**（只在 fork 源码仓）；但容器里 `aidlc engine graph export` 实测可用。
- 结论（详见设计）：后端运行时以 **`aidlc engine graph export`** 为源（容器一定有），文档清单按 aidlc 文件名规则拼出；`stage-artifacts.json` 作为"该拼成什么样"的权威参照。`other_files`（如原型 `index.html`）首版取舍见设计。

## 4. 领域事件 / 关键交互

| 事件 | 触发 | 载荷要点 | 消费方 |
|---|---|---|---|
| AssetTreeResolved | 打开页签 / 定时或手动刷新 → 装配成功 | `{ scope, intent, stages[], latest }` | 前端渲染左树 + 决定激活页签 |
| LatestChanged | 刷新后 `latest`（mtime 最大的 present 文档）变了 | `{ latestPath }` | 前端打开/切到该文档为激活页签 |
| ActiveIntentAbsent | 项目 `aidlc/` 无活跃意图 | `{ reason:"no-active-intent" }` | 空态文案 |
| AidlcUnavailable | 没装 aidlc / export 跑不出 | `{ reason:"aidlc-unavailable" }` | "此项目未启用 AI-DLC" |
| AssetOpened | 点一个 present 文档 | `{ path }` | 右侧多页签打开（既有 file-read） |

- 幂等：装配是只读查询，可随时重算；刷新即重触发。未生成文档不产生事件。

## 5. 功能需求（从模型导出）

| 编号 | 需求 | 来自 |
|---|---|---|
| FR1 | 新建项目进会话页时，右侧活动面板**默认打开**并**默认停在「资产」页签**。 | 目标1 |
| FR2 | 自动定位当前活跃空间+活跃意图，只展示这一个意图。 | 活跃意图唯一 |
| FR3 | 第一层=范围内会执行的阶段，按 `number` 时序；跳过的不出现。 | 范围+EXECUTE/SKIP+时序 |
| FR4 | 阶段显示名用 `name`，带编号；不用 slug 直显。 | 阶段.name |
| FR5 | 第二层=该阶段应产出的文档，**先把完整清单立出来**（不管是否已生成）。 | 结构先行 |
| FR6 | 资产树文档**显示逻辑名**（`intent-statement`），不显示文件名。 | 目标8 |
| FR6b | 资产树**不显示 memory 与 traceability 类**产出（逻辑名含 `memory`/`traceability`/`cross-unit-traceability`），装配时即滤除。 | 用户定案 |
| FR7 | 每个文档标"已生成/未生成"：present 可点，ghost 灰显不可点。 | present/ghost |
| FR7b | 阶段范围：**排除 initialization 相位**（不显示）；**后续会执行的阶段即使暂无已生成文档也要显示为空壳**（里面文档全是虚的）。 | 用户定案 |
| FR7c | **高亮当前阶段**（`aidlc-state.md` 标为进行中的那个 EXECUTE 阶段）。 | 用户定案 |
| FR8 | 右侧**多页签**，可同时打开多份文档；看/改复用现有编辑器，保存走既有写接口。 | 目标6 |
| FR9 | **最近更新文档**（present 里 mtime 最大者）自动打开并成为**激活页签**；左树里该文档行也**高亮**。 | 目标7 |
| FR10 | 刷新后 latest 变了，激活页签**强制切换**到新的那份（即使用户手动停在别的页签；若未开则打开它）。 | 用户定案（强制切回） |
| FR11 | 定时自动刷新 + 右上角手动刷新；刷新即调后端重新装配。 | 目标5 |
| FR12 | 意图级覆盖（state 的 Execute/Skip）优先于范围默认网格。 | EXECUTE/SKIP 覆盖 |
| FR13 | 无活跃意图 / 未装 aidlc 时显示对应空态，不报错、不空树。 | ActiveIntentAbsent/AidlcUnavailable |
| FR14 | 装配只读：绝不写 aidlc 文件、不触发工作流。 | 只读边界 |

## 6. 验收标准

1. **进入即见**：新建一个项目 → 自动进会话页、发出第一句话 → 右侧活动面板已打开且停在「资产」页签（不用手点）。
2. **结构先行 + 时序 + 空壳**：`citizen-prototype` 意图里，左树第一层按 `1.1 → scope-definition → requirements-analysis → user-stories → refined-mockups → html-prototype` 这类 EXECUTE 顺序出现，SKIP 的（如 market-research）不出现，**initialization 的阶段不出现**；每个会执行的阶段下**立刻**列出其全部应产出文档（哪怕都还没生成，空壳阶段也在）。
3. **逻辑名**：文档行显示 `intent-statement`，不是 `intent-statement.md`。
4. **状态**：已存在的 `intent-capture-questions` 可点，不存在的 `intent-statement` 灰显不可点。
5. **不显示 memory/traceability**：`user-stories`、各 construction 阶段下**看不到 traceability / cross-unit-traceability**；任何阶段下看不到 memory 类文件。
6. **高亮当前阶段**：state 标为进行中的那个阶段（如 `intent-capture`）在左树里高亮，其余不高亮。
7. **多页签 + 最新激活 + 最新文件高亮**：连点开两份已生成文档 → 右侧出现两个页签；mtime 最新的那份是当前激活页签，且左树里对应那行**高亮**。
8. **强制跟随最新**：手动切到别的页签后，在意图目录改动/新增一份文档使其 mtime 最新 → 下次刷新 → 右侧**强制**切到/打开该文档为激活页签。
9. **刷新**：手动点刷新即重新装配；原本 ghost 的文档被生成后 → 刷新后变为可点。
10. **空态**：无 `active-intent` → "还没有活跃意图"；未装 aidlc → "此项目未启用 AI-DLC"；都不 500、不空白树。
11. **只读**：全程不改 `aidlc/` 下除用户手动编辑保存的文档以外的任何文件（`git status` 核对意图目录）。

## 7. "最近更新"口径（已定）

- 采用**文件 mtime**：后端 stat 每个 present 文档时顺带取 mtime，返回里带上；`latest` = mtime 最大的 present 文档。
- 前端：首次装配后打开 `latest` 为激活页签并在左树高亮该行；每次刷新比较 `latest` 是否变化，变了就**强制**切/开（FR9/FR10）。
- mtime 并列时取阶段时序里更靠后的那个（稳定可复现）。

## 8. 与第一版的差异

| | 第一版（已合入） | 本需求 |
|---|---|---|
| 树来源 | 磁盘已有文件反推 | aidlc 编排（应产出清单，结构先行） |
| 第一层 | 意图目录实际子目录 | 范围内会执行的阶段（按时序） |
| 第二层 | 实际存在的文件 | 阶段应产出文档（含未生成），**显示逻辑名** |
| 未生成 | 不显示 | 显示为虚、不可点 |
| 右侧 | 单文件 | **多页签**，最新文档为激活页签、跟随更新 |
| 打开行为 | 手动从+菜单打开页签 | 新建项目后**默认打开在资产页签** |
| 刷新 | 手动 | 定时 + 手动 |
| 数据 | browse-files/file-read | 新增后端装配（graph export + state + stat/mtime） |

本需求**取代**第一版"按磁盘反推"的树逻辑；文件读/改交互复用。

## 10. 追加需求：提问文件强化 + 焦点优先级机制（2026-10-24）

- **提问文件（questions）视觉强化**：逻辑名以 `-questions` 结尾的文档，换独立图标（问号气泡）+ 加粗，提升关注度。
- **answer 空缺检查**：后端读 present 的 questions 文件，判断每个 `[Answer]:` 是否都已填（有一个空=未答完）。未答完的行用警示色 + "待回答"徽标，一眼可见。
- **独立的焦点优先级机制（`focus`）**：决定"当前该打开哪个文件作激活页签"。这是一张**有序优先级阶梯表**（可维护，加/改一条=改一行）：
  1. **最高：有未答问题的 questions 文件**；多个取最新。
  2. 其次：最新更新的已生成文件（原 latest）。
  3. 都没有 present 文件：不打开。
- 前端"强制跟随激活页签"从跟 `latest` 改为跟 `focus`。左树的"最新文件高亮"仍用 `latest`。
- 设计细节见 design §1.4（焦点优先级机制）。

## 9. 已定决策（原开放问题，用户已拍板）

- ✅ "最近更新"用 **mtime**（见 §7）。
- ✅ **只列 `graph export` 包含的**产出文档；`other_files`（如原型 `index.html`）首版不列。
- ✅ **initialization 相位不显示**；**后续会执行的阶段即使暂无已生成文档也显示为空壳**。
- ✅ **高亮当前阶段**（state 标为进行中的 EXECUTE 阶段）+ **高亮最新修改的文件行**。
- ✅ **强制切回**：用户手动切页签后，latest 再变仍强制切到最新。
- ✅ 定时刷新间隔 **5–10s**；后期优化可与**聊天事件绑定**触发（agent 刚产出文档时才刷）。
- ✅ **不显示 memory 与 traceability 类**产出（逻辑名含 `memory`/`traceability`/`cross-unit-traceability`）。

### 仍待确认
- [assumption] construction 的 per-unit 阶段（一阶段多单元、多份同名文档）首版按单一路径处理，可能漏列单元级实例；标注为待后续。
- [assumption] `reverse-engineering`（codekb，产出落空间级不在 record）首版可能误标未生成；待后续。
