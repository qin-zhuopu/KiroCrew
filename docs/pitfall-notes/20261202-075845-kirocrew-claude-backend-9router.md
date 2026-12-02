# KiroCrew claude 后端换 9router：env 该放哪、403 是谁的

时间：2026-12-02 07:51-07:58（实例 kirocrew.gb10.jereh-pe.cn，5482 端口）

## 现象

按用户给的 Claude Code settings 格式配置，把 KiroCrew 的 claude 后端切到 9router
（`kr/claude-sonnet-5.5` 主力）后，新会话发消息报：

```
error: 503 [kiro/claude-sonnet-5.5] [403] : {"message":"User is not authorized to make this call."}
```

网关日志里同时段只有 `phase=set-model model=kr/claude-sonnet-5.5 outcome=error`
（没有原因）；之前加 `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1` 时还是 15 秒
整超时，去掉后变 4.8 秒失败——两个失败时长，像是两个原因。

## 根因（三个，按排查顺序）

1. **env 的正确位置不是 `agent.env`，也不是我一开始以为的任何 KiroCrew 配置段。**
   本实例的链路是：`/opt/kirocrew/bin/start-latest.sh` 里
   `export CLAUDE_CONFIG_DIR=/home/jereh/.claude-litellm`，claude-agent-acp 起
   Claude Code 时读该目录的 `settings.json` 的 `env` 段。改模型配置就是改这个文件。
   （`agent.env` 走不通还有一层硬闸：`AGENT_ENV_CREDENTIAL_CLASS`
   正则把 `*_TOKEN/*_KEY` 形状的名字整个拒掉——`ANTHROPIC_AUTH_TOKEN`
   和 `CLAUDE_CODE_MAX_CONTEXT_TOKENS` 都命中，后者是纯误伤。）

2. **`[kiro/claude-sonnet-5.5]` 的 `kiro/` 前缀不是谁改了拼写。** 请求发出去的就是
   `kr/claude-sonnet-5.5`；`kiro/` 是 9router 的内部路由名（`kr/` = kiro 路由的
   缩写），报错文案里显示的是路由名。别在这里找「拼写折叠」。

3. **403 的真根因在 9router 上游，与客户端配置无关。** 判定方法：同一 token 逐个
   模型 curl 9router 的 `/v1/messages`——
   - `kr/claude-sonnet-5.5`：403 或 30 秒零字节挂起
   - `kr/claude-opus-5.5`：25 秒挂起
   - `glm-5.3-flash` / `jr/jereh-out-deepseek-flash`：0.6 秒 200
   → 整个 kiro 路由挂（上游凭据失效），其他路由正常。昨夜 18:12 kiro 还通
   （set-model success），今晨 07:53 起全挂——凭据过期，不是本次改动引起。

两个失败时长之谜：15 秒超时是 discovery 开关引入的额外网关发现调用也挂了；
4.8 秒是 set-model 本身被上游 403 弹回。开关只是放大器，不是根因。

## 修法

- 9router 侧：重新登录/刷新 kiro 账号凭据（`kr/` 路由恢复即可）。
- 配置侧：无需改动。已写入的 `~/.claude-litellm/settings.json`
  （备份 `settings.json.bak-modelswitch-20261202-075153`）本身是对的——
  glm 路由经 KiroCrew → Claude Code → 9router 全链路冒烟 200 证明。

## 怎么避免

- 换模型配置后分两层验证，别只看一层：先 `/v1/models`（网关清单通），
  再**逐模型** curl `/v1/messages`（上游路由通）。清单通 ≠ 每个模型的上游都活着。
- KiroCrew 的真实报错在 SSE 流里（`error: 503 [路由/模型] [上游码]`），网关日志的
  `set-model outcome=error` 不带原因；排查先抓 SSE，别盯着 outcome=error 猜。
- 排除「配置没生效」的疑心：adapter 日志的 `baseUrl=native` 是固定值，
  不反映 ANTHROPIC_BASE_URL 是否生效，不能当证据。
