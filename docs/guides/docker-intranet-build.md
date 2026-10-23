# 在杰瑞内网构建和运行 Kiro Crew 容器

本文讲清楚三件事：内网镜像怎么构建、容器怎么跑、踩过哪些坑。所有命令都在仓库根目录执行。
官方公共镜像的用法（从 ghcr.io 拉镜像、沙箱参数、健康检查）见 [docker.md](docker.md)，
本文只写内网特有的部分。

## 一、总览

### 两个 Dockerfile

| 文件 | 用途 | 从哪下载东西 |
|---|---|---|
| `docker/Dockerfile` | 上游官方镜像，**不要改** | 公网：Debian 官方源、PyPI、AWS |
| `docker/Dockerfile.localdev` | 内网镜像 | Harbor、Nexus、本机缓存目录 `dist/` |

`docker/Dockerfile` 要和 pip 安装包保持一模一样，上游 CI 会检查。内网需要的改动全都放在
`Dockerfile.localdev` 里。

### 内网镜像分两层

| 层 | 文件 | Harbor 上的名字 | 多久重做一次 |
|---|---|---|---|
| 基础层 | `docker/Dockerfile.base` | `harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-<架构>-<日期>` | 系统软件包名单变了，或者要打安全补丁时 |
| 应用层 | `docker/Dockerfile.localdev` | `harbor.jereh.cn/base/kirocrew-dev:<版本>-<架构>-intranet` | 每次要出新镜像时 |

基础层是 Python 3.12（Debian trixie）加上 `docker/apt-packages.txt` 里的系统软件包。
应用层在基础层上面装 kiro-cli、Node.js、jereh-cli（`jc`）、aidlc 和 Kiro Crew 本身。

### 每样东西从哪来

| 东西 | 版本写在哪 | 来源 | 构建时联网吗 |
|---|---|---|---|
| Python 基础镜像 | `Dockerfile.base` 的 `PYTHON_IMAGE` | Harbor `base/python:3.12-slim-trixie` | 只在做基础层时 |
| 系统软件包 | `docker/apt-packages.txt` | 阿里云 Debian 镜像 | 只在做基础层时，或者设了 `APT_UPDATE=1` |
| kiro-cli | `docker/versions.env` 的 `KIRO_CLI_VERSION` | AWS（经代理），先缓存到 `dist/kirocli-bin/<架构>/` | 不联网 |
| Node.js | `NODE_VERSION` | 阿里云 `nodejs-release`，先缓存到 `dist/node-cache/` | 不联网 |
| aidlc | `AIDLC_VERSION` | 内网 MinIO，先缓存到 `dist/aidlc-cache/`。从 `2.11.1-jereh.27` 起才有 Linux x64 版（见第十节） | 不联网 |
| jereh-cli | `JEREH_CLI_VERSION` | 内网 Nexus 的 npm 源 | 连内网 Nexus |
| Python 依赖包 | wheel 安装包里写的 | 内网 Nexus 的 `pypi-public` | 连内网 Nexus |
| Kiro Crew 本身 | `dist/kirocrew-*.whl` | 本机 `make wheel` 打出来的 | 不联网 |

除了系统软件包，其它东西都不出公司网络。系统软件包没走内网，是因为 Nexus 上没有 Debian 源
（见第五节第 1 条）。

## 二、第一次准备

先确认本机有这些：

```bash
docker version                      # 需要 BuildKit，Docker 23 以后默认就有
python3 -c 'import json,os;print(list(json.load(open(os.path.expanduser("~/.docker/config.json")))["auths"]))'
# 列表里要有 harbor.jereh.cn，没有就先 docker login harbor.jereh.cn
uname -m                            # aarch64 = arm64，x86_64 = amd64
```

然后按顺序做三件事：

```bash
# 1. 打 Kiro Crew 的 wheel 安装包（会产出 dist/kirocrew-<版本>-py3-none-any.whl）
env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy make wheel

# 2. 把锁定版本的 kiro-cli、Node.js、aidlc 下载到 dist/（默认是本机架构，另一种加 --arch）
docker/cache-build-deps.sh

# 3. 做基础层并推到 Harbor（下载很慢，要 5 到 15 分钟，放后台跑）
setsid docker/build-dev-base.sh > /tmp/kc-base.log 2>&1 < /dev/null &
```

