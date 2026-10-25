#!/bin/sh
# [LOCAL] Bring one running per-user container's aidlc up to date.
#
#   docker/refresh-user-aidlc.sh <container>
#
# Two things live on the user's home volume and so survive an image upgrade
# unchanged:
#   1. dev containers only: aidlc and jc themselves, installed into ~/.local
#      when the container was created. Reinstalled here at the newest release.
#      (Production images ship aidlc in /opt/aidlc, outside the volume.)
#   2. every container: the AI-DLC files each project under ~/workspaces got
#      when it was set up. Refreshed here with `aidlc config --yes`, which
#      creates/updates framework files and keeps the user's own work.
# Safe to run any number of times. Called by dev-user-container.sh and
# prod-user-container.sh; run it by hand after a dev container restart.
set -eu
NAME="${1:?usage: refresh-user-aidlc.sh <container>}"
NOPROXY='env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy'

if ! docker exec "$NAME" test -x /opt/aidlc/bin/aidlc; then
    docker exec "$NAME" sh -c "$NOPROXY sh -c 'curl -fsSL https://minio-api.jereh.cn/base/citizen/aidlc/install.sh | sh -s -- --yes --quiet'" >/dev/null
    docker exec "$NAME" sh -c "$NOPROXY /opt/node/bin/npm i -g --prefix /home/kirocrew/.local --no-fund --no-audit --registry https://nexus.jereh.cn/repository/npm-public/ @jereh/jereh-cli@dev >/dev/null"
fi
echo "$NAME: $(docker exec "$NAME" sh -c 'PATH="$HOME/.local/bin:$PATH" aidlc --version' 2>&1 | head -1)"

# shellcheck disable=SC2016  # expanded inside the container
docker exec "$NAME" sh -c '
PATH="$HOME/.local/bin:$PATH"
for d in "$HOME"/workspaces/*/; do
    [ -f "$d.kiro/tools/data/aidlc-stamp.json" ] || continue
    if out=$(cd "$d" && aidlc config --project-dir . --yes </dev/null 2>&1); then r=ok
    else r="NOT UPDATED: $(printf "%s\n" "$out" | grep -m1 "^error:")"; fi
    v=$(grep -o "\"frameworkVersion\": *\"[^\"]*\"" "$d.kiro/tools/data/aidlc-stamp.json" | cut -d\" -f4)
    echo "  $(basename "$d"): $v $r"
done'
