# 需求：容器重建不覆盖用户在页面改过的 KIRO_API_KEY

> 一句话：用户在页面上改了某容器的 `KIRO_API_KEY`（已持久化到数据盘 `.env`），重建容器后**不能**被启动时注入的初始 key 冲回去。改成"数据盘 `.env` 里已有 `KIRO_API_KEY` 就保留用户的，只有缺失时才从环境变量注入初值"。只改 `KIRO_API_KEY` 这一个凭据，其余凭据语义不变。

## 1. 背景与目标

### 背景（病灶，有实据）
- 现象（用户在 `aicoding-14409` 实测）：在页面把该容器的 Kiro API key 改成自己的 key；重建容器后，会话又报 `UsageLimitReachedError`（额度用完）。排查发现 `aicoding-14409` 与 `aicoding-0048` 两个生产容器的 key 摘要完全相同（`ksk_wfW…xllG`，sha8 `d6ce985d`），等于**公共初始 key**，用户改的那把被冲掉了。
- 查清的覆盖链路（两脚本相互覆盖）：
  1. 部署脚本 `docker/prod-user-container.sh` 从公共 `BASE_ENV`（`~/.kirocrew-docker-dev.env`，也是 launcher 服务的 `EnvironmentFile`）读 `KIRO_API_KEY`，拷进每个容器的 `--env-file`。
  2. 容器启动，`docker/entrypoint.sh` 的凭据同步段把**环境变量**里的 `KIRO_API_KEY` 用整行替换写进数据盘 `.env`（`grep -v "^KEY=" | printf KEY=VAL | mv`），覆盖掉 `.env` 原有那行。
  3. 用户页面改 key → 写进数据盘 `.env`（正确、已持久化）。
  4. **重建容器** → 环境变量又带着公共初始 key → entrypoint 又覆盖回 `.env` → 用户改的被冲掉。
- 两个容器 key 相同，也因为它们的初始 key 都来自同一个公共 `BASE_ENV`。

### 关键约束（用户定）
- **初始 key 的来源不变**：新容器（空数据盘）首启时的初始 `KIRO_API_KEY` 仍来自 launcher 服务的配置（其 `EnvironmentFile` = `~/.kirocrew-docker-dev.env`），经 launcher → 部署脚本 → 容器环境变量 → entrypoint 写入 `.env`。这条链路保留。
- **只改 `KIRO_API_KEY` 一个**：其余 18 个凭据（Slack/Discord/Jira token 等）保持现有"env 覆盖 .env、last-write-wins"语义不变，避免破坏"改 env 文件 + 重启"的现有运维习惯。

### 目标
1. 用户在页面改写进数据盘 `.env` 的 `KIRO_API_KEY`，重建容器后**保留**，不被环境变量注入的初始值覆盖。
2. 空数据盘的新容器首启时，`.env` 没有 `KIRO_API_KEY` → 仍从环境变量注入初值（初次有 key 可用）。
3. 不论覆盖与否，环境变量里的 `KIRO_API_KEY` **始终被 unset**，不残留在网关进程的 `/proc/<pid>/environ`（保持原有的凭据擦除安全目的）。

### 非目标
- 不改其余凭据的同步语义。
- 不改 launcher、部署脚本的 key 来源链路（初始 key 仍从那条链来）。
- 不解决"两个容器共用一把初始 key"本身（那是初始值问题；用户改成各自的 key 后本需求保证不被冲掉即可）。

## 2. 通用语言

| 名称 | 定义 |
|---|---|
| 数据盘 `.env` | 容器数据盘上的凭据文件 `<data home>/.env`（`~/.kiro/crew/.env`），持久、跨重建保留。用户在页面改的 key 存这里。 |
| 注入的初始值 | 容器启动时环境变量里带的 `KIRO_API_KEY`，来自 launcher 的 `EnvironmentFile` 经部署脚本传入。 |
| 凭据同步 | entrypoint 启动时把环境变量里的凭据写入数据盘 `.env` 并从环境 unset 的过程。 |
| 保留优先（keep-if-present） | 本需求对 `KIRO_API_KEY` 采用的新语义：`.env` 已有非空值则保留，不被环境变量覆盖。 |

## 3. 功能需求

- FR1：entrypoint 凭据同步时，若数据盘 `.env` 已存在**非空**的 `KIRO_API_KEY=`，则**保留该行**，不用环境变量的值覆盖。
- FR2：若数据盘 `.env` 不存在 `KIRO_API_KEY`（或其值为空），且环境变量带了非空 `KIRO_API_KEY`，则写入作为初值（现有行为）。
- FR3：无论 FR1 保留还是 FR2 写入，环境变量里的 `KIRO_API_KEY` **都要 unset**（擦除，不留在网关 environ）。
- FR4：仅 `KIRO_API_KEY` 走 keep-if-present；其余凭据仍 env 覆盖。
- FR5：读 `.env` 失败（grep I/O 错误）时的处置与现有一致（不破坏 `.env`，告警），不因新逻辑引入破坏风险。

## 4. 验收标准（可观测、可复现）

- AC1：数据盘 `.env` 有 `KIRO_API_KEY=ksk_USERSET`，容器以环境变量 `KIRO_API_KEY=ksk_INITIAL` 启动 → 启动后 `.env` 仍是 `ksk_USERSET`。
- AC2：空数据盘（无 `.env` 或 `.env` 无该键），容器以环境变量 `KIRO_API_KEY=ksk_INITIAL` 启动 → 启动后 `.env` 为 `ksk_INITIAL`。
- AC3：AC1 与 AC2 两种情况下，启动后网关进程环境里都**没有** `KIRO_API_KEY`（已 unset）。
- AC4：`.env` 里 `KIRO_API_KEY=`（空值）+ 环境变量有值 → 视为缺失，写入环境变量的值（不被空值挡住）。
- AC5：其余凭据（如 `SLACK_BOT_TOKEN`）行为不变：环境变量有值则覆盖 `.env`。
- AC6：实证——`aicoding-14409` 改成用户 key 后重建，key 不再变回公共初始值。

## 5. 设计

见 `docs/design/kiro-api-key-persist-on-rebuild.design.zh.md`。