`dist/` 里同一时间只能有一个 `.whl`，多了构建会报错。

## 三、日常构建

### 3.1 构建应用镜像

```bash
IMG=harbor.jereh.cn/base/kirocrew-dev
setsid env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy DOCKER_BUILDKIT=1 \
  docker build --progress=plain -f docker/Dockerfile.localdev \
  -t $IMG:0.9.0-arm64-intranet -t $IMG:dev-intranet . \
  > /tmp/kc-build.log 2>&1 < /dev/null &
```

- 只改了代码：docker 会跳过所有没变的步骤，只重做变了的。代码和依赖都没变时，构建 0 秒就完成。
- 加 `--no-cache` 强制从头构建：大约 73 秒。其中装 Python 包要 42 秒，打包镜像要 19 秒。
- 标签里的版本号和架构要跟实际一致。Harbor 上已经有的标签，除非你确实要换掉，否则换个新名字。

### 3.2 推到 Harbor

```bash
for t in 0.9.0-arm64-intranet dev-intranet; do
  env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy docker push $IMG:$t
done
# 核对：Harbor 上能看到这两个标签
curl -s --noproxy '*' "https://harbor.jereh.cn/api/v2.0/projects/base/repositories/kirocrew-dev/artifacts?with_tag=true" \
  | python3 -c 'import sys,json;[print([t["name"] for t in a["tags"] or []]) for a in json.load(sys.stdin)]'
```

### 3.3 构建参数

| 参数 | 默认值 | 作用 |
|---|---|---|
| `BASE_IMAGE` | `harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-${TARGETARCH}-${BASE_TAG_DATE}` | 从哪个基础镜像开始 |
| `BASE_TAG_DATE` | 当前基础层的日期 | 做了新的基础层以后改成新日期 |
| `APT_UPDATE` | `0` | `0`：不碰系统软件包；`1`：按 `apt-packages.txt` 重新装一遍 |
| `APT_MIRROR` | `mirrors.aliyun.com` | 替换 `deb.debian.org` 的源，只在装系统软件包时用 |
| `PIP_INDEX_URL` | `https://nexus.jereh.cn/repository/pypi-public/simple/` | Python 包从哪下 |
| `PIP_TRUSTED_HOST` | `nexus.jereh.cn` | pip 信任的主机 |
| `NPM_REGISTRY` | `https://nexus.jereh.cn/repository/npm-public/` | jereh-cli 从哪下 |
| `KIRO_CLI_VERSION` / `NODE_VERSION` / `AIDLC_VERSION` / `JEREH_CLI_VERSION` | 跟 `docker/versions.env` 一样 | 锁定的版本 |

不用内网基础层、改用普通 Python 镜像时，必须同时传 `APT_UPDATE=1`：

```bash
docker build -f docker/Dockerfile.localdev \
  --build-arg BASE_IMAGE=harbor.jereh.cn/base/python:3.12-slim-trixie \
  --build-arg APT_UPDATE=1 -t kirocrew:dev .
```

不传的话，构建会在第 2 步停下，提示 `missing curl: ... build with --build-arg APT_UPDATE=1`。

## 四、升级版本

### 4.1 kiro-cli、Node.js、aidlc、jereh-cli

1. 改 `docker/versions.env` 里的版本号。
2. 运行 `docker/cache-build-deps.sh`。它会：
   - 拿 AWS 上的 kiro-cli 最新版本号跟你写的比。不一样就报错停下，并告诉你最新版是多少。
   - 下载 kiro-cli、Node.js、aidlc，每个文件都核对 sha256，不对就停下。
   - 检查 jereh-cli 这个版本在 Nexus 上有没有。
   - 已经缓存好的同版本文件会跳过。加 `--force` 才会重新下载。
3. 看一眼脚本最后打印的清单，确认版本对了。
4. 把 `docker/Dockerfile.localdev` 里对应的 `ARG` 改成同样的版本号。
5. 构建、起容器验证（第六节），再推到 Harbor。

不改第 4 步也会被发现：kiro-cli、Node.js、aidlc 缓存的版本跟 `ARG` 对不上时，构建会失败。
**jereh-cli 例外**：它的版本只看 `ARG`，`versions.env` 里的值只用来提前检查 Nexus。
所以两边写的不一样时，构建不会报错，会悄悄装 `ARG` 里的版本，改的时候两边一起改。

