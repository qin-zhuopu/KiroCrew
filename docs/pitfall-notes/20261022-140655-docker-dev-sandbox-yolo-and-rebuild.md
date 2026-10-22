# Docker 开发容器：沙箱姿势、全局 YOLO、改了代码看不到

- 日期：2026-10-22（北京时间）
- 范围：`docker/Dockerfile`（及本地派生的 `docker/Dockerfile.localdev`）打出的镜像

## 现象

1. 在容器里聊天，`session/new` 超时，日志里同时有 `unshare(...) failed with errno 1 (EPERM)`。
   一开始以为是沙箱的问题。
2. 加了 `--security-opt seccomp=kirocrew-seccomp.json --security-opt apparmor=unconfined`（官方 Option A），
   甚至加了 `--privileged`，探针还是 `backend: none`。
3. 手动把 `agent.sandbox` 改成 `"off"` 以后，又多了一个 `kiro_prerequisite_required`（503）。
4. 想默认开启全局 YOLO，网页上找不到开关。
5. 改了仓库里的代码，容器里的网页没有任何变化。

## 根因

1. 本机内核 `kernel.apparmor_restrict_unprivileged_userns=1`（Ubuntu 23.10+ 默认）。
   连 `--privileged` 也会在写 `/proc/self/uid_map` 或 `unshare(CLONE_NEWNS)` 时 EPERM。
   这一步容器参数绕不过去。**聊天超时其实是另一个原因**（见
   [20261022-113000](20261022-113000-docker-dev-chat-session-new-timeout.md)），沙箱只是陪跑。
   把内核开关临时改成 0 后，沙箱已经可用（`backend: namespace`），`session/new` 照样超时，由此证明两者无关。
2. 正确的姿势是官方 Option B：`KIROCREW_ALLOW_UNSANDBOXED=1`。首次启动时 entrypoint 会写
   `sandbox=auto` + `sandbox_allow_unsandboxed_exec=true`。
   手写 `sandbox=off` 会走另一条探测路径，反而把 kiro-cli 判成没准备好。
3. 长期 YOLO 是故意只放在配置文件里的：`agent.dangerously_skip_permissions: true`，重启生效，
   每次启动都会自动重新打开。网页上切审批模式只能临时改，下次重启又回来。
4. 这个镜像装的是**打好的 wheel 安装包**，不是挂载进去的源码。不重新打包，改源码不会生效。

## 修法

- 沙箱：env 文件里放 `KIROCREW_ALLOW_UNSANDBOXED=1`，用**全新数据卷**启动，不要手改 `agent.sandbox`。
  检查：`docker exec <容器> python3 -c "from kiro_crew.sandbox import detect_backend; print(detect_backend())"`。
- YOLO：

  ```bash
  docker exec kirocrew-dev python3 -c "import json,pathlib;p=pathlib.Path.home()/'.kiro/crew/config.json';d=json.load(open(p));d.setdefault('agent',{})['dangerously_skip_permissions']=True;json.dump(d,open(p,'w'),indent=2)"
  docker restart kirocrew-dev
  ```

  网页输入框下方显示「审批模式：YOLO」即生效（启动日志里那句 info 默认不打印，看不到不代表没开）。
- 让改动生效：`env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy make wheel`
  → 重建镜像 → 用同一个数据卷重建容器。

## 下次怎么避免

- 遇到 EPERM 先跑 `detect_backend()`，确认是哪一层的问题，别先去改沙箱配置。
- 判断"是不是沙箱的锅"：用一次可恢复的实验（临时改内核开关，测完立刻改回）来证明，不要靠猜。
- 用户问"现在是不是开发环境"时，要说清楚：wheel 镜像改代码不会热更新。
- YOLO 只对这一个数据卷生效。以后给每个用户开的新容器，要另外写进它们的配置。
