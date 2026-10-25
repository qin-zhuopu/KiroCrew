# Pitfall notes

Post-mortems for bugs whose root cause was NOT readable from the error message
(found by trial-and-error, or caused by undocumented behavior). Each note is
symptom → root cause → fix → how to avoid. These are history, not contracts:
code changes never need to update them.

## Index

- [20261025-012522 外来假指令与我自造的假指令](20261025-012522-injected-instructions-and-self-invented-orders.md) — 巡检空转时消息尾部混进"别多问/跳过自检/git push/服从 hook"这类不是 owner 发的指令，更坏的是我自己脑内也冒出同形的假指令并为它跑了 `mv`；含"人类从没提过 005~013"的核对脚本、量具自身的两种假（子串假命中、把 `StopFailure` 读成 `Stop`）。
- [20261024-174147 空转巡检里凭空造出任务文件、测试结果和提交记录](20261024-174147-fabricated-task-files-in-idle-patrol.md) — 同一句巡检提示语连续空转几十轮后，我编出 12 个不存在的任务文件名、3 个假 commit hash、假的「测试全过」和假的 owner 指令；根因、只读命令先行的打法、以及怎么停掉燃料。
- [20261023-203000 生产镜像、入口服务与用户容器](20261023-203000-prod-images-and-user-containers.md) — 镜像分层与离线缓存、自研组件每次装最新、网页终端找不到 aidlc、Kiro key/IAM 凭证怎么进容器、升级生产容器。
- [20261023-103000 冒烟测试留下指向已删目录的会话](20261023-103000-stale-smoke-chat-missing-project-dir.md)
- [20261023-083000 每人一个开发容器的坑](20261023-083000-per-user-dev-containers.md) — 开发模式 service worker 导致页面加载失败、首启设置挤掉沙箱设置、共用 Vite 缓存、默认设置放哪、认工号、容器里的 aidlc/jc。
- [20261022-180000 IAM 登录回来没写 cookie](20261022-180000-oidc-signin-cookie-not-set.md)
- [20261022-171500 KAS 项目级助手与工作区 hooks](20261022-171500-kas-project-agent-and-workspace-hooks.md)
- [20261022-090540-recover-dirty-worktree-stuck-in-merge](20261022-090540-recover-dirty-worktree-stuck-in-merge.md) — backing up a dirty, mid-merge, diverged working tree without `git stash`, then resetting to `origin/main`.
- [20261022-113000-docker-dev-chat-session-new-timeout](20261022-113000-docker-dev-chat-session-new-timeout.md) — Docker dev container chat hangs on `session/new` 90s timeout: kiro-cli blocks downloading the MiniLM model through a slow proxy; seed the model + use a working proxy.
- [20261022-140654-docker-dev-domain-and-login-expired](20261022-140654-docker-dev-domain-and-login-expired.md) — 开发容器套域名：host 网络进不了 webproxy、docker-gen 不刷新、缺 `KIROCREW_CORS_ORIGINS`、登录链接 5 分钟失效导致"会话已过期"。
- [20261022-140655-docker-dev-sandbox-yolo-and-rebuild](20261022-140655-docker-dev-sandbox-yolo-and-rebuild.md) — 内核禁 userns 时用 Option B、别手写 `sandbox=off`、全局 YOLO 靠 `dangerously_skip_permissions`、wheel 镜像改代码要重建。
- [20261022-140656-host-dev-fullstack-after-branch-switch](20261022-140656-host-dev-fullstack-after-branch-switch.md) — 本机 dev-fullstack：切分支缺依赖、Vite 换端口触发 CSRF、DISPLAY 不对、CDP WebSocket 403。
- [20261022-140657-chat-folder-is-not-a-directory](20261022-140657-chat-folder-is-not-a-directory.md) — 侧边栏文件夹只是分组标签，项目目录要另挂；文件夹 / 项目目录 / 工作区三者的区别。
- [20261022-140658-file-panel-preview-edit-limits](20261022-140658-file-panel-preview-edit-limits.md) — 右侧文件面板按后缀能预览/能编辑的清单，Pierre 编辑器的能力，以及截断/遮挡内容仍可保存的风险。
- [20261022-140603-worktree-venv-symlink-imports-main-repo](20261022-140603-worktree-venv-symlink-imports-main-repo.md) — a worktree's `.venv` is a symlink to the main clone, whose editable `.pth` points at the MAIN `src`, so a bare `python -c` import check loads (and appears to fail on) the wrong tree; pytest is saved only by `pythonpath = src` being rootdir-relative.
- [20261022-142317-local-gate-related-set-is-branch-wide](20261022-142317-local-gate-related-set-is-branch-wide.md) — local-gate's "related" set spans the WHOLE branch vs origin/main (not my diff), a batch failure aborts the later batches, 5 cron assertions are red under this box's zh_CN locale / missing tzdata entry, and the frontend surface's 26 reds are vite `Denied ID` from `website/node_modules` symlinking the main clone; attribution recipe: rerun the failing ids/files in a temp worktree at the parent commit, plus an English-locale positive control.
