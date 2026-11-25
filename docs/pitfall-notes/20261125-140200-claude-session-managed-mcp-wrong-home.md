# Claude 会话的 kirocrew 工具连错家（internal_auth_mismatch）

## 现象

线上主网关（`KIROCREW_HOME=/opt/kirocrew/home/latest`，端口 5482）上，Claude 后端的会话调
`kirocrew-core`、`kirocrew-dashboard`、`kirocrew-work` 写看板、记台账，每次都被拒：

```
internal_auth_mismatch
```

kiro-cli 原生后端的会话正常。要翻网关日志才知道原因，会话自己说不清。

## 根因

1. `~/.kiro/agents/kirocrew*.json` 是每个系统用户一份，所有网关实例共用。里面每个托管工具
   条目的 `env.KIROCREW_HOME` 钉的是**写它的那个实例**的家（10-22 的开发实例
   `.kirocrew-dev`）。
2. 主网关以非默认家启动，发现现有文件钉的是别的家，**拒绝改写**，沿用旧文件
   （`gateway.log` 第一行 `Refusing to rewrite the shared agent home`）。这个守卫是对的：两个
   实例共用一份文件，谁后写谁赢，另一个就坏。
3. Claude / Codex 后端走 `acp/session_mcp.py` 的 `session_mcp_servers`，把条目**原样**下发给
   工具进程（只对 `kirocrew-core`/`kirocrew-cron` 从托管来源重新生成）。于是工具进程读开发
   家的密钥，端口却是继承来的 5482，拿错密钥敲主网关。
4. kiro-cli 原生后端不同：运行时给它的每个托管条目都带一份会话级 env，最后用托管来源的
   `_managed_mcp_env()` 重新钉过家（`_managed_element_env`），所以一直没事。

## 修法

按会话重钉，不碰共用文件：

- 新增 `acp/session_mcp_repin.py`：`repinned_managed_entry(name, entry)`。条目名在托管清单
  `agent.crew_owned_mcp_servers()` 里、且声明了 stdio 命令的，把 `KIROCREW_HOME` 换成当前
  网关的家（默认家则删掉这一项），有证据的端口写成 `KIROCREW_PORT`。用户手写的条目一字不改。
- `session_mcp_servers` 在翻译每个条目前先过它。Claude、Codex 等所有「数组后端」共用这一处。
- `mcp_core_parts/gateway.py`：鉴权被拒的错误信息末尾补「读的是哪个家、敲的哪个端口」，
  不含密钥。

为什么不放开 `runtime_session_setup.py` 里 `_unpooled_control_planes` 的 kiro 条件：那个分支
做的是给共享进程补**会话身份条目**，不是重钉；而且 Claude 的镜像路径（`claude_code.py` →
`session_mcp_projection`）根本不经过它。重钉放在两条路径都走的 `session_mcp_servers` 才管用。

## 怎么避免

- 共用目录里的条目不能当成「当前实例的事实」：凡是读 `~/.kiro/agents` 下条目去起进程的地方，
  托管条目都要按当前网关重新钉家。
- 起第二个实例前，想清楚它的家不同；出 `internal_auth_mismatch` 先看错误信息里的家和端口。
- 重钉只在会话启动时发生，已经在跑的会话要重开一次才生效。
