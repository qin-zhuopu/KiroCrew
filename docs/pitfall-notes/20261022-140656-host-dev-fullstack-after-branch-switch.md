# 本机跑 dev-fullstack.sh：切分支后起不来、发消息 CSRF、Chrome 打不开

- 日期：2026-10-22（北京时间）
- 范围：宿主机 `./dev-fullstack.sh`（后端 6777 + Vite），以及用 CDP 控制的 Chrome

## 现象与根因

| 现象 | 根因 | 修法 |
|---|---|---|
| 后端起不来，`ModuleNotFoundError: No module named 'markdown_it'`；脚本进程还活着，但 6777 端口没有监听 | 切到 `release/v0.9.0` 后代码变了，venv 还是旧依赖 | `env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy .venv/bin/pip install markdown-it-py`；再用 `python -c "from kiro_crew.cli_server import _gateway"` 一次性查还缺什么 |
| Vite 落在 3002（3000、3001 被别的服务占了），读数据正常、发消息报 CSRF | 网关默认只信 Vite 的 3000 端口 | 启动时带 `KIROCREW_ALLOWED_LOOPBACK_PORTS=3000,3001,3002,3003` |
| `Missing X server or $DISPLAY` | 规则里写的 `DISPLAY=:50` 在本机已经不存在 | 先 `ls /tmp/.X11-unix/`，再 `DISPLAY=:N xdpyinfo` 确认能用；2026-10-22 实测只有 `:60` |
| CDP 的 `/json/new` 能开标签页，但连页面 WebSocket 报 403 | 新版 Chrome 拒绝陌生来源连调试 WebSocket | Chrome 启动参数加 `"--remote-allow-origins=*"`（zsh 下**必须加引号**，否则当成通配符报 `no matches found`） |
| 脚本最后想用 `xdg-open` 打开浏览器，报 no method available | 本机没有默认浏览器 | 不影响服务；用 CDP 的 Chrome 打开打印出的链接 |
| 启动 Chrome 的命令被工具超时杀掉，Chrome 也跟着没了 | Chrome 挂在前台，随父进程一起被杀 | 用后台方式启动 Chrome（执行工具的 `run_in_background`），不要和 `sleep` 写在同一条命令里 |

## 下次怎么避免

- 切分支后的第一件事：跑上面那条 import 冒烟命令，确认依赖齐了再启动。
- 看页面要用 CDP 读页面文字和截图，不要只看"进程活着"。
- 用 CDP 的端口要先 `resreg check` 查一下，没被占才能 `claim` 登记。2026-10-22 这条线登记的是 9241。