查各个组件的最新版本：

```bash
# kiro-cli（要走代理）
curl -x http://172.24.0.5:3128 -fsSL https://desktop-release.q.us-east-1.amazonaws.com/latest/manifest.json \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["version"])'
# Node.js 24
curl -s --noproxy '*' https://mirrors.aliyun.com/nodejs-release/ | grep -oE 'v24\.[0-9]+\.[0-9]+' | sort -V -u | tail -1
# aidlc
curl -s --noproxy '*' https://minio-api.jereh.cn/base/citizen/aidlc/latest.json
# jereh-cli
curl -s --noproxy '*' https://nexus.jereh.cn/repository/npm-public/@jereh%2fjereh-cli \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["dist-tags"])'
```

### 4.2 系统软件包

1. 改 `docker/apt-packages.txt`。如果新加的是 agent 必须用的命令，还要把它加进
   `Dockerfile.localdev` 第 2 步检查的那串命令名里。
2. 运行 `docker/build-dev-base.sh`，它会推两个标签：带日期的和不带日期的。
3. 把 `Dockerfile.localdev` 里的 `BASE_TAG_DATE` 改成新日期，再构建应用镜像。

只想临时更新一次、不做新基础层：构建应用镜像时加 `--build-arg APT_UPDATE=1`。

## 五、构建时踩过的坑

1. **Nexus 上没有 Debian 源。** Nexus 唯一的 apt 源 `apt-aliyun` 其实是 Ubuntu 的（打开根目录是清华
   镜像站的 `/ubuntu/`），我们的基础镜像是 Debian，用不上。所以系统软件包只能从阿里云 Debian 镜像下。
   要找一个仓库到底代理的是什么，看根目录列表，别看仓库名。
2. **阿里云 Debian 镜像很慢**，实测每秒 40 到 150 KB。下 36 MB 的系统软件包要 4.5 到 14 分钟，
   之前占了从头构建 80% 的时间。所以才把这一步单独做成基础层。
3. **构建时走代理，apt 会卡住；不走代理用 `--network=host`，又会先试 IPv6 然后失败。**
   做法是换成阿里云源，构建时去掉代理变量（`env -u HTTP_PROXY ...`）。
4. **构建容器里经代理下载 AWS 的 kiro-cli，会报 TLS `unexpected eof`**，在宿主机上同样的命令却是好的。
   所以 kiro-cli 先在宿主机上用缓存脚本下好，构建时直接拷进去。
5. **两个代理速度不稳定。** 150 MB 的 kiro-cli 包，`aws-proxy.jereh.cn:1082` 3 分钟只下了 10 MB 就超时了，
   `172.24.0.5:3128` 203 秒下完。缓存脚本默认用后者，可以用 `KIROCLI_PROXY` 换。下载超时设成了 900 秒。
6. **访问内网一律不走代理。** 本机环境变量里通常带着 `HTTP_PROXY`。curl 会按 `no_proxy` 绕开内网，
   但 pnpm、npm、docker 不一定。build、push、git push、`make wheel` 前面都加
   `env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy`。
7. **`.dockerignore` 是白名单写法**：除了明确放行的，`dist/` 下新加的目录都会被排除在构建之外。
   每个 Dockerfile 用同名的 `<Dockerfile>.dockerignore`（BuildKit 会优先读它），在里面放行要用的目录。
   `Dockerfile.base.dockerignore` 只放行 `apt-packages.txt`，`Dockerfile.localdev.dockerignore` 放行 wheel
   和三个缓存目录。缓存目录加新东西时，记得同时改它。
8. **`FROM` 前面声明的 `ARG`，在 `FROM` 后面要再声明一次才能用。** `TARGETARCH` 在两边各写了一次，
   第一次给 `BASE_IMAGE` 选架构，第二次给后面装 Node.js 用。
9. **wheel 安装包用挂载的方式读进来，不要用 `COPY`。** 用 `COPY` 的话，95 MB 的安装包会永远留在镜像的一层里，
   后面删掉也没用。Node.js、aidlc 的缓存目录也一样用挂载。
