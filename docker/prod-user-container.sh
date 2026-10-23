#!/bin/sh
# [LOCAL] Start a PRODUCTION per-user Kiro Crew container (built wheel, no
# source mount, no Vite) for one IAM 工号, isolated from the dev containers.
#
#   docker/prod-user-container.sh <工号> <image> [域名前缀=aicoding]
#
# Image: build it from a clean checkout of a commit (see the steering file
# .kiro/steering/kirocrew-dev-containers.md, "生产容器"). Gives the user:
# container kirocrew-prod-<id>, its own volume kirocrew-prod-<id>-home, domain
# <prefix>-<id>.gb10.jereh-pe.cn, IAM sign-in (owner from the domain), the same
# first-run defaults and Chinese-reply steering as the dev containers.
# Idempotent: an existing container is left alone.
set -eu
ID="${1:?usage: prod-user-container.sh <工号> <image> [prefix]}"
IMAGE="${2:?usage: prod-user-container.sh <工号> <image> [prefix]}"
PREFIX="${3:-aicoding}"
case "$ID" in *[!0-9]*|'') echo "工号 must be digits: $ID" >&2; exit 2;; esac
R="$(cd "$(dirname "$0")/.." && pwd)"
NAME="kirocrew-prod-$ID"
VOL="kirocrew-prod-$ID-home"
DOMAIN="$PREFIX-$ID.gb10.jereh-pe.cn"
PORT=5476
BASE_ENV="$HOME/.kirocrew-docker-dev.env"
ENV_FILE="$HOME/.kirocrew-docker-prod-$ID.env"
MODEL_DIR="$HOME/.semantic_search/models/all-MiniLM-L6-v2"
# jc (jereh-cli): the host checkout, read-only, run with the image's node. Its
# state (~/.jereh-cli) lives on the user's volume, never the host's.
JC_DIR="${KIROCREW_DEV_JC:-$HOME/repo/jc/jereh-cli}"

if docker inspect "$NAME" >/dev/null 2>&1; then
    echo "$NAME already exists; leaving it. https://$DOMAIN/"; exit 0
fi

# Base env minus everything dev-only (source mount, Vite, host node) and the
# per-instance keys; the gateway itself serves the built dashboard.
grep -v -E '^(VIRTUAL_HOST|VIRTUAL_PORT|KIROCREW_PORT|KIROCREW_CORS_ORIGINS|__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS|KIROCREW_OIDC_OWNER|KIROCREW_VITE_CACHE_DIR|PYTHONPATH|PATH)=' "$BASE_ENV" > "$ENV_FILE"
cat >> "$ENV_FILE" <<ENV
KIROCREW_PORT=$PORT
VIRTUAL_HOST=$DOMAIN
VIRTUAL_PORT=$PORT
KIROCREW_CORS_ORIGINS=https://$DOMAIN
KIROCREW_IAM_USER=$ID
ENV
chmod 600 "$ENV_FILE"

docker run -d --name "$NAME" --init --restart unless-stopped --network webproxy \
    --security-opt apparmor=unconfined --security-opt "seccomp=$R/docker/seccomp/kirocrew-seccomp.json" \
    --env-file "$ENV_FILE" -v "$VOL:/home/kirocrew" -v "$JC_DIR:/opt/jereh-cli:ro" "$IMAGE" >/dev/null
docker exec -u root "$NAME" sh -c 'for n in jc jereh jereh-cli; do printf "#!/bin/sh\nexec node /opt/jereh-cli/jereh-cli.js \"\$@\"\n" > /usr/local/bin/$n; chmod 755 /usr/local/bin/$n; done'
echo "installed jc (jereh-cli) from the host checkout"
# The dashboard terminal starts a LOGIN shell, and /etc/profile resets PATH,
# dropping the image's /opt/aidlc/bin: link aidlc where that PATH looks.
docker exec -u root "$NAME" sh -c 'command -v aidlc >/dev/null && ln -sf "$(command -v aidlc)" /usr/local/bin/aidlc' || true

if [ -d "$MODEL_DIR" ]; then
    docker exec "$NAME" mkdir -p /home/kirocrew/.semantic_search/models
    docker cp "$MODEL_DIR" "$NAME:/home/kirocrew/.semantic_search/models/"
    docker exec -u root "$NAME" chown -R kirocrew:kirocrew /home/kirocrew/.semantic_search
fi
# Same first-run defaults + reply-language steering as dev (one source: the
# blocks in dev-container-start.sh), applied once, then a restart to load them.
docker cp "$R/docker/dev-container-start.sh" "$NAME:/tmp/dev-start.sh"
docker exec "$NAME" sh -c 'for b in "^DEFAULTS_MARK=" "^LANG_STEERING="; do
    sed -n "/$b/,/^fi$/p" /tmp/dev-start.sh > /tmp/blk.sh; sh -eu /tmp/blk.sh >/dev/null; done; rm -f /tmp/blk.sh /tmp/dev-start.sh'
# Optional: the IAM id token the user signed in with (the launcher passes its
# path). Kept OUT of the environment (docker inspect would show it): a file only
# the container user can read, next to the user's other credentials.
if [ -n "${KIROCREW_IAM_ID_TOKEN_FILE:-}" ] && [ -f "$KIROCREW_IAM_ID_TOKEN_FILE" ]; then
    docker cp "$KIROCREW_IAM_ID_TOKEN_FILE" "$NAME:/home/kirocrew/.kiro/crew/iam_id_token"
    docker exec -u root "$NAME" sh -c 'chown kirocrew:kirocrew /home/kirocrew/.kiro/crew/iam_id_token && chmod 600 /home/kirocrew/.kiro/crew/iam_id_token'
    echo "stored the IAM id token in ~/.kiro/crew/iam_id_token (mode 600)"
    # And in jc's encrypted env store, where jc commands read credentials from.
    if docker exec "$NAME" sh -c 'jc env set IAM_ID_TOKEN "$(cat ~/.kiro/crew/iam_id_token)" >/dev/null'; then
        echo "stored the IAM id token in jc env as IAM_ID_TOKEN"
    else
        echo "WARNING: could not store the IAM id token in jc env"
    fi
fi
docker restart "$NAME" >/dev/null
docker exec nginx-proxy docker-gen -notify "nginx -s reload" /app/nginx.tmpl /etc/nginx/conf.d/default.conf >/dev/null 2>&1 || true
echo "started $NAME ($IMAGE): https://$DOMAIN/"
