# 每人一个 Kiro Crew 开发容器：起容器、操作页面、验收（复用，别再手写 CDP 脚本）

容器是**开发模式**（源码挂载 + Vite），**只有按工号分的用户容器**：名字 `aicoding-dev-<工号>`，网址 `https://aicoding-dev-<工号>.gb10.jereh-pe.cn/`，数据盘 `kirocrew-<工号>-home`（沿用旧名，改名会丢数据）。
> 命名规范（2026-10-26 起，容器名=域名前缀，一律 `aicoding-`）：开发 = `aicoding-dev-<工号>`；生产 = `aicoding-<工号>`（不带 dev/prod）；入口服务域名 = `aicoding.gb10.jereh-pe.cn`（无工号）。数据盘沿用旧名（开发 `kirocrew-<工号>-home`、生产 `kirocrew-prod-<工号>-home`）以免丢数据。早于此建的容器可能仍叫 `kirocrew-dev-<工号>` / `kirocrew-prod-<工号>`。
不再建共用的开发容器（旧的 kirocrew-dev、kirocrew-src-* 已于 2026-10-26 删除）。
坑和根因见 `docs/pitfall-notes/20261023-083000-per-user-dev-containers.md`、`20261023-103000-stale-smoke-chat-missing-project-dir.md`。

## 命令（都在仓库根目录跑）

| 要做的事 | 命令 |
|---|---|
| 给某个工号起一个全新容器（新数据盘、默认设置、aidlc、jc 开发版、语言规则） | `docker/dev-user-container.sh <工号>` |
| 彻底重来（**会删该用户全部数据**，先问用户） | `docker rm -f aicoding-dev-<工号> && docker volume rm kirocrew-<工号>-home && docker/dev-user-container.sh <工号>` |
| 页面验收（CDP 真浏览器，约 2~4 分钟） | `docker/dev-smoke-cdp.py <工号> [--cdp 9241]` |
| 改了后端 | `docker restart aicoding-dev-<工号>`（等 ~50 秒，再跑 `docker/refresh-user-aidlc.sh aicoding-dev-<工号>`）；改了 env 文件要重建容器，不是 restart |
| 拿一个登录链接（1 小时） | `docker exec aicoding-dev-<工号> kirocrew token --ttl 1h` |

`dev-smoke-cdp.py` 逐项打印 PASS/FAIL：落在 AI Studio、无引导弹窗、顶栏只剩全局菜单；左栏收起；IAM 可用；
英文提问也用中文回答；新建项目建好 `~/workspaces/<名>` 且装好 aidlc；项目里 aidlc 用中文回复且 hooks 在跑；
再点项目回到最近会话；清理；最后检查没有会话指着已删目录。

## 自己写页面操作时，复用里面的 `Tab` 类

```python
import importlib.util
spec = importlib.util.spec_from_file_location("smoke", "docker/dev-smoke-cdp.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
tab = m.Tab(9241)                 # 在 CDP 9241 的浏览器里新开一个标签页（缓存已关）
tab.goto(url); tab.wait("<js 条件>", 60); tab.js("<js 表达式，可 await>"); tab.send_chat("文字"); tab.close()
m.REPLIES                         # 页面上已完成的助手回复数（js 表达式）
```

## 纪律
- 只跑和改动相关的检查；**不跑全量测试**（前端 `vitest run <文件>`，后端 `pytest <文件>`）。
- 测试自己开的会话、文件夹、目录要自己清；删目录前先删所有指向它的会话。
- 浏览器显示「页面加载失败」先等一下，冷启动的 Vite 要几十秒；CDP 读截图要拷进工作区再读。
- 模型偶尔回 5xx / 初始化超时 90 秒：重跑一次再下结论。

## 生产容器（跑真实流程用，和开发容器互不影响）
- **一键发布优先用脚本**：代码提交推好后，`docker/release-prod.sh [工号...]` 跑完整条链（预检→按需发 jc dev→打镜像→推 Harbor→打 git 标签→重建容器保数据盘→验证），不要手搓。原理与手动分步见 `docker/release-prod.md`。下面是这条链各步的规范，脚本即其可执行化。
- 网址 `https://aicoding-<工号>.gb10.jereh-pe.cn/`，容器 `aicoding-<工号>`，数据盘 `kirocrew-prod-<工号>-home`（沿用旧名，改名会丢数据）；打包好的程序，不挂源码、无 Vite。
- **只从发布分支出镜像**：当前是 `release/v0.9.0`。出镜像前这个分支必须已全部提交（`git status` 为空）并已推到 bitbucket。
  主工作区干净且就在这个分支上时，直接在主工作区打，不用另开 worktree；主工作区有别人没提交的改动时，才另开
  `git worktree add --detach ../KiroCrew-wt-prod-build <commit>` 去打，绝不覆盖别人的改动。
- 出镜像：`cd website && npx vite build` → `rm -rf src/kiro_crew/static/dist && cp -r website/dist src/kiro_crew/static/dist` →
  `.venv/bin/python -m build --wheel --no-isolation`（`dist/` 里只能留一个 wheel）→
  `docker build -f docker/Dockerfile.localdev --build-arg KIROCREW_VERSION=<版本> --build-arg VCS_REF=<完整sha> -t <镜像名> .`

### 版本号与镜像名（统一规范）
- 版本号 `v0.9.<N>`：N 取 Harbor 上 `base/kirocrew` 已有的最大号 +1（查 Harbor API，别凭记忆）。
- 一次出镜像打 **三个** Harbor 名，指向同一个镜像：`harbor.jereh.cn/base/kirocrew:v0.9.<N>`、`:v0.9.<N>-arm64`、`:v0.9.<N>-<短sha>`。
- 同一个提交再打一个 git 标签 `v0.9.<N>`，推到 bitbucket。这样镜像名、git 标签、镜像里的 `org.opencontainers.image.revision` 三处对得上。
- 推完用 Harbor API 核对三个名都在：`GET /api/v2.0/projects/base/repositories/kirocrew/artifacts?with_tag=true`（凭据在 `~/.docker/config.json`）。
- **生产容器一律用 Harbor 上的 `v0.9.<N>` 名起**，不用本地临时名（`kirocrew:prod-<sha>` 这类不再用）。看容器跑的哪个版本：`docker inspect aicoding-<工号> --format '{{.Config.Image}}'`。
- 起容器：`docker/prod-user-container.sh <工号> harbor.jereh.cn/base/kirocrew:v0.9.<N>`；验收：`docker/dev-smoke-cdp.py <工号> --prefix aicoding --container aicoding-<工号>`。
- 升级：出新镜像后 `docker rm -f aicoding-<工号>` 再跑起容器脚本（**不删数据盘**，数据保留）。
- **aidlc 或镜像升级后，每个容器都要刷新**：`docker/refresh-user-aidlc.sh <容器名>`（起容器脚本已自动调用；开发容器重启后手动跑）。
  数据盘上有两样东西不跟镜像走：开发容器 `~/.local` 里的 aidlc 和 jc（重装到最新），以及每个项目里建项目时放进去的 aidlc 文件
  （`aidlc config --yes` 刷新，只增改框架文件，不删东西）。用户自己改过的框架文件会报 `config conflict`，脚本不强改，列出来交给用户决定。
- 镜像分层：底层 `docker/Dockerfile.base`（apt、Node、Playwright+Chromium，全本地缓存，`docker/build-dev-base.sh` 推送）→ `docker/Dockerfile.localdev`（kiro-cli、wheel、jc@dev 与 aidlc 每次装最新）。详见 `docs/pitfall-notes/20261023-203000-prod-images-and-user-containers.md`。
