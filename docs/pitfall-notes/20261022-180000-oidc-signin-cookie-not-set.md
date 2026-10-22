# IAM 登录回来了，但没登上（没写登录 cookie）

- 症状：IAM 跳回、拿到 Crew 的 `?token=`，页面仍然「会话已过期」，`/api/auth/me` 403。
- 根因 1：开发模式下页面由 Vite 提供，Vite 的 `tokenProxyPlugin` 只处理根路径 `/?token=`，`/chat?token=` 不会去后端换 cookie。
- 根因 2：换 cookie 的是 token_auth 中间件，它在 handler「返回」的响应上 `set_cookie`；handler 用 `raise web.HTTPFound(...)` 时中间件拿不到响应对象，cookie 就没写。
- 修法：回调后统一跳到后端路由 `/api/auth/oidc/finish?token=...&return=...`（不在免检名单里，走正常令牌检查写 cookie），且该 handler `return` 跳转而不是 `raise`。
- 另：IAM 回跳会自己再拼一个 `state=` 参数，所以我们的一次性参数改名 `crew_state`，避免撞名。
- 另：容器里没有 PyJWT（宿主 venv 有），验签直接用 `cryptography`；`KIROCREW_OWNER_ID` 是 Slack 主人，且被 entrypoint 挪出环境变量，IAM 主人用 `KIROCREW_OIDC_OWNER`。
- 另：Vite 重启后浏览器缓存可能导致「页面加载失败」，用 CDP `Network.setCacheDisabled` 后再刷新即可。
