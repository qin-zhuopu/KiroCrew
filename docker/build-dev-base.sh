#!/usr/bin/env bash
# Build docker/Dockerfile.base and push it to Harbor.
#
# Usage: docker/build-dev-base.sh [--no-push] [--arch amd64|arm64]
#
# --arch builds for another architecture through BuildKit's emulation (the
# host needs binfmt/qemu for it); default is the host's own architecture.
#
# Tags pushed (ARCH = host arch, e.g. arm64):
#   harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-<ARCH>-<YYYYMMDD>
#   harbor.jereh.cn/base/kirocrew-dev-base:3.12-trixie-<ARCH>
# docker/Dockerfile.localdev pins the dated tag; after pushing a new one,
# update BASE_IMAGE there. Run when docker/apt-packages.txt changes or to pick
# up Debian security updates.
#
# Harbor and the apt mirror are reached directly: proxy env is stripped.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

PUSH=1
ARCH=""
while [ $# -gt 0 ]; do
  case "$1" in
    --no-push) PUSH=0 ;;
    --arch) ARCH="${2:-}"; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done
if [ -z "$ARCH" ]; then
  case "$(uname -m)" in
    x86_64|amd64) ARCH=amd64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    *) echo "unsupported arch $(uname -m)" >&2; exit 2 ;;
  esac
fi
case "$ARCH" in amd64|arm64) ;; *) echo "unsupported --arch $ARCH" >&2; exit 2 ;; esac
REPO="${BASE_REPO:-harbor.jereh.cn/base/kirocrew-dev-base}"
DATE="$(TZ=Asia/Shanghai date +%Y%m%d)"
TAG_DATED="$REPO:3.12-trixie-$ARCH-$DATE"
TAG_MOVING="$REPO:3.12-trixie-$ARCH"

noproxy() { env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy "$@"; }

noproxy env DOCKER_BUILDKIT=1 docker build --platform "linux/$ARCH" -f docker/Dockerfile.base \
  -t "$TAG_DATED" -t "$TAG_MOVING" .

if [ "$PUSH" -eq 1 ]; then
  noproxy docker push "$TAG_DATED"
  noproxy docker push "$TAG_MOVING"
fi
echo "base image: $TAG_DATED"
