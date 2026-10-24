# 修剩下 6 条「按语种写死期望」的前端测试（下架 10 种语言的余账）

## 背景
提交 `cdf18123d2` 删掉 10 个语言文件后，`website/src/test/cronUtils.test.ts` 和
`website/src/test/metricValueIntegrity.test.ts` 还在按已删语种写死期望。
`changeLanguage('de')` **不报错**，会静默回落成 `en`（`supportedLngs` 在 `initI18n` 里限死），
所以这些用例不是「跳过」而是拿英文输出去比德语/日语的期望串。

任务 001 的验收清单没含这两个文件，故单开一单。根因同源，与本单的 6 条实测：

```
$ cd website && npx vitest run src/test/cronUtils.test.ts src/test/metricValueIntegrity.test.ts
 ❯ src/test/cronUtils.test.ts (55 tests | 5 failed)
 ❯ src/test/metricValueIntegrity.test.ts (4 tests | 1 failed)
Test Files  2 failed (2)
```
即两个文件 59 条用例里 6 条红。红在 `src/test/cronUtils.test.ts` 的
`translates the weekday name`、`translates the month name and respects the locale
field order`、`does not double the CJK month affix`、
`uses the locale 24-hour clock where that is the convention`、
`renders the day in the locale numbering system`，以及
`src/test/metricValueIntegrity.test.ts` 的
`leaves a locale that already uses a non-breaking separator alone`。
下文只按**用例标题**点名，不写行号（行号会随重构漂）。

## 目标
下面 6 条全绿，且**不许把删掉的语言文件加回来**。
4 条换语种能修（性质不变），2 条的性质在现存语种里复现不出来 —— 那 2 条要先定取舍，
见「要你拍的」，别顺手删掉了事（仓里 `docs/system-specs/common/take-away-changes.md`
要求「拿走东西」的改动逐条列读者）。

## 改哪里
`src/test/cronUtils.test.ts` 的 `describe('fmtCron localization')` 里那 5 条用例，
加上 `src/test/metricValueIntegrity.test.ts` 的
`leaves a locale that already uses a non-breaking separator alone`。

**只改测试。** 源码不用动：`src/utils/cronUtils.tsx` 的 `cronClock`、
`cronMonth`、`cronMonthDay` 全走 `Intl` + `activeLocale()`，没有任何语种清单。

### 可以换语种修的 4 条（性质保留）
实测在架语种的 `Intl` 输出（`node` 直接探的，非推测）：

| 语种 | 周一(short) | 13:00 | 数字 30 |
|---|---|---|---|
| en | `Mon` | `1:00 PM` | `30` |
| zh-CN | `周一` | `13:00` | `30` |

1. `translates the weekday name`
   现在断言 `ja` 含 `月`。换 `zh-CN` 并把期望改成含 `周`（zh-CN short 是 `周一`，不含 `月`）。
2. `translates the month name and respects the locale field order`
   现在断言 `de` = `0:00 · 30. Feb.`、`fr` = `0:00 · 30 févr.`。换 `zh-CN` 后
   期望是 `0:00 · 2月30日`（用 node 照搬 `cronMonthDay`+`cronClock` 复刻出来的，见第 3 条；
   仍以实跑为准）。
   **性质变化要写进完成记录**：换过去之后「字段顺序与缩写由格式化器给」这个性质
   仍然被验，但德语那种**「日在前 + 缩写带点」的拼法不再有人验**，中文验的是
   「裸数字 + 月 … 日」。不要默默换掉。
