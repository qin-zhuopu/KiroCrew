# 每人一个开发容器：踩过的坑（2026-10-22 ~ 10-23）

起容器：`docker/dev-user-container.sh <工号>`；验收：`docker/dev-smoke-cdp.py <工号>`（CDP 真浏览器 7 项）。
容器是**开发模式**（源码挂载 + Vite），不是正式版：前端改了立即生效，后端改了要重启容器，冷启动要几十秒。

## 1. 「This page could not finish loading / Could not load /src/main.tsx」，curl 却 200
- 根因：`public/sw.js` 的兜底分支「先网络、失败回缓存」也接管了 Vite 开发文件（`/src/`、`/@fs/`、`/@vite/`…）。容器刚起、Vite 还在预打包时某个文件一次请求失败，sw 就回 `Response.error()`（浏览器里是 `net::ERR_FAILED`），整个模块图失败，首页的启动失败面板弹出。旧 sw 还会让「刷新」一直失败。
- 修法：sw 跳过 Vite 开发路径；首页启动失败面板先自动「清缓存再重试」一次（每个标签页 60 秒内最多一次），第二次还失败才露面板。
- 排查口诀：浏览器 `ERR_FAILED` + curl 200 → 先怀疑 service worker；用 CDP `Network.loadingFailed` 拿到失败的那个 URL。

## 2. 新容器里 agent 命令全被拒（SandboxUnavailableError）
- 根因：镜像 entrypoint 只在 `config.json` **不存在**时写首启沙箱设置；我们的首启默认值先 `kirocrew config set` 建了文件，它就跳过了。
- 修法：`dev-container-start.sh` 的首启块里自己带上 `agent.sandbox=auto` + `agent.sandbox_allow_unsandboxed_exec=true`（有 `KIROCREW_ALLOW_UNSANDBOXED=1` 时）。
- 避免：往 `config.json` 写东西的任何「首启」逻辑，都要看看谁还在用「文件不存在」当首启信号。

## 3. 两个容器共用一份源码，页面互相坏
- 根因：两个 Vite 共用 `website/node_modules/.vite` 预打包缓存，互相覆盖。放到 `~/.cache` 也不行：Vite 只服务项目目录下的文件，`/@fs/home/...` 会失败。
- 修法：`vite.config.ts` 读 `KIROCREW_VITE_CACHE_DIR`；每个容器用 `node_modules/.vite-<工号>`。

## 4. 默认设置放哪
- 能用 env 的（代理、端口、域名、IAM、aidlc hooks 开关）→ env 文件；`config.json` 在用户数据盘里，镜像管不到、env 也改不了 → `dev-container-start.sh` 首启块写一次并留记号 `.dev-defaults-applied`，用户之后在设置里改了不会被改回。
- 首启全跳过的键：`telemetry.beacon_enabled=false`、`dashboard.privacy_acked`、`import_onboarded`、`onboarded`、`crewmates_onboarded`=true；另有 `dashboard.tips_enabled=false`、YOLO、`agent.acp_backend`/`member_acp_backend=kas`。

## 5. 认工号
- `KIROCREW_OWNER_ID` 是 **Slack** 主人，而且 entrypoint 会把它从环境变量挪进 `.env`，程序读不到 → IAM 主人用 `KIROCREW_OIDC_OWNER`；不填就从域名 `-<数字>.` 取，且域名必须在 `KIROCREW_CORS_ORIGINS` 里（Host 头可伪造）。
- 域名 `kirocrew-dev-<工号>.gb10.jereh-pe.cn` 也匹配 web-gateways 的 `-<数字>.` 正则，但容器显式 `VIRTUAL_HOST` 优先，不冲突。（2026-10-24 起容器名与域名前缀统一为 `kirocrew-dev-<工号>`，一一对应；早于此建的容器可能仍叫 `kirocrew-<工号>` / 域名 `aidlc-<工号>`。）

## 6. 容器里的全局命令
- aidlc 装在用户数据盘 `~/.local/bin`（重建容器还在），另在 `/usr/local/bin` 放链接；jc 开发版 = 宿主 `~/repo/jc/jereh-cli` 只读挂载、从源码跑，**不挂** `~/.jereh-cli`（那里有宿主凭据），容器里 jc 要自己重新登录。
- 改了 env 文件必须**重建**容器（`docker restart` 不重读 `--env-file`）；数据盘保留。

## 7. 验证习惯
- CDP 页面卡在「加载失败」先 `Network.setCacheDisabled` 再刷新；读截图要拷到工作区内再读（`/tmp` 下读不到）。
- 冒烟会在新容器里留下一条「PONG」测试会话，交给用户前要说一声或删掉。
