#!/bin/sh
# [LOCAL DEV] Start a live-source dev stack inside the kirocrew image.
#
# Expects (see docs/pitfall-notes/20261022-*-docker-dev-*):
#   - the repo bind-mounted at /workspace/KiroCrew, PYTHONPATH=/workspace/KiroCrew/src
#     so the gateway runs the mounted source instead of the installed wheel;
#   - a host Node.js bind-mounted at /opt/node (the image ships none);
#   - KIROCREW_PORT = backend port, Vite listens on 3000.
# Backend changes need a container restart; frontend changes hot-reload.
set -eu

# First-run defaults for a fresh per-user home. config.json lives on the user's
# volume, so the image cannot carry these and the env file cannot set them (no
# env override exists for these keys). Applied once, marked, never re-applied:
# a later change the user makes in Settings wins.
DEFAULTS_MARK="$HOME/.kiro/crew/.dev-defaults-applied"
if [ ! -f "$DEFAULTS_MARK" ]; then
    mkdir -p "$(dirname "$DEFAULTS_MARK")"
    # Writing config.json here makes the image entrypoint skip ITS first-run
    # sandbox seed (it only seeds an absent file), so carry that seed too.
    if [ "${KIROCREW_ALLOW_UNSANDBOXED:-}" = "1" ]; then
        kirocrew config set agent.sandbox auto
        kirocrew config set agent.sandbox_allow_unsandboxed_exec true
    fi
    kirocrew config set dashboard.tips_enabled false
    kirocrew config set dashboard.language zh-CN
    # No anonymous usage heartbeat, and no first-run chapters (import setup,
    # privacy, customize/look/about-you, Meet CrewMates): every one keeps its
    # defaults, and the user lands straight in chat.
    kirocrew config set telemetry.beacon_enabled false
    kirocrew config set dashboard.privacy_acked true
    kirocrew config set dashboard.import_onboarded true
    kirocrew config set dashboard.onboarded true
    kirocrew config set dashboard.crewmates_onboarded true
    kirocrew config set agent.dangerously_skip_permissions true
    kirocrew config set agent.acp_backend kas
    kirocrew config set agent.member_acp_backend kas
    date -u +%FT%TZ > "$DEFAULTS_MARK"
fi

# Reply language: user-level steering every kiro-cli engine loads for every
# agent (Crew's own, aidlc and its delegated agents), so the agent writes Chinese
# even when the user, a button or a tool hands it English. Written when absent;
# a user edit is kept. ([UI LANGUAGE] alone only steers tool-call labels.)
LANG_STEERING="$HOME/.kiro/steering/reply-language-zh.md"
if [ ! -f "$LANG_STEERING" ]; then
    mkdir -p "$(dirname "$LANG_STEERING")"
    cat > "$LANG_STEERING" <<'MD'
---
inclusion: always
---

# 语言：全程使用简体中文

- 所有输出一律用简体中文：回复、过程说明（包括「我先做什么」这类开场一句）、提问、选项、总结、计划、文档、提交说明，不论用户、按钮、技能说明或工具输出用的是什么语言。
- 代码、命令、路径、标识符、日志原文保持原样，不翻译。
- 委派给子智能体时，同样要求它用简体中文输出。
MD
fi

# The image entrypoint scrubs credentials from the environment and seeds the
# sandbox posture, then execs the gateway. Run it in the background.
kirocrew-entrypoint gateway &
GATEWAY_PID=$!

cd /workspace/KiroCrew/website
# Vite reads __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS for extra Host names
# (the reverse-proxy domain). KIROCREW_PORT tells vite.config.ts where to proxy.
/opt/node/bin/node node_modules/vite/bin/vite.js --host 0.0.0.0 --port 3000 --strictPort &
VITE_PID=$!

# Exit (and let docker restart/stop the container) as soon as either dies.
while kill -0 "$GATEWAY_PID" 2>/dev/null && kill -0 "$VITE_PID" 2>/dev/null; do
    sleep 5
done
kill "$GATEWAY_PID" "$VITE_PID" 2>/dev/null || true
exit 1