10. **kiro-cli 压缩包里的文件放在 `kirocli/bin/` 下，比想象的多一层目录。** 缓存脚本是搜索文件位置，
    不是写死路径，以后目录层数变了也能找到。
11. **aidlc 不能用 root 装到家目录以外**，安装脚本会拒绝。所以用运行用户 `kirocrew` 装到 `/opt/aidlc`。
    也不能装到 `~/.local`：`/home/kirocrew` 运行时会挂数据卷，已有的数据卷会把镜像里这个位置的文件盖住。
12. **aidlc 离线安装要三样东西放在同一个目录**：`aidlc-linux-<架构>`、`aidlc-runtime-<版本>.tar.gz`、
    `install.sh`，另外还要 `version.json`、`checksums.txt`、`aidlc-release.intoto.jsonl`。
    主程序的文件名是 `aidlc-linux-<架构>`，`version.json` 里没有直接给出。
13. **Node.js 镜像目录的网址要写对**：是 `https://mirrors.aliyun.com/nodejs-release/v<版本>/`，
    其中 `SHASUMS256.txt` 是校验码清单。
14. **Nexus 的 pypi 地址**：`pypi-public` 这个合并仓库能用。用 `https://nexus.jereh.cn/.../simple/` 根目录探测时
    返回码可能不对，探测时要访问具体的包（比如 `/simple/pytest/`）。`pypi`、`pypi-group` 这两个名字都不存在。
    完整的仓库清单用 `curl https://nexus.jereh.cn/service/rest/v1/repositories` 查。
15. **构建或下载要好几分钟时，要放到后台跑。** 命令工具有时间限制，到时间会把构建连同子进程一起杀掉。
    用 `setsid ... > 日志 2>&1 < /dev/null &` 启动，再看日志。
    另外，用 `| grep` 过滤构建输出时，因为输出被缓存，可能一直什么都看不到，要改成先写日志再查。
16. **想知道每一步花了多少时间**：用 `--progress=plain`，再给每一行加北京时间。
    日志里 `#N DONE 12.3s` 是这一步的用时，`CACHED` 表示这一步直接复用了上次的结果。
17. **缓存脚本只认 AWS 上最新的 kiro-cli**，因为它是从"最新版清单"里读校验码的。想锁一个旧版本，
    要先在 `dist/kirocli-bin/<架构>/` 留着旧版本的文件，不要加 `--force`。
18. **不要在 arm64 机器上用模拟方式构建 x64 的基础层。** 模拟环境里 apt 的签名校验程序 `sqv` 会崩溃，
    报 `No good signature`，直接运行 `sqv --version` 也会段错误。源本身没问题。x64 的基础层要在 x64 机器上构建。
19. **命令里不要用 `pkill -f <词>` 去杀别的进程**：如果你这条命令里本身含有这个词，会把自己也杀掉。
20. **记录退出码时，`echo "... $(date) rc=$?"` 拿到的是 `date` 的退出码**，不是前一条命令的。
    要先 `rc=$?`，再打印。

## 六、运行容器

### 6.1 最简单的跑法

```bash
docker run -d --name kirocrew \
  -p 127.0.0.1:5476:5476 \
  -v kirocrew-home:/home/kirocrew \
  --env-file ~/.kirocrew-docker.env \
  harbor.jereh.cn/base/kirocrew-dev:0.9.0-arm64-intranet
docker exec kirocrew kirocrew token --ttl 24h        # 打印登录链接
```

`/home/kirocrew` 是数据卷，Kiro Crew 的数据、kiro-cli 的登录信息、jc 存的值都在这里，
删掉容器再建也不会丢。删数据卷才会丢。

env 文件常用的内容：

```
KIRO_API_KEY=<kiro 的 key>                       # 不用在容器里 kiro-cli login
HTTP_PROXY=http://aws-proxy.jereh.cn:1082         # kiro-cli 连 AI 服务要走代理
HTTPS_PROXY=http://aws-proxy.jereh.cn:1082
NO_PROXY=localhost,127.0.0.1,.jereh.cn,.jereh-pe.cn,10.0.0.0/8
no_proxy=localhost,127.0.0.1,.jereh.cn,.jereh-pe.cn,10.0.0.0/8
KIROCREW_ALLOW_UNSANDBOXED=1                      # 本机内核不让用沙箱，见 6.4
KIROCREW_KIRO_BIN=/usr/local/bin/kiro-cli
```

