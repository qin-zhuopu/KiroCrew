#!/usr/bin/env bash
# Cache the locked build dependencies into the build context (dist/) so
# docker/Dockerfile.localdev builds with no public egress.
#
# Reads the locked versions from docker/versions.env, fetches each artifact
# from its intranet/mirror source, verifies it, and lays it out under dist/:
#
#   dist/kirocli-bin/<arch>/  kiro-cli, kiro-cli-chat, kiro-cli-term, version
#   dist/node-cache/          node-v<ver>-linux-<arch>.tar.xz  (+ .sha256)
#   dist/aidlc-cache/         offline aidlc release assets (binary per arch)
#
# <arch> is amd64 or arm64; cache both by running the script once per arch.
#
# The MinIO aidlc release has no linux-x64 binary. For amd64, build one from
# the release's source commit (sourceDigest in version.json) and pass it as
# AIDLC_LOCAL_BINARY=<path>. It is stored with its own .sha256 sidecar and
# marked local; the official checksums.txt is left as published.
#
# jereh-cli is NOT cached as a file: the image installs it at build time from
# the intranet Nexus npm group. This script only verifies the locked version
# resolves there, so a version bump fails fast here rather than mid-build.
#
# Idempotent: an artifact already present at the locked version is left alone
# unless --force is given.
#
# Usage:
#   docker/cache-build-deps.sh [--force] [--arch amd64|arm64]
#
# Network: this is the ONLY step that reaches the network. kiro-cli comes from
# AWS through the proxy (set KIROCLI_PROXY, default 172.24.0.5:3128);
# everything else is intranet/domestic-mirror and MUST be fetched direct (the
# proxy would break intranet hosts — see infra conventions). We strip proxy
# env for the non-AWS fetches explicitly.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$REPO_ROOT/dist"
VERSIONS_FILE="$REPO_ROOT/docker/versions.env"

FORCE=0
ARCH=""
while [ $# -gt 0 ]; do
  case "$1" in
    --force) FORCE=1 ;;
    --arch) ARCH="${2:-}"; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done

# Host arch -> the naming each source uses.
if [ -z "$ARCH" ]; then
  case "$(uname -m)" in
    x86_64|amd64) ARCH=amd64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    *) echo "unsupported host arch $(uname -m); pass --arch" >&2; exit 2 ;;
  esac
fi
case "$ARCH" in
  amd64) KIRO_ARCH=x86_64; NODE_ARCH=x64 ;;
  arm64) KIRO_ARCH=aarch64; NODE_ARCH=arm64 ;;
  *) echo "unsupported --arch $ARCH" >&2; exit 2 ;;
esac

# shellcheck disable=SC1090
. "$VERSIONS_FILE"

# Two intranet proxies can reach AWS; both are "sometimes fast, sometimes
# slow" (see kiro-launch-with-proxy). 172.24.0.5:3128 measured faster for the
# ~150MB kiro-cli zip, so default to it; override with KIROCLI_PROXY.
KIROCLI_PROXY="${KIROCLI_PROXY:-http://172.24.0.5:3128}"
NODE_MIRROR="${NODE_MIRROR:-https://mirrors.aliyun.com/nodejs-release}"
AIDLC_BASE_URL="${AIDLC_BASE_URL:-https://minio-api.jereh.cn/base/citizen/aidlc}"
NEXUS_NPM="${NEXUS_NPM:-http://10.1.7.49:8081/repository/npm-public}"

# curl with NO proxy (intranet/domestic mirrors must be direct).
dcurl() { env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy curl "$@"; }
# curl THROUGH the AWS proxy (kiro-cli only).
pcurl() { curl -x "$KIROCLI_PROXY" "$@"; }

log() { printf '[cache] %s\n' "$*" >&2; }

