# 给容器更换 kiro-cli 的 `KIRO_API_KEY`（API Key 轮换）

这份文档讲清楚一件事：在一个正在运行的 KiroCrew 容器（生产或开发）里，怎样把
kiro-cli 用来调用模型的 `KIRO_API_KEY` 换成一个新值，换完之后新 key 怎样才真正
作用到会话上，以及换 key 会不会打断正在跑的会话。

读者对象是运维/部署者。所有机制描述都对应代码里的真实行为，文末给出可复制的命令。

> 适用范围：kiro-cli 后端，以及以 `--auth-method cli` 启动的 KAS relay（这两种进程启动时会拿到
> `KIRO_API_KEY`，见第 3 节）。用 SSO / 社交账号登录的 KAS 身份是另一条独立的认证路径，由
> `/account` 页的 “Kiro 登录” 卡片（`KiroSignInCard`）管理，不在本文范围内。

---

## 1. 机制：`KIRO_API_KEY` 存在哪、谁读、何时读

### 1.1 它存在数据盘的 `.env` 文件里

`KIRO_API_KEY` 是 kiro-cli 子进程自己用来认证模型 API 的凭据。它**不在**网关进程的
环境变量里长期驻留，而是落在数据目录（data home）的 `.env` 文件中：

```
$KIROCREW_HOME/.env         # 未设置 KIROCREW_HOME 时默认 ~/.kiro/crew/.env
```

文件是普通的每行 `KEY=VALUE` 文本，权限 `0600`。对应代码：

- 常量与凭据清单：`src/kiro_crew/config/loader.py` 的 `CRED_KIRO_API_KEY` /
  `CREDENTIAL_KEYS`。
- `.env` 路径：`config/loader.py` 的 `env_path()` = `config_dir() / ".env"`。
- 读取：`read_env_file_credential("KIRO_API_KEY")`（逐行解析，`#` 为注释，同名以
  最后一行为准，文件缺失/编码异常时当作未设置）。

### 1.2 在容器里，是 entrypoint 把它落盘的

在 Docker 部署中，启动时通过环境变量传入的 `KIRO_API_KEY`（以及其它
`CREDENTIAL_KEYS`）会被容器 entrypoint **从进程环境里擦除并写入上面的 `.env`**
（权限 0600），这样它不会长期停留在 `/proc/<pid>/environ` 里。也就是说：

- 容器里真正长期保存 key 的地方，就是数据盘上的 `.env`；
- 重启容器时，entrypoint 会用“当时传入的环境变量”重新落盘一次。

### 1.3 关键点：`.env` 只在**启动子进程的那一刻**被读一次

这是理解“换 key 怎么才生效”的核心。每次 KiroCrew 要为一个会话启动（spawn）一个
kiro-cli 子进程时，会在构造子进程环境的那一步**读一次 `.env`**，把
`KIRO_API_KEY` 拷进即将 fork 的子进程环境里：

- `src/kiro_crew/acp/client.py` 的 `_resolve_spawn_env(env, kiro_api_key=True)`
  → 调 `config/loader.py` 的 `inject_kiro_cli_api_key(env)`：仅当 `env` 里还没有
  这个键时，从 `.env` 读一次补进去。
- 调用点在 `acp/client.py` 的 `_env_before_scrub`（每次 spawn 的“擦除前”阶段跑
  一次）；harness 侧 `acp/harness/kiro.py`、`acp/harness/kas.py` 的
  `apply_spawn_env` 也走同一个注入函数。

一旦子进程起来，**它的环境就固定了**。POSIX 下父进程无法再修改一个已运行子进程的
环境变量，代码里也没有任何“把新 key 热推给在跑进程”的通道。

---

## 2. 换 key 会不会中止活跃会话？要不要等会话 idle？

直接回答你最关心的两个问题：

### 2.1 “换 key”这个动作本身，不碰任何进程

“换 key” = 改写 `.env` 文件里的一行。这一步只是写文件，**不启动、不杀死、不接触
任何会话进程**。所以单纯改 `.env`：

- 不会中止任何会话；
- 但也**不会立刻生效** —— 已经在跑的 kiro-cli 进程仍然用它启动时拿到的旧 key。

### 2.2 让新 key 生效，需要让进程重新 spawn —— 这一步才涉及会话

新 key 只对“**之后新启动**的 kiro-cli 子进程”生效。让进程重新启动有两种办法，对
会话的影响不同：

| 方式 | 影响范围 | 是否打断正在跑的 turn |
|---|---|---|
| **重启网关/容器** | 所有会话一起重来 | 会（正在跑的 turn 被中断，之后冷启动恢复历史对话） |
| **单会话“重置对话”**（`reset-conversation` 接口） | 只影响目标会话 | **不会**——接口对正在跑 turn 的会话返回 409 拒绝，必须等它 idle |

