# AI Studio 首页：项目卡片改成网格 + 搜索 / 类型筛选 / 排序

页面：`https://aidlc-14409.gb10.jereh-pe.cn/studio`（开发容器挂的就是本仓库源码，改完刷新即可看到）。

## 目标
1. 项目列表从"一行一个"改成**网格卡片**，宽屏一行多张，窄屏自动变少。
2. 列表上方加一条工具栏：**搜索框**、**类型筛选**、**排序**。
3. 筛选后没有结果时，显示"没有符合条件的项目。"。

## 只许改这些文件
- `website/src/pages/StudioPage.tsx`
- `website/src/test/StudioPage.test.tsx`
- `website/src/i18n/locales/en.manual.json`、`zh-CN.json`、`en-XA.json`（只在 `pages.studioPage` 下**加键**，别的不动）

注意：三个语言文件里有别人还没存档的改动。**存档时这三个文件不要 `git add`**（会把别人的半成品一起交上去），只 add `StudioPage.tsx` 和 `StudioPage.test.tsx` 和任务文件，并在完成记录里写明"语言文件改了但没存档，等 master 一起交"。

## 步骤

### 1. 加文案键
在三个文件的 `"studioPage": { ... }` 里，`"open_failed"` 那行后面加（注意上一行补逗号，保持 JSON 合法、缩进一致，**不要用 json.dump 重写整个文件**，只插入这几行）：

| 键 | en.manual.json | zh-CN.json |
|---|---|---|
| search_placeholder | Search projects | 搜索项目 |
| filter_type | Type | 类型 |
| filter_all | All types | 全部类型 |
| filter_untyped | No type | 未设类型 |
| sort_label | Sort | 排序 |
| sort_recent | Recently active | 最近活动 |
| sort_created | Newest first | 最新创建 |
| sort_name | Name A–Z | 名称 A–Z |
| no_match | No projects match these filters. | 没有符合条件的项目。 |

`en-XA.json` 照已有格式写伪语言，例如 `"search_placeholder": "[Şèàŕçĥ þŕøĵèçţş ········]"`（方括号包住、字母换成带音标的、后面一串 `·`）。

### 2. 在 `StudioPage.tsx` 加一个纯函数（export，方便测试）
放在 `export default function StudioPage()` 上面：

```ts
import { compareText } from '../i18n/format'   // 名称排序必须用它，不许用 localeCompare

export type StudioTypeFilter = 'all' | 'citizen-prototype' | 'citizen-full' | 'none'
export type StudioSort = 'recent' | 'created' | 'name'
type StudioProject = { folder: ChatFolder; latest: ChatSlot | undefined }

const activityOf = (p: StudioProject) => (p.latest ? lastActivityEpoch(p.latest) : p.folder.created_at ?? 0)

export function filterAndSortProjects(
  projects: readonly StudioProject[], query: string, type: StudioTypeFilter, sort: StudioSort,
): StudioProject[] {
  const q = query.trim().toLowerCase()
  const out = projects.filter(({ folder }) => {
    if (type === 'none' ? !!folder.project_scope : type !== 'all' && folder.project_scope !== type) return false
    if (!q) return true
    return folder.name.toLowerCase().includes(q) || (folder.project_dir || '').toLowerCase().includes(q)
  })
  if (sort === 'name') return out.sort((a, b) => compareText(a.folder.name, b.folder.name))
  if (sort === 'created') return out.sort((a, b) => (b.folder.created_at ?? 0) - (a.folder.created_at ?? 0))
  return out.sort((a, b) => activityOf(b) - activityOf(a))
}
```

### 3. 改组件
- 原来的 `projects` useMemo 拆成两个：`allProjects`（只过滤 `!parent_id && !hidden` 并带上 `latest`，不排序）和 `projects = filterAndSortProjects(allProjects, query, typeFilter, sortBy)`。
- 新增三个 state：`query`（默认 `''`）、`typeFilter`（默认 `'all'`）、`sortBy`（默认 `'recent'`）。
- 页面外层宽度 `max-w-3xl` 改成 `max-w-6xl`。
- `allProjects.length > 0` 时，在列表上方渲染工具栏 `<div className="flex flex-wrap items-center gap-2" data-testid="studio-toolbar">`，里面：
  - `SearchInput`（从 `../components/ui` 引入），`data-testid="studio-search"`，placeholder 和 `aria-label` 都用 `pages.studioPage.search_placeholder`，`className="min-w-[180px] flex-1"`。
  - 原生 `<select data-testid="studio-type-filter" aria-label={filter_type}>`，选项：`all`→filter_all，`citizen-prototype`→`components.projectType.prototype`，`citizen-full`→`components.projectType.app`，`none`→filter_untyped。
  - 原生 `<select data-testid="studio-sort" aria-label={sort_label}>`，选项：recent / created / name。
  - 两个 select 用同一个 class：`bg-bg-elevated border border-border rounded-md px-2 py-1.5 text-text text-[13px] font-body outline-hidden focus-ring cursor-pointer`（只用设计变量类，**不许写颜色值**）。
- 空态：`allProjects.length === 0` 显示原来的 `empty`；有项目但筛选后为空，显示 `<EmptyState ... title={no_match} testId="studio-no-match" />`。
- 列表 `<ul data-testid="studio-project-list">` 的 class 改成 `grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-3`；`<li>` 加 `className="flex"`。
- 卡片 `Clickable`（保留 `data-testid="studio-project"` 和 `data-folder-id`）改成竖排：`flex w-full flex-col gap-3 rounded-lg border border-border bg-bg-accent p-4 hover:border-border-strong`
  - 上半：文件夹图标 + 名称 + 路径（路径 truncate，加 `title` 显示全路径）。
  - 下半 `mt-auto flex items-center justify-between`：左边类型标签（保留 `data-testid="studio-project-type"`，没类型就放一个空 `<span />`），右边时间 / "正在打开…" / "还没有会话"（逻辑照旧）。
- 所有用户看得到的字都走 `i18nT(...)`，不许写死中英文。

### 4. 测试（加到 `website/src/test/StudioPage.test.tsx`）
新增 `describe('filterAndSortProjects')`，造三个项目：`a` 名 beta 创建 1 类型 citizen-prototype；`b` 名 Alpha 创建 3 类型 citizen-full；`c` 名 gamma 创建 2 无类型（`latest` 都是 undefined）。断言：
- name 排序 → `['b','a','c']`；created → `['b','c','a']`；recent → `['b','c','a']`
- 类型 `citizen-full` → `['b']`；`none` → `['c']`
- 搜 `ALP` → `['b']`；搜 `/w/c`（project_dir 设成 `/w/<id>`）→ `['c']`

## 验收（只跑这些，别跑全量）
```bash
cd website && npx vitest run src/test/StudioPage.test.tsx
cd website && npx tsc --noEmit -p tsconfig.json 2>&1 | grep StudioPage   # 必须没有输出
```
然后浏览器打开上面的网址确认：卡片是网格、三个控件能用。
提交信息：`feat: show studio projects as a filterable sortable grid`
