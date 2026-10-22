# Docker dev container: chat hangs on `session/new` timed out after 90s

- Date: 2026-10-22 (CST)
- Area: running the gateway in Docker / kiro-cli ACP session start
- Host: arm64 Ubuntu, `kernel.apparmor_restrict_unprivileged_userns=1`, outbound
  internet only through an HTTP proxy

## Symptom

Dashboard loads fine in the container, `kiro-cli whoami` says
`Authenticated with API key`, but every chat message spins on "thinking" and
the gateway log shows:

```
AcpSessionStartTimeout: Request session/new timed out after 90s
(0/2 session-injected MCP server(s) reported; no report from kirocrew-core, kirocrew-cron)
```

The message points at the MCP servers. They are NOT the cause.

## Root cause

Two independent things, both needed:

1. **kiro-cli downloads a semantic-search model during `session/new`.**
   `kiro-cli-chat` fetches
   `https://desktop-release.q.us-east-1.amazonaws.com/models/all-MiniLM-L6-v2.zip`
   into `~/.semantic_search/models/` and blocks `session/new` until it has it.
   Through the proxy this ~22MB zip crawls (480KB in 40s), each try times out
   after ~30s and retries, so `session/new` never answers. Because the session
   never starts, kiro-cli never spawns the MCP servers — hence "0/2 reported".
   The only trace is in the runtime's kiro log, not in the gateway log:
   `~/.kiro/crew/scratch/runtime-*/kiro-log/kiro-chat.log`
   (`semantic_search_client::hosted_model_client: HTTP request failed ...`).
2. **kiro-cli needs a working proxy to reach the model API.** With the model in
   place but no proxy, `session/new` still hangs (it cannot reach the backend).

What it was NOT (each ruled out by a direct experiment):

- MCP servers: `kirocrew mcp-core` answers a hand-fed `initialize` instantly.
- The inner sandbox: with the host sysctl temporarily set to 0 the backend
  became `namespace` and `session/new` still hung.
- kirocrew itself: a bare `kiro-cli acp` with `mcpServers: []` hung the same way.
- The agent engine: v1 and v2 both hung.

## Fix

1. Seed the model into the container's home once (copied from a host where
   kiro-cli already downloaded it), and delete any half-downloaded zip:
   ```bash
   docker exec kirocrew-dev mkdir -p /home/kirocrew/.semantic_search/models/all-MiniLM-L6-v2
   docker cp ~/.semantic_search/models/all-MiniLM-L6-v2/model.safetensors kirocrew-dev:/home/kirocrew/.semantic_search/models/all-MiniLM-L6-v2/
   docker cp ~/.semantic_search/models/all-MiniLM-L6-v2/tokenizer.json   kirocrew-dev:/home/kirocrew/.semantic_search/models/all-MiniLM-L6-v2/
   docker exec -u 0 kirocrew-dev sh -c 'rm -f /home/kirocrew/.semantic_search/models/all-MiniLM-L6-v2/*.zip; chown -R kirocrew:kirocrew /home/kirocrew/.semantic_search'
   ```
   It lives in the named volume, so it survives restarts.
2. Pass a proxy that reaches the model API, plus the key, via `--env-file`
   (no `kiro-cli login` needed):
   ```
   KIRO_API_KEY=<key>
   HTTP_PROXY=http://aws-proxy.jereh.cn:1082
   HTTPS_PROXY=http://aws-proxy.jereh.cn:1082
   NO_PROXY=localhost,127.0.0.1,.jereh.cn,.jereh-pe.cn,10.0.0.0/8
   no_proxy=localhost,127.0.0.1,.jereh.cn,.jereh-pe.cn,10.0.0.0/8
   KIROCREW_PORT=5477
   KIROCREW_ALLOW_UNSANDBOXED=1
   KIROCREW_KIRO_BIN=/usr/local/bin/kiro-cli
   ```
3. Run with the documented sandbox flags (docs/guides/docker.md, Option A) on a
   fresh volume; on this host the probe still finds no backend, so
   `KIROCREW_ALLOW_UNSANDBOXED=1` makes the entrypoint seed the documented
   Option B posture (`sandbox=auto` + `sandbox_allow_unsandboxed_exec=true`).
   (Update 2026-10-22 14:06: the container now runs on the `webproxy` network
   instead of `--network=host` so it can carry a domain — see
   [20261022-140654](20261022-140654-docker-dev-domain-and-login-expired.md).
   Sandbox posture and YOLO: [20261022-140655](20261022-140655-docker-dev-sandbox-yolo-and-rebuild.md).)
   The original command was:
   ```bash
   docker run -d --name kirocrew-dev --network=host \
     --security-opt apparmor=unconfined \
     --security-opt seccomp=$PWD/docker/seccomp/kirocrew-seccomp.json \
     --env-file ~/.kirocrew-docker-dev.env \
     -v kirocrew-dev-home:/home/kirocrew kirocrew:dev-0.9.0
   docker exec kirocrew-dev kirocrew token --ttl 2h   # login link
   ```

Proof it is fixed: a hand-driven ACP client (`initialize` then
`session/new {cwd:"/tmp", mcpServers:[]}` on `kiro-cli acp`) returns a
`sessionId` in ~13s; the dashboard then answers chat.

## Image build pitfalls on the same host (for the record)

- `apt-get` through the HTTP proxy stalled; through `--network=host` it tried
  IPv6 and failed. Fix: switch Debian sources to `mirrors.aliyun.com` and pip to
  the aliyun PyPI mirror, build with the proxy env stripped.
- Downloading kiro-cli from AWS inside the build failed with a TLS
  `unexpected eof` through the proxy. Fix: COPY the host's kiro-cli binaries
  instead. Note `.dockerignore` is an allowlist — a new `dist/` subdir is
  excluded; use a per-Dockerfile `<Dockerfile>.dockerignore` to allow it.
- These overrides live only in `docker/Dockerfile.localdev` (+ its
  `.dockerignore`); the upstream `docker/Dockerfile` is untouched.

## How to avoid

- When `session/new` times out with "0/N MCP reported", read
  `scratch/runtime-*/kiro-log/kiro-chat.log` FIRST. The gateway's message
  describes the effect (MCP never reported), not the cause.
- Prove the layer with a bare `kiro-cli acp` + empty `mcpServers` before
  touching sandbox, MCP or kirocrew config. It splits "kiro-cli problem" from
  "kirocrew problem" in one minute.
- On a proxy-only host, pre-seed `~/.semantic_search/models/all-MiniLM-L6-v2`
  into every new container (it is per-user state, so a per-user container needs
  it too) — or bake it into the dev image.
- Don't guess sandbox posture: `docker exec <ctr> python3 -c "from kiro_crew.sandbox import detect_backend; print(detect_backend())"`.
  Don't set `agent.sandbox="off"` by hand; it trips a different probe path.
- Chrome launched for CDP control needs `"--remote-allow-origins=*"` (quoted in
  zsh) or every page WebSocket is rejected with 403.