关于“要不要等 idle”：

- **单会话重置**：接口自带保护。如果该会话正有一个 turn 在跑，它会以
  `409 turn_in_flight` **拒绝**，不会打断。也就是说它**要求你等会话 idle** 了才
  能执行，这是设计上就保证的（见 `src/kiro_crew/dashboard/chat_api/slot_lifecycle.py`
  的 `api_chat_slot_reset_conversation`：`has_active_turn()`、`slot.running`、子代理
  在跑等多道 busy 守卫，以及底层 `discard_conversation` 的 `skip_if_busy` 原子
  守卫）。
- **重启整个容器**：没有这种“等 idle”的保护——它会把所有会话一起结束，正在跑的
  turn 会丢失当次输出（事后重开会话时走冷启动，用 `session/load` 回放历史对话，
  对话记录不丢，但那一轮未完成的输出没了）。所以要平滑，应在低峰、或确认没有会话
  正在跑 turn 时再重启。

> 一个坑：会话的**“软复位”并不会重读 `.env`**。热池（warm pool）的
> `new_conversation` 是在**已经在跑的进程**上开一个新 session，不重新 spawn 进程，
> 因此拿不到新 key。只有**真正把 runtime 进程 kill 掉再重起**（整容器重启，或
> `reset-conversation` 这种完整 teardown——它会 shut down provider 并释放 runtime，
> 下一轮才冷启动一个新进程）才会重新注入 key。

---

## 3. 怎么换：页面 / 接口 / 命令

### 方式 0（推荐）：在“状态”页换

顶栏的 **状态**（`/status`）页把换 key 和它影响的会话放在一起：

1. 在 “Kiro CLI API Key” 卡片里粘贴新 key，点保存（写入 `.env`，页面不回显 key）。
2. 保存后，下面的会话表会把**启动时拿到了这个 key 的会话**标成“旧 key”。
3. 对**空闲**的会话点“重置”（或“重置 N 个用旧 key 的空闲会话”）；**忙**的会话按钮是灰的，
   等它空闲再点。重置会结束该会话的进程，下一条消息用新 key 重新启动（模型会忘掉这段对话的
   上下文，聊天记录还在）。
4. 没法在页面上重置的（后台运行时 `Background`、渠道会话）页面会提示，需要**重启容器**。

页面背后的接口（都要登录态）：

| 接口 | 作用 |
|---|---|
| `GET /api/account/kiro-api-key` | 只回 `{"set": true/false}`，从不返回 key 本身 |
| `POST /api/account/kiro-api-key`，body `{"api_key": "..."}` | 写入 `.env`（0600，带跨进程锁，保留其它行）；回 `{"set": true, "takes_effect": "next_spawn"}` |
| `GET /api/sessions/status` | 在跑的会话：`backend`、`pid`、`busy`、`uses_api_key`、`resettable` |
| `POST /api/chat/slots/{slot}/reset-conversation` | 重置单个空闲会话；忙时回 409 |

哪些进程会用到 `KIRO_API_KEY`（`uses_api_key`）：

- **kiro**（kiro-cli 后端）：总是用。
- **kas**：只有当 KiroCrew 自己没有登录身份、relay 以 `--auth-method cli` 启动时才用；
  如果在 `/account` 用 Kiro 登录卡登录过，relay 改从 KiroCrew 的登录身份取 token，**不用**
  这个 key（见 `acp/harness/kas.py` 的 `apply_spawn_env`）。
- **claude** 等其它后端：不用。

下面两种方式适合没有页面可用（或要脚本化）的场景。

### 方式 A：直接改容器内的 `.env`

进容器，把 `.env` 里的 `KIRO_API_KEY` 改成新值，然后让目标会话重新 spawn。

