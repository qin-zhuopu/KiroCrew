# Docker 开发容器套域名后，打开提示"会话已过期"/发消息被拒

- 日期：2026-10-22（北京时间）
- 范围：Docker 里的 Kiro Crew 网关 + 本机 nginx-proxy 反代

## 现象

1. 给容器配了 `VIRTUAL_HOST`，域名却打不开（503 / https 握手报 unrecognized name）。
2. 域名能打开了，直接访问 `https://<域名>/` 报"会话已过期"。
3. 早先拿到的登录链接，过一会儿再点也是"会话已过期"。

## 根因

1. **用 `--network=host` 跑的容器进不了 `webproxy` 网络**，nginx-proxy 只发现 `webproxy` 里的容器，
   所以 `VIRTUAL_HOST` 等于没配。另外 nginx-proxy 的 docker-gen 有时收不到容器启动事件，配置不刷新。
2. **网页每个请求都要登录凭据**。没有凭据的首页就是"会话已过期"，这不是坏了。
3. **登录链接只有 5 分钟有效**：`kirocrew token` 打出来的链接里，`exp - iat = 300 秒`。
   打开以后浏览器拿到的会话能用约 20 小时（`session_exp`）。`--ttl` 只管会话时长，不延长链接本身。
4. 换成域名访问后，浏览器的来源（Origin）是 `https://<域名>`。网关默认只信本机来源，
   **不配 `KIROCREW_CORS_ORIGINS` 时，网页能打开，但发消息、改设置会被跨域检查拒掉**。

## 修法

env 文件（`docker run --env-file`）里加：

```
VIRTUAL_HOST=kirocrew.gb10.jereh-pe.cn
VIRTUAL_PORT=3000
KIROCREW_CORS_ORIGINS=https://kirocrew.gb10.jereh-pe.cn
```

容器改成加入 `webproxy` 网络，同时保留本机端口给 CDP 用：

```bash
docker run -d --name kirocrew-dev --network webproxy -p 127.0.0.1:5477:5477 \
  --security-opt apparmor=unconfined \
  --security-opt seccomp=$PWD/docker/seccomp/kirocrew-seccomp.json \
  --env-file ~/.kirocrew-docker-dev.env \
  -v kirocrew-dev-home:/home/kirocrew kirocrew:dev-0.9.0
```

域名没生效时，手动刷新一次反代配置（不要重启 nginx-proxy，会断掉所有站点）：

```bash
docker exec nginx-proxy docker-gen -notify "nginx -s reload" /app/nginx.tmpl /etc/nginx/conf.d/default.conf
docker exec nginx-proxy grep -c "<域名>" /etc/nginx/conf.d/default.conf   # >0 才算生效
```

给用户一个能直接点的登录链接（5 分钟内打开）：

```bash
docker exec kirocrew-dev kirocrew token --ttl 24h | grep -oE 'token=[A-Za-z0-9._-]+' | head -1 \
  | sed 's#^#https://kirocrew.gb10.jereh-pe.cn/?#'
```

## 下次怎么避免

- 要套域名的容器一开始就用 `--network webproxy`，别用 `--network=host`。
  先单独验证新网络里还能走代理连 AI：
  `docker run --rm --network webproxy --entrypoint sh <镜像> -c 'curl -x http://aws-proxy.jereh.cn:1082 ...'`。
- 配域名之前，先把所有容器 `VIRTUAL_HOST` 和 `web-gateways` 的列表都查一遍，避免重名。
  `*-dev.gb10.jereh-pe.cn` 和 `*-<数字>.gb10.jereh-pe.cn` 已被 `web-gateways` 的通配规则占了。
- 用户说"会话已过期"，就直接现生成一个链接给他，并提醒 5 分钟内打开。不要只解释原理。

## 补充（14:30）：开发模式下页面一直空白，每个文件要加载 86 秒

- **现象**：容器改成挂载源码、跑 Vite 以后，用 `*.gb10.zhuopu.net` 域名打开页面，一直是空白。
  `performance.getEntriesByType("resource")` 显示每个模块要加载约 86 秒。用 curl 直接访问同一个文件却只要 24 毫秒。
- **根因**：测试用的 Chrome 是从带 `HTTP(S)_PROXY` 的 shell 里启动的，Linux 上的 Chrome 会照着这些环境变量走代理。
  `NO_PROXY` 里只有 `.jereh.cn,.jereh-pe.cn`，**不包括 `zhuopu.net`**，所以每个请求都绕到外部代理再回来。
  打包好的页面只有几个文件，所以看不出问题；开发模式要加载几千个模块，问题就暴露了。
- **修法**：域名改用 `*.gb10.jereh-pe.cn`，现在是 `kirocrew.gb10.jereh-pe.cn`（在 `NO_PROXY` 里，浏览器会直连）。
  用来测试的 Chrome 用 `env -u HTTP_PROXY ...` 加 `--no-proxy-server` 启动。
- **起域名的坑**：别用 `*-dev.gb10.jereh-pe.cn` 和 `*-<数字>.gb10.jereh-pe.cn` 这两种名字，`web-gateways` 的通配规则已经把它们占了。

## 现在的开发容器（挂载源码，前端改了马上生效）

镜像不用重建，换一种方式启动就行：

- 仓库挂到 `/workspace/KiroCrew`，`PYTHONPATH=/workspace/KiroCrew/src`，让后端跑挂进来的源码。
- 本机的 node 挂到 `/opt/node`（镜像里没有 node），并加进 `PATH`。不加的话，后端启动时会去装 mise/node，一直卡住，5477 端口也不会监听。
- 启动脚本 `docker/dev-container-start.sh`：后台跑镜像自带的 entrypoint（会把密钥从环境变量里清掉），同时跑 Vite（容器内 3000 端口）。
- `VIRTUAL_PORT=3000`，域名指向 Vite，Vite 再把 `/api` 转给后端；加 `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=<域名>`，否则 Vite 会拦下这个域名。
- 已验证：改 `website/src/index.css` 后，浏览器自动重新拉取了 `index.css?t=...`，没有整页刷新。
  改后端代码要 `docker restart kirocrew-dev`。代码里新增了 Python 依赖时，才需要重建镜像。
- 副作用：后端从源码启动时，会把 `src/kiro_crew/static/dist` 改成一个指向容器内路径的软链。
  这个文件不进 git，以后在宿主机上运行后端时会被自动修正回来。
