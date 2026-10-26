# 生产发布 SOP（aicoding 容器）

一条命令把代码改动送到正在跑的生产容器：`docker/release-prod.sh`。本文档讲清楚
它做了什么、每一步为什么、以及哪些历史上「以为必须」的步骤其实对这条链不必要、
已被去掉。

规范来源：`.kiro/steering/kirocrew-dev-containers.md` 的「生产容器」一节。本脚本
是它的可执行化，不引入新规则。

## 一步到位

```sh
# 先把你的代码改动提交并推到 bitbucket（脚本不替你写代码/提交业务改动）。
docker/release-prod.sh              # 重建所有在跑的 aicoding-<工号> 生产容器
docker/release-prod.sh 14409 0048   # 只重建指定工号
```

脚本按顺序跑六步，任一步失败就停：

| 步 | 做什么 | 失败就停的判据 |
|---|---|---|
| 1 预检 | 在发布分支、工作区干净、已推 bitbucket | 分支错 / 有未提交 / 本地领先远端 |
| 2 发 jc dev | jc 分支有没发布的提交时，发一个新 `@jereh/jereh-cli` dev 包 | jc 工作区脏 / 构建版本对不上 |
| 3 打镜像 | vite build → 拷 dist → wheel → docker build，打三个 tag | dist 缓存缺失 / wheel 不止一个 |
| 4 推 Harbor | 推三个 tag，再用 Harbor API 核对都在 | 任一 tag 没推上去 |
| 5 打 git 标签 | 同一提交打 `v0.9.<N>` 推 bitbucket | （已存在则跳过） |
| 6 重建容器 | 每个工号 `docker rm -f` + 起容器（**不删数据盘**），再验 | 验证时打印镜像/HTTP/jc 版本 |

## 版本号与镜像名

- 版本号 `v0.9.<N>`：N = Harbor 上 `base/kirocrew` 已有最大号 + 1（脚本查 Harbor API，不凭记忆）。
- 一个镜像打三个 Harbor 名：`v0.9.<N>`、`v0.9.<N>-arm64`、`v0.9.<N>-<短sha>`。
- 同一提交打 git 标签 `v0.9.<N>`。这样镜像名、git 标签、镜像里的 `org.opencontainers.image.revision` 三处对得上。
- 生产容器一律用 Harbor 上的 `v0.9.<N>` 起，不用本地临时名。

## 数据安全

- 升级 = `docker rm -f aicoding-<工号>` 再起容器，**数据盘 `kirocrew-prod-<工号>-home` 不删**，用户数据保留。
- IAM 登录态持久化在数据盘 `~/.kiro/crew/iam_id_token`，重建后自动保留，不用手动备份恢复。
- 用户改过的 aidlc 框架文件在刷新时报 `config conflict`，脚本不强改，列出来交给人决定。

## 为什么不用 `scripts/publish-cli.js` 发 jc dev（去掉的步骤）

jc 的 `scripts/publish-cli.js` 是**正式 release** 流程，对发一个 dev 包是过度的。
它强制这些，而发 dev 一个都不需要：

- **强制 master 分支** —— dev 就在工作分支（如 `dev/14409`）上发，不切 master。
- **打 git tag + 推 origin master** —— dev 用 npm 的 `dev` dist-tag 区分版本，不靠 git tag。
- **npm pack 解包冒烟（audit-pack）** —— 那是交付正式包的形态检查，dev 快速迭代不跑。

发 dev 的最小必要动作只有四个，脚本第 2 步就做这些：

```sh
cd ~/repo/jc/jereh-cli
npm version prerelease --preid dev --no-git-tag-version   # 1.0.36-dev.8 → -dev.9
node build.js                                             # 构建 dist/
npm publish --tag dev                                     # 发到 Nexus，dev tag 指向它
```

两端配置本来就对：`.npmrc` 把 `@jereh` 发到 `npm-hosted`；容器从 `npm-public`
group 装 `@jereh/jereh-cli@dev`。所以「发 dev」= 让 `dev` 这个 tag 指向新版本，
镜像下次构建自动装到。

> 主工作区守卫 G-a 会拦主目录提交业务代码；确知要在主目录提交时用 `JC_ALLOW_MAIN=1`
> 单次放行（脚本已带），不必为发个 dev 专门开 worktree。

## 手动跑（脚本挂了想分步排查时）

```sh
# 1 预检
git switch release/v0.9.0 && git status --porcelain && git push bitbucket release/v0.9.0

# 2 发 jc dev（见上）

# 3 打镜像
N=<Harbor最大号+1>; V=v0.9.$N; SHA=$(git rev-parse HEAD); SHORT=$(git rev-parse --short HEAD)
cd website && npx vite build && cd ..
rm -rf src/kiro_crew/static/dist && cp -r website/dist src/kiro_crew/static/dist
rm -f dist/*.whl && .venv/bin/python -m build --wheel --no-isolation
env -u HTTP_PROXY -u HTTPS_PROXY docker build -f docker/Dockerfile.localdev \
  --build-arg KIROCREW_VERSION=$V --build-arg VCS_REF=$SHA \
  -t harbor.jereh.cn/base/kirocrew:$V -t harbor.jereh.cn/base/kirocrew:$V-arm64 \
  -t harbor.jereh.cn/base/kirocrew:$V-$SHORT .

# 4 推 Harbor（三个 tag）
for t in $V $V-arm64 $V-$SHORT; do env -u HTTP_PROXY docker push harbor.jereh.cn/base/kirocrew:$t; done

# 5 git 标签
git tag $V $SHA && git push bitbucket $V

# 6 重建容器（数据盘保留）
docker rm -f aicoding-14409 && docker/prod-user-container.sh 14409 harbor.jereh.cn/base/kirocrew:$V
```

## 验收

```sh
docker inspect aicoding-<工号> --format '{{.Config.Image}}'     # 跑的哪个版本
curl -s --noproxy '*' -o /dev/null -w '%{http_code}\n' https://aicoding-<工号>.gb10.jereh-pe.cn/
docker exec aicoding-<工号> jc --version                        # jc dev 版本对不对
docker/dev-smoke-cdp.py <工号> --prefix aicoding --container aicoding-<工号>   # 完整页面冒烟
```

## 可调环境变量

| 变量 | 默认 | 用途 |
|---|---|---|
| `JC_REPO` | `~/repo/jc/jereh-cli` | jc 仓位置；目录不存在则跳过发 dev |
| `RELEASE_BRANCH` | `release/v0.9.0` | 发布分支 |
| `BITBUCKET_REMOTE` | `bitbucket` | KiroCrew 的 bitbucket remote 名 |
