# 任务书里「de 的 du 必须大写」是反的：语种红线要以仓里 `style/<loc>.md` 为准

ACP-2213 补 `apps.aiStudio` 的 de 界面翻译（42 键）。派活说明的「各语种的坑（零容忍门禁项）」
第一条写：

> **de**：`du/Dir/deine` 首字母必须大写（批准句都这么写）

我照它写就是把整批写成大写。但一核对，仓里三处证据全指相反方向。

## 现象

派活说明把「大写」列为**违反就是返工**的红线，还标了「零容忍门禁项，来自仓里
`src/i18n/style/<语言>Style.test.ts`」。听起来像是有一条 CI 门会因为我写小写而判红。

## 根因

那段「各语种的坑」是**人工把上一批的散文抄过来的**，抄串了语种——ru 那条才是
「вы/Вам 首字母不许大写」，方向刚好相反，de 被套上了 ru 的规矩。（后来负责人按仓里
真实的门逐条重写这一节时，明确注明「先前这里写『必须大写』是反的，作废」。）

仓里 de 的真实规范三条都对不上那条红线：

1. `website/src/i18n/style/de.md` §4 原文：「**Lowercase** `du` in UI text — the
   capitalized `Du` is letter-writing convention, not software convention」
2. 派活说明自己附的 12 条已批准例句就是小写：
   `appChatLaunch.cancelled`: `Senden abgebrochen, weil du die Sitzung gewechselt hast.`
3. `deStyle.test.ts` 里**根本没有 du 大小写这条断言**。它只闸两件事，且都是 baselined
   （全仓 ≤ 12）：`Sie + (können|müssen|haben|sind|möchten|sollten|werden)`，
   以及外来词复合不加空格（`Slack Integr` / `GitHub Konto` / `API Schlüssel` / `MCP Server`）

关键是**这条红线即使错了，门禁也不会报**：`i18n-translate.mjs verify` 与 `deStyle.test.ts`
都不看 du 大小写。照任务书写大写会**绿着合进目录**，之后只能靠母语者人工发现——
「门是绿的」在这里给不了任何信息，因为门根本没在看这件事。

顺手量化了已上线 `website/src/i18n/locales/de.json`（15242 键，2026-10-10 实测）：

```
grep -o "\bdich\b"      → 67      grep -o "\bDich\b"        → 0
grep -o "\bdeine[mnrs]*\b" → 250  grep -o "\bDeine[mnrs]*\b" → 68（另有 Sie 表「他们」的正常用例）
```

主流是小写，`Dich` 大写 0 次。仓里那 68 处 `Deine*` 是另一码事：多数在
`settings.securityPanel` 一类带 `Sie`（正式体）的旧文案里，而 `deStyle.test.ts` 给正式体留了
`≤ 12` 的基线额度——不是「de 该大写」的证据。

## 修法

按**仓里**写（全篇小写 `du` / `deine` / `dich`），42 键交付；`verify` 报
`OK: de is ready to merge.`，与仓里规范和批准例句一致。派活说明那句已作废。

## 怎么避免

- **语种红线以仓里 `website/src/i18n/style/<loc>.md`（规范正文）+ `style/<loc>Style.test.ts`
  （真实闸门）为准，任务书/派活说明里的散文红线与之冲突时以仓里为准。** 派活说明是人工汇总，
  会串语种；仓里这两处一个定规范一个定判据，且合入时有 review。
- 判某写法对不对，**别只读规范文字，要 `grep -o` 数已上线目录的实际频次**（就是上面那四条计数）。
  规范可能被违反（存量有 68 处大写），但 0 对 67 这种量级差足以定方向。
- **别把「门禁绿」当成「符合规范」。** 风格指南写了但没有对应断言的条目（de 的 du 大小写就是）
  永远不会因为违反而红。这类只能自己守住，或写进自造自检脚本——我的做法是在自校验 python 里
  额外加一条 `\b(Du|Dich|Dein|Deine|Dir|Ihr|Sie)\b` 命中即 NOTE，只报不判红。
- 冲突要**上报，不要静默二选一**。回报里单列一段，把两边原文、频次计数、测试文件名一起给，
  并注明「一句就能翻转」，让派活的人决定是改译文还是改任务书。这次两边都收到了：
  负责人既保留了小写译文，也在重写任务书时把这条标注作废。