# ─────────────────────────────────────────────────────────────────────────
# kiro-cli  (AWS, via proxy, sha256-verified fail-closed)
# ─────────────────────────────────────────────────────────────────────────
cache_kirocli() {
  local dir="$DIST/kirocli-bin/$ARCH"
  if [ "$FORCE" -eq 0 ] && [ -f "$dir/version" ] && [ "$(cat "$dir/version")" = "$KIRO_CLI_VERSION" ] \
      && [ -x "$dir/kiro-cli" ]; then
    log "kiro-cli $KIRO_CLI_VERSION already cached — skip (use --force to refetch)"
    return 0
  fi
  log "fetching kiro-cli $KIRO_CLI_VERSION ($KIRO_ARCH) from AWS via $KIROCLI_PROXY"
  local tmp; tmp="$(mktemp -d)"
  # shellcheck disable=SC2064  # expand now: $tmp is local and gone at RETURN
  trap "rm -rf '$tmp'" RETURN
  pcurl --proto '=https' --tlsv1.2 -fsSL -m 60 \
    "https://desktop-release.q.us-east-1.amazonaws.com/latest/manifest.json" \
    -o "$tmp/manifest.json"
  local resolved
  resolved="$(python3 -c 'import json;print(json.load(open("'"$tmp"'/manifest.json"))["version"])')"
  if [ "$resolved" != "$KIRO_CLI_VERSION" ]; then
    echo "[cache] ERROR: versions.env pins kiro-cli $KIRO_CLI_VERSION but AWS latest is $resolved." >&2
    echo "[cache] Update KIRO_CLI_VERSION in docker/versions.env to $resolved, or pin an older build." >&2
    return 1
  fi
  local sha
  sha="$(KIRO_ARCH="$KIRO_ARCH" python3 -c 'import json,os;m=json.load(open("'"$tmp"'/manifest.json"));a=os.environ["KIRO_ARCH"];print(next(p["sha256"] for p in m["packages"] if p["fileType"]=="zip" and p["architecture"]==a and "musl" not in p["download"]))')"
  pcurl --proto '=https' --tlsv1.2 -fsSL -m 900 \
    "https://desktop-release.q.us-east-1.amazonaws.com/${resolved}/kirocli-${KIRO_ARCH}-linux.zip" \
    -o "$tmp/kirocli.zip"
  echo "${sha}  $tmp/kirocli.zip" | sha256sum -c -
  unzip -q "$tmp/kirocli.zip" -d "$tmp"
  mkdir -p "$dir"
  # The zip lays out kirocli/bin/{kiro-cli,kiro-cli-chat,kiro-cli-term}; find
  # the binaries instead of hardcoding the depth.
  local binsrc
  binsrc="$(dirname "$(find "$tmp/kirocli" -name kiro-cli -type f | head -1)")"
  [ -f "$binsrc/kiro-cli" ] || { echo "[cache] ERROR: kiro-cli not found in zip" >&2; return 1; }
  cp "$binsrc/kiro-cli" "$binsrc/kiro-cli-chat" "$binsrc/kiro-cli-term" "$dir/"
  chmod +x "$dir/kiro-cli" "$dir/kiro-cli-chat" "$dir/kiro-cli-term"
  printf '%s\n' "$resolved" > "$dir/version"
  log "kiro-cli $resolved cached -> $dir"
}

# ─────────────────────────────────────────────────────────────────────────
# node  (aliyun mirror, sha256-verified from the mirror's SHASUMS256.txt)
# ─────────────────────────────────────────────────────────────────────────
cache_node() {
  local dir="$DIST/node-cache"
  local tar="node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.xz"
  if [ "$FORCE" -eq 0 ] && [ -f "$dir/$tar" ] && [ -f "$dir/$tar.sha256" ]; then
    if (cd "$dir" && sha256sum -c "$tar.sha256" >/dev/null 2>&1); then
      log "node $NODE_VERSION ($NODE_ARCH) already cached — skip"
      return 0
    fi
  fi
  log "fetching node v$NODE_VERSION ($NODE_ARCH) from $NODE_MIRROR"
  mkdir -p "$dir"
  local base="$NODE_MIRROR/v${NODE_VERSION}"
  dcurl -fsSL -m 180 "$base/$tar" -o "$dir/$tar"
  # SHASUMS256.txt lists every artifact for the release; grab our line.
  local sums; sums="$(mktemp)"
  dcurl -fsSL -m 30 "$base/SHASUMS256.txt" -o "$sums"
  local expected
  expected="$(grep "  $tar\$" "$sums" | awk '{print $1}')"
  rm -f "$sums"
  if [ -z "$expected" ]; then
    echo "[cache] ERROR: no checksum for $tar in SHASUMS256.txt" >&2
    return 1
  fi
  echo "${expected}  $tar" > "$dir/$tar.sha256"
  (cd "$dir" && sha256sum -c "$tar.sha256")
  log "node v$NODE_VERSION cached -> $dir/$tar"
}

