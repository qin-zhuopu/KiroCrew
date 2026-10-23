# 生产镜像、入口服务与用户容器：这一轮的经验（2026-10-23）

配套命令见 `.kiro/steering/kirocrew-dev-containers.md`。

## 镜像分层与「什么时候联网」
- 底层 `harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-<arch>[-日期]`（`docker/Dockerfile.base`，`docker/build-dev-base.sh` 构建并推送）：
  apt 包（`docker/apt-packages.txt` + Chromium 要的系统库 `docker/browser-packages.txt`，阿里云源）、Node.js（`dist/node-cache/`）、
  Playwright CLI（`dist/playwright-cache/playwright-cli-<ver>.tgz`）、Chromium / headless shell / ffmpeg（`dist/playwright-cache/builds/...`，构建时本地起 http 服务喂给 `playwright install`）。
  **第三方工具钉版本、本地缓存**；缓存文件从国内源 npmmirror 下（`registry.npmmirror.com/-/binary/chrome-for-testing/<ver>/...`、`cdn.npmmirror.com/binaries/playwright/builds/ffmpeg/...`），不入库。
- 上层 `docker/Dockerfile.localdev`：kiro-cli（`dist/kirocli-bin/`）、Kiro Crew wheel、**自研组件每次装最新**：
  jc = Nexus 上 `@jereh/jereh-cli@dev`（`dev` 比 `latest` 新），aidlc = minio 上的 `install.sh`。
- 生产镜像 tag：`harbor.jereh.cn/base/kirocrew:v0.9.x`（同时 `-arm64`）。出镜像在干净 worktree `../KiroCrew-wt-prod` 里做，主工作区可能有别人没提交的改动。
- 坑：npm 离线缓存按注册表地址存，换地址就 `ENOTCACHED`；离线装 npm 包改成「打包已装好的目录 → 解压 + 链 bin」。
- 坑：`playwright install chromium` 还会下 ffmpeg，缓存里要有。

## 网页终端找不到 aidlc
- 活动面板的终端是 `bash -l`，`/etc/profile` 会重置 PATH，丢掉 `/opt/aidlc/bin`（智能体会话不走登录 shell，所以那边没事）。
- 修法：镜像里 `ln -sf /opt/aidlc/bin/aidlc /usr/local/bin/aidlc`；开发容器同理把 node/npm/jc 链到 `/usr/local/bin`。
- 验证要在**网页终端**里做：终端输入走 WebSocket `/api/ws/terminal/<id>`，输入是**二进制帧**，文本帧只用于 resize/ping。

## Kiro API key 怎么进容器
- 镜像里**没有**任何 key。key 只在宿主的 env 文件里：`~/.kirocrew-docker-dev.env`（600），每个用户容器的 env 文件由脚本从它派生。
- 容器启动时 entrypoint 把 `KIRO_API_KEY` 存进数据盘 `~/.kiro/crew/.env` 并从网关进程环境里去掉。
- 现在用的是会话开头注入的那把 `ksk_wfWY…`；注意 `jc env` 里存的 `KIRO_API_KEY`（`ksk_PTIj…`）是另一把，不是容器在用的。
- 同理：起名用的 LLM key（`KIROCREW_SLUG_LLM_*`）、IAM 凭证都不进代码、不进镜像。

## IAM 凭证
- 不放环境变量（`docker inspect` 能看到）。放 `~/.kiro/crew/iam_id_token`（600）+ 容器里 `jc env set IAM_ID_TOKEN`。
- 每次 IAM 登录都刷新：入口 aicoding.gb10 登录时写进已在跑的容器；用户在自己容器登录时由网关自己写。
- 改了 `auth_oidc` 里起子进程的代码要过 `test_spawn_audit.py`（登记到两张白名单）和 subprocess 编码门禁（`encoding="utf-8"`）。

## 入口服务 aicoding.gb10（`docker/launcher/launcher.py`）
- 跑在宿主 tmux `aicoding-launcher`，监听 `10.244.2.1:5490`，经 web-gateways 的 `conf.d/aicoding.conf` 套域名；机器重启不会自启。
- 能操作 docker：除 `/healthz` 外都要 IAM 登录；容器名/域名只取自核对过的工号。
- 进度日志每 5 秒至少一行，页面每 2 秒刷新。
- **测「新建容器」绝不能拿真实用户的生产容器开刀**（删过 14409 的生产容器，打断了用户会话）；用测试工号如 `99999`，测完删容器、数据盘、env 文件。
- 给 web-gateways 加非通配域名要按原参数重建它，其它站点会断几秒；先看 `*-dev.` / `*-<数字>.` 通配是否已覆盖。

## 升级生产容器
- 只换容器不删数据盘：先把 `iam_id_token` 拷出来，`docker rm -f`，再 `KIROCREW_IAM_ID_TOKEN_FILE=<文件> docker/prod-user-container.sh <工号> <镜像>`。
- 重建会打断正在跑的会话：先问用户。
- 在容器里 `aidlc update` 只是临时的，镜像里的版本才算数；升级后每个项目要 `aidlc config --harness kiro-ide --yes`，
  项目里有被改过的 aidlc 文件时它会拒绝覆盖，要问用户是否 `--force`。

## 其它
- 起名 LLM（`jereh-in-qwen-flash`）一次要 25 秒左右，超时设 90 秒；`asyncio.TimeoutError` 的 `str()` 是空的，日志要打类型名。
- 新建项目后自动发 `/aidlc-<scope> <描述>`：用聊天页自己的 prefill 通道（`PREFILL_STORAGE_KEY` + `autoSend: true`），
  不能用 Redux `pendingInput`——它会落到切换前的旧会话。scope 建完项目后从项目自己的 `aidlc.settings.json` 读。
- `aidlc config` 不接受 `--default-scope`；类型要再跑 `aidlc config flags --project --default-scope <scope> --yes`。