**改了 env 文件，必须删掉容器重新建**，`docker restart` 不会重新读 env 文件。数据卷保留就行。

### 6.2 凭据：用环境变量传进去，自动存到数据卷

容器每次启动时，`docker/entrypoint.sh` 会检查一批环境变量。凡是在名单里、而且有值的，都会：
写进 `/home/kirocrew/.kiro/crew/.env`（只有本用户能读），再从环境变量里删掉，然后才启动 Kiro Crew。
所以凭据不会留在进程的环境里，重启后照样能用。环境变量里的新值会盖掉文件里的旧值。

名单在 `entrypoint.sh` 的 `CRED_KEYS` 里，包括 `KIRO_API_KEY`、`JIRA_API_TOKEN`、`JIRA_TOKEN_<十六进制>`、
`BITBUCKET_EMAIL`、`BITBUCKET_API_TOKEN`、`AZURE_DEVOPS_EXT_PAT` 和各聊天渠道的 token。
**不在名单里的变量不会被存，也不会被删**，比如 IAM 的 JWT 现在就不在名单里。要加的话，要同时改
`entrypoint.sh` 的 `CRED_KEYS` 和后端 `config/loader.py` 的 `CREDENTIAL_KEYS`，有测试要求两边一致。

### 6.3 jc 存的值也会保留

```bash
docker exec kirocrew jc env set MY_JWT <值>
docker restart kirocrew
docker exec kirocrew jc env get MY_JWT              # 还能取到
```

jc 把值加密存在 `~/.jereh-cli` 里，这个目录在数据卷上。容器里的 jc 跟宿主机的 jc 是两份，
宿主机登录过的东西，容器里要重新登录或重新 `set`。

### 6.4 沙箱：这台机器上用不了，要明确放行

这台机器的内核设置了 `kernel.apparmor_restrict_unprivileged_userns=1`（Ubuntu 23.10 以后默认如此）。
容器里怎么配都建不起沙箱，加 `--privileged` 也会报 `EPERM`。

- 正确做法：env 文件里写 `KIROCREW_ALLOW_UNSANDBOXED=1`，并且用**全新的数据卷**启动。
  第一次启动时，entrypoint 会写好 `agent.sandbox=auto` 和 `agent.sandbox_allow_unsandboxed_exec=true`。
- 不要手动把 `agent.sandbox` 改成 `off`，那样会走另一条检查路径，反而把 kiro-cli 判成没准备好（报 503）。
- entrypoint 只在 `config.json` **不存在**时写这两项。谁要在第一次启动时先写 `config.json`，
  就得自己把这两项一起写上，否则 agent 的所有命令都会被拒（`SandboxUnavailableError`）。
- 查现在是什么状态：
  `docker exec kirocrew python3 -c "from kiro_crew.sandbox import detect_backend; print(detect_backend())"`，
  `none` 表示没有沙箱。
- 日志里会有几行沙箱、cgroup、playwright-cli 的 WARNING，在这台机器上是正常的。

### 6.5 第一次聊天就卡住（`session/new timed out after 90s`）

日志里还会说 `0/2 session-injected MCP server(s) reported`，**但原因不是 MCP**。

- 原因一：kiro-cli 第一次开会话时，要从 AWS 下一个 22 MB 的语义搜索模型。走代理太慢，一直超时重试。
  办法：把宿主机上已有的模型拷进数据卷，一次就够：

  ```bash
  M=~/.semantic_search/models/all-MiniLM-L6-v2
  docker exec kirocrew mkdir -p /home/kirocrew/.semantic_search/models
  docker cp $M kirocrew:/home/kirocrew/.semantic_search/models/
  docker exec -u 0 kirocrew sh -c 'rm -f /home/kirocrew/.semantic_search/models/all-MiniLM-L6-v2/*.zip; chown -R kirocrew:kirocrew /home/kirocrew/.semantic_search'
  ```

- 原因二：没给容器配代理，kiro-cli 连不上 AI 服务。
- 排查时先看 `~/.kiro/crew/scratch/runtime-*/kiro-log/kiro-chat.log`，网关日志里看不到真正的原因。
- 想快速判断是 kiro-cli 的问题还是 Kiro Crew 的问题：在容器里直接跑 `kiro-cli acp`，
  发 `initialize` 和 `session/new`（`mcpServers` 留空）。能返回 `sessionId`，就是 Kiro Crew 这边的问题。

