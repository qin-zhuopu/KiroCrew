# 每人一个 Kiro Crew 开发容器：起容器、操作页面、验收（复用，别再手写 CDP 脚本）

容器是**开发模式**（源码挂载 + Vite），名字 `kirocrew-<工号>`，网址 `https://aidlc-<工号>.gb10.jereh-pe.cn/`。
坑和根因见 `docs/pitfall-notes/20261023-083000-per-user-dev-containers.md`、`20261023-103000-stale-smoke-chat-missing-project-dir.md`。

## 命令（都在仓库根目录跑）

| 要做的事 | 命令 |
|---|---|
| 给某个工号起一个全新容器（新数据盘、默认设置、aidlc、jc 开发版、语言规则） | `docker/dev-user-container.sh <工号>` |
| 彻底重来（**会删该用户全部数据**，先问用户） | `docker rm -f kirocrew-<工号> && docker volume rm kirocrew-<工号>-home && docker/dev-user-container.sh <工号>` |
| 页面验收（CDP 真浏览器，约 2~4 分钟） | `docker/dev-smoke-cdp.py <工号> [--cdp 9241]` |
| 改了后端 | `docker restart kirocrew-<工号>`（等 ~50 秒）；改了 env 文件要重建容器，不是 restart |
| 拿一个登录链接（1 小时） | `docker exec kirocrew-<工号> kirocrew token --ttl 1h` |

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
- 网址 `https://aicoding-<工号>.gb10.jereh-pe.cn/`，容器 `kirocrew-prod-<工号>`，数据盘 `kirocrew-prod-<工号>-home`；打包好的程序，不挂源码、无 Vite。
- 出镜像（在干净的 worktree 里，别用主工作区，那里有别人没提交的 docker 改动）：
  `git worktree add --detach ../KiroCrew-wt-prod <commit>`（已存在就 `git checkout --detach <commit>`）→
  `website/node_modules` 软链主仓 → `cd website && npx vite build` → `cp -r website/dist src/kiro_crew/static/dist` →
  `../KiroCrew/.venv/bin/python -m build --wheel --no-isolation` → 拷 `dist/kirocli-bin/arm64`、`dist/node-cache`、`dist/aidlc-cache` →
  `docker build -f docker/Dockerfile.localdev -t kirocrew:prod-<sha> .`
- 起容器：`docker/prod-user-container.sh <工号> kirocrew:prod-<sha>`；验收：`docker/dev-smoke-cdp.py <工号> --prefix aicoding --container kirocrew-prod-<工号>`。
- 升级：出新镜像后 `docker rm -f kirocrew-prod-<工号>` 再跑起容器脚本（**不删数据盘**，数据保留）。
- 镜像分层：底层 `docker/Dockerfile.base`（apt、Node、Playwright+Chromium，全本地缓存，`docker/build-dev-base.sh` 推送）→ `docker/Dockerfile.localdev`（kiro-cli、wheel、jc@dev 与 aidlc 每次装最新）。详见 `docs/pitfall-notes/20261023-203000-prod-images-and-user-containers.md`。
