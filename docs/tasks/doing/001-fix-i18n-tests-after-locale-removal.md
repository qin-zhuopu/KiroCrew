# 修前端 i18n 测试失败（删掉 10 种语言后没跟着改）

## 背景
提交 `cdf18123d2` 删掉了 `website/src/i18n/locales/` 下 10 个语言文件：
`bn de es fr hi it ja ko pt ru`。现在只剩 `en.json`、`en.manual.json`、`en-XA.json`、`zh-CN.json`。
很多测试还假设这 10 种语言存在，所以失败。产品决定：**只保留英文 + 简体中文（+ 伪语言 en-XA）**，不要把删掉的语言文件加回来。

## 目标
让下面这条命令全部通过（0 failed）：

```bash
cd website && npx vitest run src/i18n/contextSidecar.test.ts src/i18n/deadKeys.test.ts src/i18n/detect.test.ts src/i18n/duplicateKeys.test.ts src/i18n/dynamicKeys.test.ts src/i18n/format.test.ts src/i18n/gitPanelRefusalCopy.test.ts src/i18n/LanguageProvider.test.tsx src/i18n/lazy.test.ts src/i18n/registerCatalogs.test.ts src/i18n/translateDriver.test.ts src/i18n/t.test.ts src/test/App.test.tsx src/test/i18nAllLanguagesEntry.test.ts
```

2026-10-24 实测：14 个文件失败，23 条用例失败：

- src/i18n/contextSidecar.test.ts > leaves no opaque key without translator context
- src/i18n/deadKeys.test.ts > does not grow / reports the exact count so the baseline can be ratcheted
- src/i18n/detect.test.ts > treats a regional variant of a region-less catalog as CONFIDENT
- src/i18n/duplicateKeys.test.ts > found catalogs to check
- src/i18n/dynamicKeys.test.ts > no i18nT() call assembles its key from parts
- src/i18n/format.test.ts > fmtBytes / fmtCurrency / fmtNumber / fmtPercent / fmtRelative / fmtUnit / fmtWeekday
- src/i18n/gitPanelRefusalCopy.test.ts > scans every shipped catalog
- src/i18n/LanguageProvider.test.tsx > normalizes the ja-JP / ko-KR browser tag ...
- src/i18n/lazy.test.ts（整个文件加载失败）
- src/i18n/registerCatalogs.test.ts（3 条）
- src/i18n/translateDriver.test.ts > leaves 11 translation targets once English is removed
- src/i18n/t.test.ts > answers in the new language after a switch
- src/test/App.test.tsx > fails when a locale catalog outgrows the measured pill budget
- src/test/i18nAllLanguagesEntry.test.ts > has a catalog per authored language to scan for

## 怎么做（按顺序）
1. 一次只修一个测试文件：`cd website && npx vitest run <那个文件>`，看报错。
2. 判断原因：
   - **测试里写死了被删的语言**（如 `ja`、`ko`、`de`、数量 11）→ 改测试：换成 `zh-CN`，或把期望数量改成现在真实的数量。不要加回语言文件。
   - **语言列表在源码里写死**（例如 `website/src/i18n/` 下的语言清单、`translateDriver`、`detect`、`lazy` 里引用了已删文件）→ 改源码，把被删语言从清单里去掉。`lazy.test.ts` 整个加载失败，多半是 import 了不存在的 json，先修这个。
   - **基线数字**（如 deadKeys 的数量基线）→ 按测试提示更新基线文件里的数字。
   - **和语言删除无关的失败**（比如 contextSidecar / dynamicKeys 报的是 `pages.chat.assets.*` 这类新键）→ 这是别的开发线没写完的东西，**不要改**，在任务文件末尾「卡住」里列出来即可，然后继续修别的。
3. 每修好一个文件，再跑一次该文件确认通过。
4. 最后跑「目标」里那条完整命令。

## 测试耗时（重要）
- 修的时候**只跑你正在修的那一个测试文件**：`cd website && npx vitest run <文件>`。
- `App.test.tsx` 很慢，只在修它的时候跑；只想跑那一条可以加 `-t "outgrows the measured pill budget"`。
- 上面那条 14 个文件的完整命令，**只在最后跑一次**。
- 改了源码（不是测试）时，只额外跑直接 import 这个源码文件的测试（`grep -rl "<模块名>" website/src --include='*.test.ts*'` 找），不要跑整个目录。
- 禁止 `npx vitest run` 不带文件、禁止 `npm run test`。

## 规矩（重要）
- 这个工作目录里有**别人没存档的改动**（资产页签相关：`AssetsPanel.tsx`、`aidlc_assets.py`、`ChatPage.tsx`、`SidePanel.tsx`、i18n 的 `en.manual.json`/`zh-CN.json`/`en-XA.json` 等）。
  **存档时只 `git add` 你自己改的文件，一个个写文件名**，禁止 `git add -A` / `git add .` / `git commit -a`。
  如果你要改的文件里本来就有别人的改动（`git diff <文件>` 能看到不是你写的），就**不要改那个文件**，写进「卡住」。
- 不要加回被删的语言文件。不要 `git stash`、`git push`、`--no-verify`。
- 不跑全量测试。

## 验收
```bash
cd website && npx vitest run src/i18n/contextSidecar.test.ts src/i18n/deadKeys.test.ts src/i18n/detect.test.ts src/i18n/duplicateKeys.test.ts src/i18n/dynamicKeys.test.ts src/i18n/format.test.ts src/i18n/gitPanelRefusalCopy.test.ts src/i18n/LanguageProvider.test.tsx src/i18n/lazy.test.ts src/i18n/registerCatalogs.test.ts src/i18n/translateDriver.test.ts src/i18n/t.test.ts src/test/App.test.tsx src/test/i18nAllLanguagesEntry.test.ts
```
0 failed；若有因别人未存档改动导致的失败，必须在「卡住」里逐条列出文件和原因。
提交信息：`test: align i18n tests with the en and zh-CN only catalog set`