3. `does not double the CJK month affix`
   红的是用例里 `ja` 那一行。**注意**：紧随其后的 `zh-CN` 那一行本轮**从未执行过**
   （vitest 在 `ja` 那行就抛出，日志里 `zh-CN` 那行只作为上下文回显出现，
   既不是失败行也不是通过行），
   所以「它在架且是绿的」这句我**没有**实测依据，别当既成事实用。
   我用 node 逐条照搬 `cronMonthDay` + `cronClock` 的取值路径复刻了一遍 zh-CN：
   `formatToParts` 给 `2` / `月` / `15` / `日`，替掉 day 后得 `"0:00 · 2月30日"`，
   与那条 `zh-CN` 用例的期望串一致 —— 这是**预测**，不是观测。
   改法：删掉 `ja` 那行，然后**必须看到 `zh-CN` 那条断言真的跑过并绿**（跑整个文件即可），
   性质由它继续验。
4. `uses the locale 24-hour clock where that is the convention`
   `de` 换 `zh-CN`：实测 zh-CN 的 `hour:'numeric'` 输出 `13:00`，不含 `AM`/`PM`，含 `13`。
   三条断言原样保留。

### 性质复现不出来的 2 条（要先定取舍）
5. `renders the day in the locale numbering system`
   验的是 `bn` 用孟加拉数字（`৩০`，不是 `30`）。实测在架三个语种
   （`en` / `zh-CN` / `en-XA`）的 `Intl.NumberFormat` 输出全是 ASCII `30`。
   **没有任何现存语种发非 ASCII 数字**，这条性质没有载体。
6. `leaves a locale that already uses a non-breaking separator alone`
   验的是「本来就用窄空格 U+202F 的语种，归一化不能把它改成 U+00A0」。
   实测 `fmtUnit(5289,'megabyte',{maximumFractionDigits:0})` 的空格码位：
   `en` 无空格、`zh-CN` 是 U+0020（正是会被提升成 U+00A0 的那种）、只有 `fr` 是 U+202F。
   **在架语种没有一个发 U+202F**，也没有测试接缝能直接注入一个 locale
   （`activeLocale()` 只读 `i18next.resolvedLanguage || i18next.language`，
   `src/i18n/format.ts` 里的 `activeLocale`；全仓测试里没有任何一处直接给这两个字段赋值 ——
   `grep -rn 'i18next\.language\s*=\|resolvedLanguage\s*=' src --include='*.test.ts*'`
   零命中。这条负结果带正对照：同一模式喂一个已知含赋值的样本命中 1，
   喂 `i18next.language !== 'en'` 命中 0，说明不是模式写坏了）。

## 要你拍的（第 5、6 条）
- 甲：删掉这两条用例，在完成记录里写明「U+202F 与非 ASCII 数字两条护栏随语种下架失去载体」。
- 乙：把断言改成不依赖语种的形式（例如直接对归一化函数喂含 U+202F 的串，绕开 `Intl`）——
  得先看那两处有没有可喂的接缝，可能要动源码，动源码就超出「只改测试」。
- 丙：留 `it.skip` 加注释说明原因（不推荐：等于静默失守，且仓里没人这么写过）。

## 测试耗时
- 一次只跑一个文件：`cd website && npx vitest run src/test/cronUtils.test.ts`
- 禁止不带文件的 `npx vitest run`、禁止 `npm run test`。

## 验收
```bash
cd website && npx vitest run src/test/cronUtils.test.ts src/test/metricValueIntegrity.test.ts
```
0 failed。提交信息：`test: retarget cron and metric locale assertions to zh-CN`

## 规矩
- 别把删掉的语言文件加回来。
- 这棵工作树里有别人未存档的改动，`git add` 只写自己的文件名，禁止 `-A` / `.` / `-a`。
- 不要 `git stash`、`git push`、`--no-verify`。
- 已知无关的旁证（本单不用管，跑全目录时若见它们红不是你的锅）：
  `src/i18n/deadKeys.test.ts`、`contextSidecar.test.ts`、`dynamicKeys.test.ts`
  三条红来自另一条已提交的功能线，见 `docs/tasks/doing/001-*.md` 的「卡住」。

## 完成记录（2026-10-24 11:59，工号 p224）

