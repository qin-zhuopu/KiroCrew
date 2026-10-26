# 设计：KIRO_API_KEY 在容器重建时保留用户值

> 对应需求：`docs/prd/kiro-api-key-persist-on-rebuild.zh.md`。改动只在 `docker/entrypoint.sh` 的凭据同步循环，外加一个 shell 单测。

## 1. 架构裁决

- **改在哪一层？** 只改 `entrypoint.sh` 的凭据同步循环。这是环境变量→`.env` 覆盖发生的唯一地点，也是"用户值 vs 注入初值"冲突的唯一现场。部署脚本/launcher 不改（初始 key 来源链路按用户要求保留）。
- **为什么不在部署脚本去掉公共 key？** 用户明确要求初始 key 仍从 launcher 的 env 文件来，所以环境变量里带公共初值是预期的；真正要修的是"启动时不该用它覆盖用户已存的值"。改 entrypoint 的覆盖语义即根治，且不动来源链路。
- **keep-if-present 只对 `KIRO_API_KEY`**：循环对所有 `CRED_KEYS` 统一处理；给 `KIRO_API_KEY` 加一个特例分支，其余键保持原逻辑。特例判据是"键名等于 `KIRO_API_KEY`"，一处 `if`，不引入表驱动（只一个键，表是过度设计）。
- **擦除不可省**：即使保留 `.env` 的用户值、不写入环境变量的值，也**必须** `unset` 环境变量——否则初始 key 残留在网关 `/proc/<pid>/environ`，破坏 entrypoint 第 1 条的安全目的。所以"保留"分支的动作是：不改 `.env` 的那行 + 仍 `unset`，并打一条说明日志。

## 2. 领域规则（同步循环对一个键的决策）

对循环里的每个 `KEY`（其环境变量值 `VAL` 非空时才进入处理）：

```
若 KEY == KIRO_API_KEY 且 .env 已有非空 KIRO_API_KEY：
    保留 .env 原行（不写 VAL）；unset KEY；日志："kept existing … (not overwritten)"
否则（其余键，或 .env 无此键/值为空）：
    原逻辑：grep -v 去掉旧行 → 追加 KEY=VAL → mv 覆盖；unset KEY；日志："Stored …"
```

- "`.env` 已有非空 `KIRO_API_KEY`"的判定：从 `.env` 取 `^KIRO_API_KEY=` 行、去掉键名和等号后**去空白判空**。空值（`KIRO_API_KEY=`）视为缺失，走写入分支（AC4）。
- grep 读 `.env` 的 I/O 失败处置（exit ≥2）与现有一致，保留在写入分支里；保留分支只在"确实读到非空值"时才触发，天然不受 I/O 失败影响。

## 3. 实现（entrypoint.sh 同步循环）

在循环体 `if [ -n "$VAL" ]; then` 之后、现有 `.env` 重写逻辑之前，插入 `KIRO_API_KEY` 的保留分支：

```sh
# KIRO_API_KEY is the one credential a user can change in the dashboard (it is
# written to the data-home .env by the account route). That user value lives on
# the persisted data volume and MUST survive a container rebuild, so it wins over
# the initial value injected via the environment: if .env already holds a
# non-empty KIRO_API_KEY, keep it and do NOT overwrite with $VAL. Still unset the
# env var — leaving it in the gateway's /proc/<pid>/environ would defeat the
# scrub this loop exists for. An empty .env value counts as absent, so a first
# run still seeds the injected key. Only this one key behaves this way; every
# other credential keeps env-overrides-.env (last-write-wins on restart).
if [ "$KEY" = "KIRO_API_KEY" ] && [ -f "$ENV_FILE" ]; then
    EXISTING=$(grep "^KIRO_API_KEY=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2- || true)
    # Trim surrounding whitespace to decide "present & non-empty".
    EXISTING_TRIMMED=$(printf '%s' "$EXISTING" | tr -d '[:space:]')
    if [ -n "$EXISTING_TRIMMED" ]; then
        unset "$KEY"
        echo "[entrypoint] Kept existing KIRO_API_KEY in $ENV_FILE (dashboard value wins; not overwritten)."
        continue
    fi
fi
```

- 放在 `mkdir -p "$ACTIVE_HOME"` 之后、`TMP=...` 之前即可（只需 `ENV_FILE` 已定义、`VAL` 已判非空）。
- `continue` 跳过本键余下的写入；`unset` 已做（擦除）。
- 其余键和"`.env` 无 key / 空值"的 `KIRO_API_KEY` 自然落到原写入逻辑。

同步更新 entrypoint 顶部第 1 条注释：说明 `KIRO_API_KEY` 是唯一例外——dashboard 可改、数据盘值优先、重建保留；其余键仍 last-write-wins。

## 4. 可测点（shell 单测）

新增 `test/test_entrypoint_kiro_key_persist.sh`（或并入既有 entrypoint 测试，如有），不依赖容器，直接对 `entrypoint.sh` 的同步逻辑做黑盒：构造临时 `ACTIVE_HOME`，用 `KIROCREW_HOME` 指向它，设/不设环境变量，跑 entrypoint 的凭据同步段（或整脚本到网关启动前），断言 `.env` 内容与环境 unset。

| 用例 | 前置 | 期望 |
|---|---|---|
| 保留用户值 | `.env` 有 `KIRO_API_KEY=ksk_USER`，env `KIRO_API_KEY=ksk_INIT` | `.env` 仍 `ksk_USER`；env 无该键 |
| 首次注入 | `.env` 无该键，env `KIRO_API_KEY=ksk_INIT` | `.env` 为 `ksk_INIT`；env 无该键 |
| 空值视为缺失 | `.env` 有 `KIRO_API_KEY=`（空），env 有值 | `.env` 被写入 env 值 |
| 其余键不变 | `.env` 有 `SLACK_BOT_TOKEN=old`，env `SLACK_BOT_TOKEN=new` | `.env` 为 `new`（覆盖） |
| 擦除 | 任一分支 | 启动后 env 无 `KIRO_API_KEY` |

> 若仓库已有 entrypoint 的测试机制（python 子进程跑脚本），沿用它；否则加一个独立 `sh` 测试脚本并在 CI/本地 gate 跑。实现时先查 `test/` 下是否已有 `entrypoint` 相关测试。

## 5. 验证计划

- shell 单测覆盖 §4 五个用例。
- 门禁：shellcheck（若 entrypoint 在 lint 范围）、仓库 gate。
- 实证（容器）：
  1. 在 `aicoding-14409` 页面把 key 改成一个可区分的值（摘要可见）。
  2. 用新镜像重建该容器（数据盘保留）。
  3. 看启动日志出现 "Kept existing KIRO_API_KEY …"，且 `.env` 的 key 摘要 == 用户改的那把，不等于公共初值。
- 对照：`aicoding-0048` 不改，重建后仍为初值，证明互不影响。

## 6. 配套（非本需求、但同批有用）

本轮已给 `inject_kiro_cli_api_key`（`config/loader.py`）加了**启动即打 key 摘要**日志（`ksk_wfW…xllG len=36 sha=…`，不含明文），用于一眼确认某 spawn 用的是哪把 key——正是区分"额度用完"与"key 被覆盖"所需的证据。两者同批交付：entrypoint 修覆盖，日志给可观测。
