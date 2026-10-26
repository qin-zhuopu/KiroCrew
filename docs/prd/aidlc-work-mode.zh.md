# 需求：工作模式（AI-DLC scope）的统一命名与实时一致显示

> 一句话：把 AI-DLC 的 `scope` 在整个界面上统一叫**「工作模式」**，给全部 13 个工作模式配**中文名**；让 **Studio 项目卡片**和**会话里的资产面板**都读**同一个来源**——当前活跃意图实际在跑的工作模式，用中文名显示，两处**实时一致**。建项目时仍只给两个选项（原型 / 完整应用），后期若在流程中被改成别的工作模式，**尊重实际、按实际显示**。

## 1. 背景与目标

### 背景（病灶，有实据）
- 现象（用户在 `aicoding-14409` 实测）：同一个 `todo` 项目，Studio 卡片上写"原型"，但进会话后资产面板写"范围：classic"，两处对不上，且 `classic` 是英文、业务用户看不懂。
- 查清的根因（两个不同字段被当成一回事）：
  - **卡片**读的是项目设置文件 `aidlc.settings.json` 的 `flags.defaultScope`（= `citizen-prototype`）——这是**建项目时选定的默认类型**，建完就固定，不随流程变。
  - **资产面板**读的是当前意图 `aidlc-state.md` 里的 `Scope` 字段（= `classic`）——这是**这条意图实际在跑的工作模式**，流程中可被改。
  - 两者语义不同、取值可以不同，于是出现"卡片原型 / 面板 classic"的不一致。
- 另两个问题：
  - **术语**：`scope` 现在在资产面板译作"范围"，对无 IT 背景的业务用户不可懂；英文 `classic` 直接裸露更糟。
  - **覆盖不全**：现有前端 `projectTypeLabel` 只认 `citizen-prototype→原型`、`citizen-full→完整应用`，其余 11 个工作模式**原样显示英文**（classic、mvp、poc、enterprise…）。
- 事实核对（2026-10-26，aidlc 源码仓）：aidlc 的 `scope-grid.json` 里 13 个工作模式**只有阶段执行表（EXECUTE/SKIP），没有任何显示名/中文名/描述**；aidlc 的语言包 `names.json` 只有 `stages` 和 `artifacts` 两段，**没有 `scopes` 段**。即 **aidlc 侧没有工作模式的中文名**，需由 KiroCrew 提供。

### 目标
1. **统一术语**：界面上凡出现 `scope` 的地方（资产面板、项目卡片、建项目 UI 的类型选择、筛选器）统一叫**「工作模式」**。
2. **全量中文名**：为全部 13 个工作模式各配一个中文名；显示一律用中文名，取不到名时回落英文 slug（永不报错、不空白）。
3. **实时一致**：Studio 卡片与资产面板都显示**当前活跃意图实际在跑的工作模式**，取同一个来源，两处一致。卡片不再显示建项目时的 `defaultScope`。
4. **建项目仍两选**：新建项目只给「原型 / 完整应用」两个选项（对应 `citizen-prototype` / `citizen-full`），不扩大。
5. **尊重后期改动**：意图在流程中被改成别的工作模式（如 classic），卡片与面板都按**实际**显示其中文名，不回退、不纠正、不报错。

### 非目标
- 不改 aidlc 任何行为、不改 aidlc 的 scope 定义。
- 不在建项目 UI 增加选项（仍只两个）。
- 不阻止流程中修改工作模式（那是 aidlc/agent 的事），只如实反映。
- 不做跨意图对比；一个项目的卡片只反映其**当前活跃意图**的工作模式。

## 2. 通用语言（Ubiquitous Language）

一词一义，代码 / 文档 / 界面一致。

| 名称 | 定义 | 同义 / 禁用 |
|---|---|---|
| 工作模式（work mode） | 面向用户的术语，指 AI-DLC 的 `scope`：一套"哪些阶段执行、哪些跳过"的预设。界面一律叫"工作模式"。 | **禁用**"范围"(scope 的旧译)、禁裸露英文 `scope`/`classic` 等给用户 |
| scope（slug） | 工作模式的稳定机器标识（`citizen-prototype`、`classic`、`mvp`…），aidlc 的登记名。仅代码内部与数据文件用，**不直接显示给用户**。 | 内部 id，非显示名 |
| 工作模式中文名 | 一个 scope slug 对应的中文显示名（见 §5 码表）。 | — |
| 默认工作模式（default work mode） | 建项目时写入 `aidlc.settings.json` `flags.defaultScope` 的那个 scope，建完固定。**仅用于新建项目的初值**，不作为卡片显示来源。 | 不等于"当前工作模式" |
| 当前工作模式（current work mode） | 当前活跃意图 `aidlc-state.md` 的 `Scope` 字段值——这条意图**实际在跑**的 scope。**卡片和资产面板的唯一显示来源**。 | 权威显示值 |
| 活跃意图（active intent） | 当前推进的那一个意图，由 `aidlc/spaces/<space>/intents/active-intent` 指针指明，有且只有一个。 | — |
| 项目卡片（studio project card） | Studio 页里一个项目一张的卡片，现有字段把 scope 显示为"项目类型"。 | — |
| 资产面板（assets panel） | 会话右侧活动面板的「资产」页签，头部有一行显示工作模式。 | — |