### 6.6 套域名

- 要套域名的容器用 `--network webproxy`，**不要用 `--network=host`**，nginx-proxy 只找 `webproxy` 网络里的容器。
  本机还要访问的话，另外映射端口：`-p 127.0.0.1:<端口>:<端口>`。
- env 文件里加：

  ```
  VIRTUAL_HOST=<名字>.gb10.jereh-pe.cn
  VIRTUAL_PORT=5476
  KIROCREW_CORS_ORIGINS=https://<名字>.gb10.jereh-pe.cn
  ```

  不配 `KIROCREW_CORS_ORIGINS` 的话，网页能打开，但发消息、改设置都会被拒绝。
- 起名前先查一遍别的容器的 `VIRTUAL_HOST` 和 `web-gateways` 已有的域名。
  `*-dev.gb10.jereh-pe.cn` 和 `*-<数字>.gb10.jereh-pe.cn` 这两种名字被 `web-gateways` 的通配规则占了，
  只有容器自己显式写了 `VIRTUAL_HOST` 时，才会优先用容器自己的。
- 用 `*.gb10.jereh-pe.cn`，不要用 `*.gb10.zhuopu.net`：后者不在 `NO_PROXY` 里，
  从带代理的环境启动的浏览器会绕到外面再回来，开发模式下每个文件要加载 86 秒。
- 域名打不开（503，或者 https 报 unrecognized name），手动刷新一次反代配置，**不要重启 nginx-proxy**，
  重启会让所有站点断开：

  ```bash
  docker exec nginx-proxy docker-gen -notify "nginx -s reload" /app/nginx.tmpl /etc/nginx/conf.d/default.conf
  docker exec nginx-proxy grep -c "<域名>" /etc/nginx/conf.d/default.conf    # 大于 0 才算生效
  ```

### 6.7 登录链接只有 5 分钟

`kirocrew token` 打出来的链接 5 分钟内必须打开。打开以后能用大约 20 小时。
`--ttl` 只管打开以后能用多久，不会让链接本身活得更久。直接访问首页提示"会话已过期"是正常的，
现生成一个链接给对方就行。启动日志里打印的那个链接，等你看到时多半已经过期了。

### 6.8 其它运行时的坑

- **端口**：起容器前先 `ss -tln | grep :<端口>` 确认没被占用，长期用的端口还要用 `resreg claim` 登记。
- **`docker cp` 拷进去的文件属于 root**，Kiro Crew 就改不了它了。拷完要
  `docker exec -u 0 <容器> chown kirocrew:kirocrew <文件>`。
- **镜像里装的是 wheel 安装包，不是源码**。改了代码要重新 `make wheel`、重新构建镜像，再用原数据卷重建容器。
- **长期开启 YOLO（不再逐个确认工具调用）**：把 `config.json` 里的 `agent.dangerously_skip_permissions`
  设为 `true`，再重启。网页上切换只管这一次，重启后会变回去。网页输入框下面显示"审批模式：YOLO"才算生效。
  这个设置只对这一个数据卷有效。
- **清理测试容器**：先 `tmux`、`docker ps` 确认没人在用，再 `docker rm -f`。数据卷要单独 `docker volume rm`。

## 七、开发模式容器（挂源码，改前端马上生效）

每人一个开发容器，用 `docker/dev-user-container.sh <工号>` 启动，用 `docker/dev-smoke-cdp.py <工号>`
在真实浏览器里检查 7 项。它跟上面的跑法不一样：

- 不用镜像里的 Kiro Crew，而是把仓库挂到 `/workspace/KiroCrew`，`PYTHONPATH` 指向源码；
  入口换成 `docker/dev-container-start.sh`，同时启动网关和 Vite（容器内 3000 端口）。
- 前端改了马上生效；后端改了要 `docker restart`；新增了 Python 依赖才要重建镜像。
- 这个脚本现在默认用 `kirocrew:dev-0.9.0` 镜像，Node.js 从宿主机挂进去（`/opt/node`），
  jc 从宿主机源码挂进去（`/opt/jereh-cli`），aidlc 装进用户的数据卷。
  它还没改成用本文的内网镜像。换过去时，Node.js、jc、aidlc 都可以直接用镜像里的，不用再挂。