**改了哪些文件**：只改测试，源码一行没动。
- `website/src/test/cronUtils.test.ts`：第 1、2、3、4 条按任务书换 `zh-CN`（`translates the weekday name` 断言含 `周`；`translates the month name and respects the locale field order` 换成 `0:00 · 2月30日`，de/fr 两行删掉；`does not double the CJK month affix` 删掉 `ja` 行；`uses the locale 24-hour clock…` 用 zh-CN）。第 5 条 `renders the day in the locale numbering system` 走**乙**：新增一个 test-only 的 `inDroppedLanguage('bn', …)`，写 `i18next.resolvedLanguage` 再 `__resetFormatterCache()`，把 bn 这个「已下架但 Intl 还在」的语种重新喂给格式化器。
- `website/src/test/metricValueIntegrity.test.ts`：第 6 条 `leaves a locale that already uses a non-breaking separator alone` 同样走乙，加同构的 `withDroppedLanguage('fr', …)`。

**「要你拍的」我按乙做了，理由**：任务书写乙「可能要动源码」，实测**不用动源码** —— `activeLocale()` 读 `i18next.resolvedLanguage`，测试里直接给这个字段赋值就能绕过 `supportedLngs` 回落，`changeLanguage('bn')` 做不到、直接赋值做得到（下面负对照为证）。所以乙落在「只改测试」范围内，甲（删两条护栏）与丙（`it.skip`）都没有必要。**没人拍板我就自己选了，如果 owner 要甲，回滚这两处 helper 即可。**

**为什么这样选是安全的**：这个赋值态在 app 里不可达（`resolvedLanguage` 是 i18next 自己的解析结果，UI 只能 `changeLanguage`），所以它不会污染真实行为；共享的 `afterEach` 会把它复位（下面泄漏对照为证）。测的性质仍然成立：**这条代码不替换格式化器给的数字与分隔符**，只是原本由 bn/fr 这两个已删语种顺带提供的载体没了。

**跑了哪些命令、结果**（都在 `website/` 跑）
- 验收那条：`npx vitest run src/test/cronUtils.test.ts src/test/metricValueIntegrity.test.ts` → `Test Files 2 passed (2)` / `Tests 59 passed (59)`（本单开始时同一命令是 `6 failed | 53 passed (59)`）
- `npx tsc --noEmit -p tsconfig.json` → 退出码 0、输出 0 行（`grep cronUtils`/`grep metricValueIntegrity` 均 0 命中）

**三条对照，防止「假绿」**
1. 负对照 A：把 metric 里的期望码位从 U+202F 改成 U+202E（`tmp` 副本，非交付文件）→ 该用例真的变红 `expected '5\u202f289Mo' to contain '\u202e'`，说明这条断言是活的、注入没被静默回落成英文。
2. 负对照 B：把 cron 里孟加拉数字期望的末位从 `\u09e6` 改成 `\u09e7` → 同样变红 `expected '১২:০০ AM · ৩০ ফেব' to contain '৩১'`，顺带证明格式化器给的就是孟加拉数字。
3. 泄漏对照：在注入用例之后追加一条 `expect(i18next.resolvedLanguage).toBe('en')` → 绿，说明共享 `afterEach` 的 `changeLanguage('en')` 会把这个字段复位，不污染后面的用例。
   两个 `tmp-p224-*.test.ts` 对照文件**已删除**，没有进 `git add`，跑完 `ls` 确认为 0 个匹配。

**性质变化（任务书要求写明）**：换到 zh-CN 之后，「字段顺序与缩写由格式化器给」仍被验，但德语那种「日在前 + 缩写带点」（`30. Feb.`）的拼法**不再有人验**；中文验的是「裸数字 + 月 … 日」。同理「24 小时制」这条从 de 挪到 zh-CN，性质不变。**没有**把删掉的 10 个语言文件加回来：`ls src/i18n/locales/` 仍只有 `en.json` / `en.manual.json` / `en-XA.json` / `zh-CN.json`。
