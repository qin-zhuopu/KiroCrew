# 计划：AI Studio 进左侧导航 + 冒烟测试不再留下坏会话（2026-10-23）

根因见 `docs/pitfall-notes/20261023-103000-stale-smoke-chat-missing-project-dir.md`。

## 1. 左侧导航加「AI Studio」入口
- 位置：`website/src/surfaces/builtins.tsx`，在「会话」(`navId: 'chat'`) 前注册一个内置入口：
  `navId: 'studio'`、`route: '/studio'`、`labelKey: 'nav.studio'`、图标用 lucide 的 `LayoutGrid`、`group: 'Main'`。
- 文案：`nav.studio` 加进 `en.manual.json`（"AI Studio"）和 `zh-CN.json`（"AI Studio"），再重新生成伪语言。
- 首页 `/` 和 `/studio` 都是 Studio 页面；导航高亮：路径是 `/` 或 `/studio` 时都点亮这一项。
- 验证：`tsc`；相关前端测试；浏览器里左侧能看到并点到 Studio。

## 2. 现场清理（14409）
- 删会话 `chat-11-1792721224`；`recent_projects.json` 去掉所有 `smoke-*`。
- 验证：`/api/chat/slots` 里所有项目目录都存在。

## 3. 冒烟测试 `docker/dev-smoke-cdp.py`
- 读 `sid` 一律等它非空。
- 清理：按项目目录前缀 `~/workspaces/<smoke名>` 从 `/api/chat/slots` 找全部会话并删除 → 删文件夹记录 → 删目录 →
  在容器里把该目录从 `recent_projects.json` 摘掉。
- 新增最后一步「8 没有指向已删目录的会话」：列出所有会话，项目目录非空的都必须存在。
- 验证：14409、0048 各跑一遍，第 8 步通过；跑完再手动核一次 `/api/chat/slots`。

## 4. 收尾
- 存档并上传；只 stage 本次文件（工作区里别人的 `docker/Dockerfile.base` 等不动）。
