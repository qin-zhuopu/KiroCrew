# 「未找到 /home/kirocrew/workspaces/smoke-…——下方列表仍显示 /home/kirocrew/」

## 现象
在 https://aidlc-14409.gb10.jereh-pe.cn/ 里打开某个会话（或它的项目选择器），弹出：
`未找到 /home/kirocrew/workspaces/smoke-1792720852——下方列表仍显示 /home/kirocrew/。请检查路径，或从列表中选择一个文件夹。`

## 根因（已用事实源核对）
1. **一个测试会话被落下了。** `GET /api/chat/slots` 里还有 `chat-11-1792721224`，项目目录是 `~/workspaces/smoke-1792720852`，而这个目录已被冒烟测试删掉。
   这是 `docker/dev-smoke-cdp.py` 那一轮的 bug：从 Studio 点开项目后，URL 里的 `sid` 还没出现就去读，记下了空字符串，
   所以清理时没删到这个会话，却照样删掉了目录。项目选择器以会话的项目目录为起点打开，目录不存在就报这句。
2. **最近项目里也留着已删的目录。** `~/.kiro/crew/recent_projects.json` 里记着 5 个 `smoke-*`。这个不会弹错：
   `GET /api/recent-projects` 读的时候会把不存在的目录过滤掉。只是文件里留着垃圾。
3. **产品本身没问题。** 新建文件夹会先建好 `~/workspaces/<名称>` 再存记录（`chat_folders.py`）；删文件夹、改名都不动目录。
   这回是测试替用户删了目录，留下一个还指着它的会话。

## 解决
- 现场：删掉 `chat-11-1792721224`，从 `recent_projects.json` 里清掉 `smoke-*`。
- 测试：清理不再靠「记下的 sid」，改成按「项目目录在这个测试目录下」去查**所有**会话，逐个删掉，删完再删文件夹记录和目录，
  并把这个目录从 `recent_projects.json` 里摘掉。读 `sid` 时一定要等它真正出现。
- 原则：测试要删自己建的目录，必须先删掉所有还指着它的会话；
  宁可多留一个空目录，也不能留一个指着已删目录的会话。

## 怎么避免
测试做完，用事实源复核：`/api/chat/slots` 里不能有项目目录不存在的会话（冒烟最后一步就做这个检查）。