# ─────────────────────────────────────────────────────────────────────────
# aidlc  (intranet MinIO — download the offline release bundle for THIS arch)
# ─────────────────────────────────────────────────────────────────────────
cache_aidlc() {
  local dir="$DIST/aidlc-cache"
  local rel="$AIDLC_BASE_URL/download/v${AIDLC_VERSION}"
  local runtime="aidlc-runtime-${AIDLC_VERSION}.tar.gz"
  local binary="aidlc-linux-${NODE_ARCH}"
  if [ "$FORCE" -eq 0 ] && [ -z "${AIDLC_LOCAL_BINARY:-}" ] && [ -f "$dir/checksums.txt" ] \
      && [ -f "$dir/$runtime" ] && [ -f "$dir/$binary" ] && [ -f "$dir/install.sh" ] \
      && grep -q "\"version\": \"$AIDLC_VERSION\"" "$dir/version.json"; then
    log "aidlc $AIDLC_VERSION ($NODE_ARCH) already cached — skip"
    return 0
  fi
  log "fetching aidlc $AIDLC_VERSION offline bundle from $AIDLC_BASE_URL"
  mkdir -p "$dir"
  # Metadata the installer needs in offline (--from) mode.
  for f in version.json checksums.txt aidlc-release.intoto.jsonl; do
    dcurl -fsSL -m 60 "$rel/$f" -o "$dir/$f"
  done
  # The runtime tarball, the per-arch binary, and install.sh (offline --from
  # mode expects all three in one directory).
  dcurl -fsSL -m 180 "$rel/$runtime" -o "$dir/$runtime"
  dcurl -fsSL -m 60 "$rel/install.sh" -o "$dir/install.sh"
  (cd "$dir" && for a in "$runtime" install.sh; do
    grep "  $a\$" checksums.txt | sha256sum -c -
  done)
  if grep -q "  $binary\$" "$dir/checksums.txt"; then
    dcurl -fsSL -m 300 "$rel/$binary" -o "$dir/$binary"
    (cd "$dir" && grep "  $binary\$" checksums.txt | sha256sum -c -)
    rm -f "$dir/$binary.sha256"
  elif [ -n "${AIDLC_LOCAL_BINARY:-}" ]; then
    file "$AIDLC_LOCAL_BINARY" | grep -q "ELF 64-bit" || { echo "[cache] ERROR: $AIDLC_LOCAL_BINARY is not a Linux binary" >&2; return 1; }
    cp "$AIDLC_LOCAL_BINARY" "$dir/$binary"
    (cd "$dir" && sha256sum "$binary" > "$binary.sha256")
    log "aidlc $binary is NOT in the published release; using the local build $AIDLC_LOCAL_BINARY"
  else
    echo "[cache] ERROR: the aidlc $AIDLC_VERSION release has no $binary." >&2
    echo "[cache] Build it from the release source commit (sourceDigest in version.json):" >&2
    echo "[cache]   AIDLC_BUILD_VERSION=$AIDLC_VERSION bun scripts/build-binaries.ts --target bun-linux-${NODE_ARCH}" >&2
    echo "[cache] then re-run with AIDLC_LOCAL_BINARY=<path to the built aidlc>." >&2
    return 1
  fi
  log "aidlc $AIDLC_VERSION cached -> $dir"
}

# ─────────────────────────────────────────────────────────────────────────
# jereh-cli  (verify the locked version resolves on the intranet Nexus npm
#             group; the image installs it at build time, nothing cached here)
# ─────────────────────────────────────────────────────────────────────────
verify_jereh_cli() {
  log "verifying jereh-cli $JEREH_CLI_VERSION on $NEXUS_NPM"
  local ok
  ok="$(dcurl -fsSL -m 20 "$NEXUS_NPM/@jereh%2fjereh-cli" 2>/dev/null \
    | python3 -c 'import sys,json;d=json.load(sys.stdin);print("yes" if "'"$JEREH_CLI_VERSION"'" in (d.get("versions") or {}) else "no")' 2>/dev/null || echo err)"
  if [ "$ok" != "yes" ]; then
    echo "[cache] ERROR: jereh-cli $JEREH_CLI_VERSION not found on the Nexus npm group ($ok)." >&2
    return 1
  fi
  log "jereh-cli $JEREH_CLI_VERSION resolves on Nexus"
}

main() {
  log "arch=$ARCH  versions: kiro-cli=$KIRO_CLI_VERSION node=$NODE_VERSION aidlc=$AIDLC_VERSION jereh-cli=$JEREH_CLI_VERSION"
  cache_kirocli
  cache_node
  cache_aidlc
  verify_jereh_cli
  echo
  log "DONE. Cached under dist/ for arch=$ARCH:"
  { cat "$DIST/kirocli-bin/$ARCH/version" 2>/dev/null | sed 's/^/  kiro-cli  /'; } || true
  ls -1 "$DIST/node-cache" 2>/dev/null | sed 's/^/  node      /' || true
  ls -1 "$DIST/aidlc-cache" 2>/dev/null | sed 's/^/  aidlc     /' || true
  log "jereh-cli $JEREH_CLI_VERSION will be installed from Nexus at build time."
}

main