```bash
# 1) 看一眼 data home 的位置（默认 ~/.kiro/crew）
docker exec aicoding-<工号> sh -lc 'echo "${KIROCREW_HOME:-$HOME/.kiro/crew}/.env"'

# 2) 备份旧 .env（出错能回滚）
docker exec aicoding-<工号> sh -lc 'cp "${KIROCREW_HOME:-$HOME/.kiro/crew}/.env" \
  "${KIROCREW_HOME:-$HOME/.kiro/crew}/.env.bak.$(date +%s)"'

# 3) 原子地 upsert KIRO_API_KEY（保留其它行；不要用 echo 追加，会出现重复键）
#    下面用 python 做“有则替换、无则追加”，写回权限 0600。
docker exec -e NEW_KEY='<粘贴新的 key>' aicoding-<工号> python3 - <<'PY'
import os, pathlib, tempfile
home = os.environ.get("KIROCREW_HOME") or os.path.expanduser("~/.kiro/crew")
ep = pathlib.Path(home) / ".env"
new = os.environ["NEW_KEY"]
lines, found = [], False
if ep.exists():
    for ln in ep.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if s and not s.startswith("#") and "=" in s and s.split("=",1)[0].strip() == "KIRO_API_KEY":
            lines.append(f"KIRO_API_KEY={new}"); found = True
        else:
            lines.append(ln)
if not found:
    lines.append(f"KIRO_API_KEY={new}")
fd, tmp = tempfile.mkstemp(dir=str(ep.parent))
os.write(fd, ("\n".join(lines) + "\n").encode("utf-8")); os.close(fd)
os.chmod(tmp, 0o600); os.replace(tmp, ep)
print("wrote", ep)
PY
```

然后让新 key 生效，二选一：

```bash
# 平滑：只对某个会话生效，且不打断正在跑的 turn（忙时会被 409 拒绝，等它 idle 再试）
#   <slot> 是会话 slot 名；接口见方式 B。

# 彻底：重启整个容器，所有会话一起用新 key 重来（会中断正在跑的 turn）
docker restart aicoding-<工号>
```

> 数据盘持久化：`.env` 在挂载的数据盘上（生产 `kirocrew-prod-<工号>-home`，开发
> `kirocrew-<工号>-home`），`docker restart` **不会**丢掉它。只有删除数据盘才会丢。

### 方式 B：用“重置对话”接口让单个会话用上新 key（不打断在跑的会话）

改完 `.env` 后，对目标会话调用这个已有接口，它会对该会话做一次完整 teardown，下一轮
turn 冷启动一个新 kiro-cli 进程、从而读到新 key：

```
POST /api/chat/slots/{slot}/reset-conversation
```

行为（见 `slot_lifecycle.py::api_chat_slot_reset_conversation`）：

- 该会话正有 turn 在跑 → 返回 `409 turn_in_flight`，**不打断**，等 idle 再调；
- 空闲时 → shut down provider、释放共享 runtime，slot 仍在、历史记录仍在；下一条
  消息冷启动新进程（读到新 key）。
- 它会丢弃当前对话的 resume 指针（下一轮不 `session/load` 旧对话）；如果你只想换
  key、不想丢上下文，这不是理想手段——这种情况优先用“重启容器”在低峰期统一换。

> 注意：这个接口的本意是“开一段全新对话”，顺带满足了“冷启动新进程读新 key”。它会
> 清掉模型侧的对话上下文（转录文本仍保留在界面和磁盘）。如果你要的是“换 key 但保留
> 每个会话的上下文”，用重启容器更合适——重启后每个会话冷启动时会 `session/load`
> 回放自己的历史对话。

---

## 4. 换完怎么验证新 key 生效

```bash
# 看 .env 里确实是新值（只比对前几位，别打印整条 key）
docker exec aicoding-<工号> sh -lc \
  'grep -m1 "^KIRO_API_KEY=" "${KIROCREW_HOME:-$HOME/.kiro/crew}/.env" | cut -c1-20'

# 让一个会话发一条消息，看是否能正常得到模型回复（旧 key 失效时会报认证错误）。
```

容器里也可以用 kiro-cli 自己的 `whoami` 身份探针确认（KiroCrew 的
`kiro_prerequisite.py` 会从 `.env` 读 `KIRO_API_KEY` 做这个探针）。

---

## 5. 小结（一页话）

- `KIRO_API_KEY` 存在数据盘 `~/.kiro/crew/.env`，容器里由 entrypoint 落盘。
- 它**只在启动 kiro-cli 子进程那一刻**被读一次，拷进子进程环境。
- 改 `.env` 本身不碰任何会话，也**不会立刻生效**。
- 让新 key 生效 = 让进程重新 spawn：**重启容器**（全体重来、会打断在跑 turn）或
  **对单会话调 `reset-conversation`**（只影响该会话、忙时 409 拒绝、要求等 idle）。
- 软复位（warm pool `new_conversation`）不重读 `.env`，拿不到新 key。
- 推荐在“状态”页（`/status`）换：保存后页面标出用旧 key 的会话，空闲的可就地重置。

## 相关文档

- 传给 MCP 服务器的密钥（加密 vault / `secret://NAME`）：[secrets-env.md](secrets-env.md)
- 运行时与会话进程模型（lease / 共享 runtime / idle-busy / 回收）：
  [../system-specs/modules/runtime-ownership.md](../system-specs/modules/runtime-ownership.md)、
  [../system-specs/modules/session.md](../system-specs/modules/session.md)
