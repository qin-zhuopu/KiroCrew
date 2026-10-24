#!/bin/sh
# [LOCAL DEV] Start a FRESH per-user Kiro Crew dev container for one IAM 工号.
#
#   docker/dev-user-container.sh <工号> [域名前缀=kirocrew-dev]
#
# Gives the user: container kirocrew-dev-<id>, its home volume kirocrew-<id>-home,
# domain <prefix>-<id>.gb10.jereh-pe.cn (nginx-proxy via the webproxy network,
# no host port), IAM sign-in whose owner is read from that domain, the semantic
# search model, and aidlc. Container name and domain prefix match (both
# kirocrew-dev-<id>) so one is found from the other. Base settings come from
# ~/.kirocrew-docker-dev.env; the per-user env file is ~/.kirocrew-docker-<id>.env.
# Idempotent: an existing container is left as it is (remove it first to start over).
#
# The home VOLUME keeps the older name kirocrew-<id>-home deliberately: it is
# the user's persisted data, so a rename would strand it. The container and
# domain are stateless and safe to rename.
set -eu
ID="${1:?usage: dev-user-container.sh <工号> [prefix]}"
PREFIX="${2:-kirocrew-dev}"
case "$ID" in *[!0-9]*|'') echo "工号 must be digits: $ID" >&2; exit 2;; esac
R="$(cd "$(dirname "$0")/.." && pwd)"
NAME="kirocrew-dev-$ID"
VOL="kirocrew-$ID-home"
DOMAIN="$PREFIX-$ID.gb10.jereh-pe.cn"
BASE_ENV="$HOME/.kirocrew-docker-dev.env"
ENV_FILE="$HOME/.kirocrew-docker-$ID.env"
IMAGE="${KIROCREW_DEV_IMAGE:-kirocrew:dev-0.9.0}"
NODE_DIR="${KIROCREW_DEV_NODE:-$HOME/.nvm/versions/node/v24.20.0}"
MODEL_DIR="$HOME/.semantic_search/models/all-MiniLM-L6-v2"

if docker inspect "$NAME" >/dev/null 2>&1; then
    echo "$NAME already exists; leaving it. https://$DOMAIN/"; exit 0
fi

# Vite's cache stays inside the checkout (Vite only serves files under it) but
# is per user, so two containers sharing the checkout never clobber it.
# Per-user env: the base minus the per-instance keys, plus this user's domain.
# The IAM owner is NOT pinned here: it is read from the -<id>. domain label.
grep -v -E '^(VIRTUAL_HOST|KIROCREW_CORS_ORIGINS|__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS|KIROCREW_OIDC_OWNER|KIROCREW_VITE_CACHE_DIR)=' "$BASE_ENV" > "$ENV_FILE"
cat >> "$ENV_FILE" <<ENV
VIRTUAL_HOST=$DOMAIN
KIROCREW_CORS_ORIGINS=https://$DOMAIN
__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=$DOMAIN
KIROCREW_VITE_CACHE_DIR=node_modules/.vite-$ID
ENV
chmod 600 "$ENV_FILE"

docker run -d --name "$NAME" --init --restart unless-stopped --network webproxy \
    --security-opt apparmor=unconfined --security-opt "seccomp=$R/docker/seccomp/kirocrew-seccomp.json" \
    --env-file "$ENV_FILE" -v "$VOL:/home/kirocrew" -v "$R:/workspace/KiroCrew" \
    -v "$NODE_DIR:/opt/node:ro" --entrypoint /workspace/KiroCrew/docker/dev-container-start.sh \
    "$IMAGE" >/dev/null

# kiro-cli's semantic search model: downloading it from inside is what timed out
# the first chat session (pitfall 20261022-113000), so copy the host's copy.
if [ -d "$MODEL_DIR" ]; then
    docker exec "$NAME" mkdir -p /home/kirocrew/.semantic_search/models
    docker cp "$MODEL_DIR" "$NAME:/home/kirocrew/.semantic_search/models/"
    docker exec -u root "$NAME" chown -R kirocrew:kirocrew /home/kirocrew/.semantic_search
fi
# aidlc, into the user's home (persists on the volume).
docker exec "$NAME" sh -c 'env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy sh -c "curl -fsSL https://minio-api.jereh.cn/base/citizen/aidlc/install.sh | sh"' >/dev/null
# Machine-wide commands for every shell in the container (also the agent's):
# aidlc from the user's install, jc/jereh/jereh-cli from the newest Nexus dev release.
# jc: the newest dev release from Nexus, like the production image.
docker exec "$NAME" sh -c 'env -u HTTP_PROXY -u HTTPS_PROXY /opt/node/bin/npm i -g --prefix /home/kirocrew/.local --no-fund --no-audit --registry https://nexus.jereh.cn/repository/npm-public/ @jereh/jereh-cli@dev >/dev/null'
docker exec -u root "$NAME" sh -c 'ln -sf /home/kirocrew/.local/bin/aidlc /usr/local/bin/aidlc
ln -sf /opt/node/bin/node /usr/local/bin/node; ln -sf /opt/node/bin/npm /usr/local/bin/npm
for n in jc jereh jereh-cli; do printf "#!/bin/sh\\nexec /opt/node/bin/node /home/kirocrew/.local/lib/node_modules/@jereh/jereh-cli/dist/jereh-cli.js \\"\\$@\\"\\n" > /usr/local/bin/$n; chmod 755 /usr/local/bin/$n; done'
# nginx-proxy sometimes misses the container event; regenerate once.
docker exec nginx-proxy docker-gen -notify "nginx -s reload" /app/nginx.tmpl /etc/nginx/conf.d/default.conf >/dev/null 2>&1 || true
echo "started $NAME: https://$DOMAIN/"