开发模式踩过的坑都记在 [per-user dev containers](../pitfall-notes/20261023-083000-per-user-dev-containers.md)，
主要有：

- service worker 接管了 Vite 的开发文件，容器刚启动时一次请求失败，整页就打不开。
  浏览器报 `ERR_FAILED`、curl 却是 200 时，先怀疑 service worker。
- 两个容器共用一份源码时，Vite 的预打包缓存会互相覆盖。每个容器要用自己的 `KIROCREW_VITE_CACHE_DIR`。
- `KIROCREW_OWNER_ID` 是 Slack 的主人，而且会被 entrypoint 挪进 `.env`。IAM 的主人要用 `KIROCREW_OIDC_OWNER`，
  或者从域名里的 `-<工号>.` 读出来。
- 第一次启动要写的默认设置，放在 `dev-container-start.sh` 里，只写一次，并留一个记号文件。
- 后端从源码启动时，会把 `src/kiro_crew/static/dist` 改成指向容器内的软链。以后在宿主机上运行时会自动改回来。

## 八、验证清单

每次出新镜像，推到 Harbor 前都按这个查一遍：

```bash
IMG=harbor.jereh.cn/base/kirocrew-dev:0.9.0-arm64-intranet
docker run -d --name kc-verify -p 127.0.0.1:5479:5476 -v kc-verify-home:/home/kirocrew \
  -e KIRO_API_KEY=dummy -e KIROCREW_ALLOW_UNSANDBOXED=1 $IMG
sleep 20
docker ps --filter name=kc-verify --format '{{.Status}}'                 # 要看到 (healthy)
curl -s --noproxy '*' -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5479/api/health   # 200
docker exec kc-verify sh -c 'kiro-cli --version; node --version; aidlc --version; jc --version | tail -1; git --version; rg --version | head -1; tini --version'
docker exec kc-verify sh -c 'ls -l ~/.kiro/crew/.env'                    # -rw------- ，凭据已存
docker exec kc-verify python -c 'from kiro_crew import beacon; print(beacon.distribution())'   # docker
docker exec kc-verify jc env set T x; docker restart kc-verify; sleep 15; docker exec kc-verify jc env get T
docker rm -f kc-verify && docker volume rm kc-verify-home
```

端口 5479 只是例子，先确认它没被占用。

## 九、还没做的

- Nexus 上没有 Debian 源。有了以后，`APT_MIRROR` 传 Nexus 的地址，系统软件包也能走内网。
- arm64 和 x64 是两个单独的标签，还没有合成一个同时支持两种架构的标签。
- IAM 的 JWT 还不在凭据名单里，用环境变量传进去不会被存进数据卷。
- `dev-user-container.sh` 还在用旧镜像，还没换成本文的内网镜像。
- 语义搜索模型还没做进镜像，每个新数据卷都要拷一次（见 6.5）。
- jereh-cli 的版本要在 `versions.env` 和 `Dockerfile.localdev` 两处手动保持一致，写得不一样时不会报错。

## 十、构建 x64（amd64）镜像

本机是 arm64。x64 镜像在 x64 机器上构建：`ssh -p 22758 admin@localhost`（CentOS 7，Docker 20.10.8，已登录 Harbor）。

这台 x64 机器能连 Harbor、Nexus、MinIO，**但连不上阿里云，也连不上那两个代理**。所以：

1. **缓存在本机做**：`AIDLC_LOCAL_BINARY=<x64 版 aidlc> docker/cache-build-deps.sh --arch amd64`。
   kiro-cli 存到 `dist/kirocli-bin/amd64/`，Node.js 存 `linux-x64` 的包。