## 3. 功能需求（从模型导出）

- FR1（术语）：资产面板头部那行标签文案从"范围"改为"工作模式"；Studio 卡片、建项目类型选择、Studio 类型筛选器涉及 scope 的用户可见文案统一为"工作模式"族。
- FR2（中文名）：资产面板与卡片显示工作模式时，用 §5 码表的中文名；slug 不在码表时显示原始 slug（回落），不显示空白、不抛错。
- FR3（卡片实时来源）：项目卡片显示的工作模式 = 该项目**当前活跃意图**的"当前工作模式"（读 `aidlc-state.md` 的 `Scope`）。当项目没有活跃意图 / 读不到时，回落到 `defaultScope`；再读不到则不显示工作模式标签。
- FR4（面板来源不变、措辞改）：资产面板继续显示当前意图的 `Scope`（本就实时），仅改标签文案与中文名渲染。
- FR5（两处一致）：同一项目、同一活跃意图下，卡片与资产面板显示的工作模式中文名**相同**。
- FR6（建项目两选）：新建项目 UI 的类型选择仍只有「原型 / 完整应用」两项，写入对应的 `citizen-prototype` / `citizen-full` 作为 `defaultScope`。
- FR7（筛选器一致）：Studio 的"按类型筛选"若按 scope 过滤，过滤依据与卡片显示来源一致（当前工作模式），避免筛选和显示对不上。

## 4. 验收标准（可观测、可复现）

- AC1：`todo` 项目当前意图 `Scope=classic` 时，Studio 卡片与资产面板**都**显示"标准"（classic 的中文名），不再出现一处"原型"一处"classic"。
- AC2：资产面板头部那行文案是"工作模式"，不是"范围"。
- AC3：任取一个 slug 不在码表的工作模式（模拟 `Scope: some-new-scope`），卡片与面板显示 `some-new-scope`（回落英文），不空白、不报错。
- AC4：新建项目 UI 仍只有两个选项；选"原型"建出的项目 `defaultScope=citizen-prototype`。
- AC5：把某项目活跃意图的 `Scope` 从 `citizen-prototype` 改成 `mvp` 后刷新，卡片与面板都变成"最小可用版"。
- AC6：无活跃意图的项目，卡片回落显示 `defaultScope` 的中文名；完全无 scope 信息的项目，卡片不显示工作模式标签（不报错）。

## 5. 工作模式中文名码表（13 个，权威）

| scope slug | 中文名 | 说明（给文档读者，非界面文案） |
|---|---|---|
| citizen-prototype | 原型 | 建项目"原型"选项写入的默认模式 |
| citizen-full | 完整应用 | 建项目"完整应用"选项写入的默认模式 |
| classic | 标准 | 经典全流程（逆向+需求+设计+编码+测试） |
| mvp | 最小可用版 | 最小可用产品 |
| poc | 概念验证 | 概念验证 |
| enterprise | 企业级 | 企业级全流程 |
| express | 快捷 | 快速通道 |
| feature | 加功能 | 在既有系统上加功能 |
| bugfix | 修缺陷 | 修 bug |
| refactor | 重构 | 代码重构 |
| infra | 基础设施 | 基础设施类 |
| security-patch | 安全补丁 | 安全修复 |
| workshop | 工作坊 | 教学/工作坊 |

- 码表**做在 KiroCrew**：aidlc 的语言包没有 scope 段（已核实），且 scope 列表稳定（aidlc 大版本才动），内置最省事、最可靠。
- 预留演进：若将来 aidlc 在其 `names.json` 补了 `scopes` 段，可改为"优先读 aidlc、内置码表兜底"，与资产名（stage/artifact 读 aidlc）的处理对齐。

## 6. 设计文档

见 `docs/design/aidlc-work-mode.design.zh.md`。