2. **aidlc 必须用发布里自带的 x64 版**。`2.11.1-jereh.26` 及以前的版本只发布了 `linux-arm64` 和 `windows-x64`；
   `2.11.1-jereh.27` 加了 `linux-x64`，其余内容和 26 相同。用更早的版本时，缓存脚本和构建都会在这一步停下并说明原因。
   - **自己编一个 x64 版塞进去行不通**，试过了：安装程序会核对 `version.json` 里列出的文件，清单里多出一个发布里没有的文件就报
     `checksums.txt contains unknown asset`；不改清单又报 `release manifest does not provide aidlc-linux-x64`。
   - 要的平台不在发布里时，让 aidlc 发一个带它的版本。在 aidlc-workflows 仓库里，从上一个版本的标签开一个 worktree，
     写好 `docs/jereh-fork/releases/<新版本>.md` 并提交，再运行：

     ```bash
     env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
       BUN_CONFIG_REGISTRY=https://nexus.jereh.cn/repository/npm-public/ \
       bun scripts/citizen-release.ts --version <新版本> --with-binaries \
       --targets linux-arm64,linux-x64,windows-x64 --force --no-upload
     ```

     先用 `--no-upload` 只构建，把 `build/release` 拷到两种机器的容器里离线装一遍；没问题再去掉 `--no-upload` 正式发布。
     `--force` 是因为代码和上一版一样，不加会报 "nothing to release"。正式发布会更新 `latest.json`，所有人 `aidlc update` 都会拿到它。
   - 在 arm64 机器上交叉编译 x64 版时，bun 要先下载 x64 版的 bun 运行时（约 40 MB）。不设 `BUN_CONFIG_REGISTRY` 会卡住不动，
     10 分钟都没有输出；设了以后从 Nexus 下载约 3 分钟，下好后会留在本机。
   - 发布脚本报 "uploaded" 之后马上去 MinIO 查，可能还查不到（实测过一次），过一会儿再查。
3. **把构建要用的文件打包传过去**：wheel、`dist/kirocli-bin/amd64`、x64 的 Node.js 包、`dist/aidlc-cache`、
   两个 Dockerfile、`apt-packages.txt`、`entrypoint.sh`。不传 `.dockerignore`：只传构建要用的文件，
   就不需要它；而且 Docker 20.10 不一定认 `<Dockerfile>.dockerignore`。
4. **基础层**：通过 ssh 反向隧道借本机的网络装系统软件包。`Dockerfile.base` 的 `APT_PROXY` 参数只在这一步给 apt 设代理，
   装完就删掉，镜像里不留：

   ```bash
   ssh -p 22758 -R 18888 admin@localhost "cd <目录> && DOCKER_BUILDKIT=1 docker build --network host \
     -f docker/Dockerfile.base --build-arg APT_PROXY=socks5h://127.0.0.1:18888 \
     -t harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-amd64-<日期> ."
   ```

   `-R 18888` 不写目标地址时，会在远端开一个 SOCKS 代理，流量从本机出去。`--network host` 让构建能连到这个端口。
5. **应用层**：在 x64 机器上用 `Dockerfile.localdev` 构建，**要加 `--platform linux/amd64 --build-arg TARGETARCH=amd64`**。
   Docker 20.10 不会自动填 `FROM` 前面的 `TARGETARCH`，不加的话基础镜像名会变成 `...-trixie--20261023`，报 not found。
   验证方法和第八节一样，再推到 Harbor。
   - 第一次为新架构构建时，Nexus 还没缓存 x64 的 Python 包，要现去外面拉，比 pip 默认的 15 秒超时还慢，会报
     `Read timed out` 然后失败。`Dockerfile.localdev` 已经把 pip 的超时调到 120 秒、重试 5 次。

整套步骤写在 `/tmp/kc-x64-build.sh` 里（临时脚本，没有放进仓库），每一步都打北京时间。

现状（2026-10-23）：两种架构都已推到 Harbor，都在容器里验证过（健康检查 200，kiro-cli 2.33.1、Node.js 24.22.1、
aidlc 2.11.1-jereh.27、jc 1.0.36-dev.8 都在，`jc env` 的值重启后还在）。

| 标签 | 架构 |
|---|---|
| `kirocrew-dev-base:3.12-trixie-amd64-20261023`、`3.12-trixie-amd64` | x64 基础层 |
| `kirocrew-dev-base:3.12-trixie-arm64-20261023`、`3.12-trixie-arm64` | arm64 基础层 |
| `kirocrew-dev:0.9.0-amd64-intranet` | x64 应用镜像 |
| `kirocrew-dev:0.9.0-arm64-intranet`、`dev-intranet` | arm64 应用镜像 |

x64 基础层通过反向隧道装系统软件包，用了 14 分钟。
