#!/bin/sh
# [LOCAL] One-shot production release for the aicoding containers.
#
#   docker/release-prod.sh [工号...]
#
# Runs the whole chain that ships a code change to the running production
# containers, in order, stopping at the first failure:
#
#   1. Preflight   — on the release branch, working tree clean, pushed to
#                    bitbucket. (Commit/push your code BEFORE running this.)
#   2. jc dev      — if ~/repo/jc/jereh-cli has an unpublished commit on its
#                    branch, publish a fresh @jereh/jereh-cli dev build so the
#                    image picks it up. Skipped when jc is already published.
#   3. Build image — vite build → copy dist → wheel → docker build, tagged
#                    v0.9.<N> / -arm64 / -<短sha> (N = Harbor max + 1).
#   4. Push Harbor — push all three tags, then verify via the Harbor API.
#   5. Git tag     — tag the same commit v0.9.<N> and push to bitbucket.
#   6. Recreate    — docker rm -f + prod-user-container.sh for each 工号
#                    (data volume kept), then verify domain 200 + in-container
#                    jc version.
#
# Defaults to recreating every running aicoding-<digits> prod container. Pass
# 工号 args to limit it. Dev containers (aicoding-dev-*) are never touched.
#
# This is the EFFICIENT lane: it does NOT run scripts/publish-cli.js's heavy
# release gates (force-master, git tag to origin, npm pack smoke) for the jc dev
# publish — a dev dist-tag bump does not need them. See release-prod.md for why.
set -eu

# ── Fixed facts (match .kiro/steering/kirocrew-dev-containers.md) ───────────
R="$(cd "$(dirname "$0")/.." && pwd)"
JC_REPO="${JC_REPO:-$HOME/repo/jc/jereh-cli}"
RELEASE_BRANCH="${RELEASE_BRANCH:-release/v0.9.0}"
BITBUCKET_REMOTE="${BITBUCKET_REMOTE:-bitbucket}"
IMAGE_REPO="harbor.jereh.cn/base/kirocrew"
HARBOR_ARTIFACTS_API="https://harbor.jereh.cn/api/v2.0/projects/base/repositories/kirocrew/artifacts?with_tag=true&page_size=100"
NPM_PUBLIC="https://nexus.jereh.cn/repository/npm-public/"

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
die() { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# Harbor basic-auth header from ~/.docker/config.json (no secret on the CLI).
harbor_auth() {
    python3 -c "import json;c=json.load(open('$HOME/.docker/config.json'));print('authorization: Basic '+c['auths']['harbor.jereh.cn']['auth'])"
}

# Strip the proxy so intranet registries resolve directly (infra rule).
noproxy() { env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy "$@"; }

cd "$R"

# ── 1. Preflight ────────────────────────────────────────────────────────────
say "1/6 Preflight"
branch="$(git rev-parse --abbrev-ref HEAD)"
[ "$branch" = "$RELEASE_BRANCH" ] || die "on '$branch', release only from '$RELEASE_BRANCH' (git switch $RELEASE_BRANCH)"
[ -z "$(git status --porcelain)" ] || die "working tree not clean — commit or stash before releasing"
git fetch "$BITBUCKET_REMOTE" "$RELEASE_BRANCH" >/dev/null 2>&1 || true
if [ -n "$(git log "$BITBUCKET_REMOTE/$RELEASE_BRANCH..HEAD" --oneline 2>/dev/null)" ]; then
    die "local commits not on $BITBUCKET_REMOTE/$RELEASE_BRANCH — git push $BITBUCKET_REMOTE $RELEASE_BRANCH first"
fi
SHA="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
echo "release branch clean and pushed; HEAD=$SHORT"

# ── 2. jc dev publish (only if there is something unpublished) ───────────────
say "2/6 jc dev publish"
if [ -d "$JC_REPO" ]; then
    (
        cd "$JC_REPO"
        pkg_ver="$(node -e "console.log(require('./package.json').version)")"
        pub_ver="$(noproxy npm dist-tag ls @jereh/jereh-cli --registry "$NPM_PUBLIC" 2>/dev/null | sed -n 's/^dev: //p')"
        jc_branch="$(git rev-parse --abbrev-ref HEAD)"
        ahead="$(git log "origin/$jc_branch..HEAD" --oneline 2>/dev/null | wc -l | tr -d ' ')"
        if [ "$pkg_ver" = "$pub_ver" ] && [ "$ahead" = "0" ]; then
            echo "jc already published: dev=$pub_ver, branch $jc_branch not ahead — skip"
        else
            echo "jc needs publishing (pkg=$pkg_ver published=$pub_ver, $ahead commit(s) ahead)"
            [ -z "$(git status --porcelain --untracked-files=no)" ] || die "jc working tree dirty — commit jc changes first"
            npm version prerelease --preid dev --no-git-tag-version >/dev/null
            new_ver="$(node -e "console.log(require('./package.json').version)")"
            echo "bumped jc to $new_ver; building…"
            node build.js >/dev/null
            [ "$(node dist/jereh-cli.js --version)" = "$new_ver" ] || die "jc build version mismatch"
            noproxy npm publish --tag dev >/dev/null
            JC_ALLOW_MAIN=1 git commit -am "release: jc dev $new_ver" >/dev/null 2>&1 || true
            git push origin "$jc_branch" >/dev/null 2>&1 || echo "WARN: jc push failed — push $jc_branch manually"
            echo "jc dev published: $new_ver"
        fi
    )
else
    echo "jc repo not at $JC_REPO — skip (set JC_REPO=… to enable)"
fi

# ── 3. Build image (N = Harbor max + 1) ──────────────────────────────────────
say "3/6 Build image"
maxN="$(noproxy curl -s "$HARBOR_ARTIFACTS_API" -H "$(harbor_auth)" \
    | python3 -c "import sys,json,re;d=json.load(sys.stdin);ns=[int(m.group(1)) for a in d for t in (a.get('tags') or []) if (m:=re.fullmatch(r'v0\.9\.(\d+)',t['name']))];print(max(ns) if ns else -1)")"
[ "$maxN" -ge 0 ] 2>/dev/null || die "could not read Harbor tags (check ~/.docker/config.json auth)"
N=$((maxN + 1))
VERSION="v0.9.$N"
echo "next version: $VERSION (Harbor max was v0.9.$maxN)"
[ -n "$(ls "$R"/dist/kirocli-bin/*/kiro-cli 2>/dev/null)" ] || die "dist/kirocli-bin missing — run docker/cache-build-deps.sh"

( cd website && npx vite build >/dev/null )
rm -rf src/kiro_crew/static/dist && cp -r website/dist src/kiro_crew/static/dist
[ -f src/kiro_crew/static/dist/index.html ] || die "frontend dist copy failed"
rm -f dist/*.whl
.venv/bin/python -m build --wheel --no-isolation >/dev/null
whl_count="$(ls dist/*.whl 2>/dev/null | wc -l | tr -d ' ')"
[ "$whl_count" = "1" ] || die "dist/ must hold exactly one wheel (found $whl_count)"
echo "wheel built; docker build $VERSION…"
noproxy docker build -f docker/Dockerfile.localdev \
    --build-arg KIROCREW_VERSION="$VERSION" --build-arg VCS_REF="$SHA" \
    -t "$IMAGE_REPO:$VERSION" -t "$IMAGE_REPO:$VERSION-arm64" -t "$IMAGE_REPO:$VERSION-$SHORT" .
img_jc="$(noproxy docker run --rm --entrypoint jc "$IMAGE_REPO:$VERSION" --version 2>/dev/null | tail -1)"
echo "image built; in-image jc = $img_jc"

# ── 4. Push Harbor + verify ──────────────────────────────────────────────────
say "4/6 Push Harbor"
for tag in "$VERSION" "$VERSION-arm64" "$VERSION-$SHORT"; do
    noproxy docker push "$IMAGE_REPO:$tag" >/dev/null
    echo "pushed $tag"
done
present="$(noproxy curl -s "$HARBOR_ARTIFACTS_API" -H "$(harbor_auth)" \
    | python3 -c "import sys,json;d=json.load(sys.stdin);ts={t['name'] for a in d for t in (a.get('tags') or [])};import sys as s;want={'$VERSION','$VERSION-arm64','$VERSION-$SHORT'};print('OK' if want<=ts else 'MISSING '+','.join(sorted(want-ts)))")"
[ "$present" = "OK" ] || die "Harbor verify failed: $present"
echo "all three tags present on Harbor"

# ── 5. Git tag the release commit ────────────────────────────────────────────
say "5/6 Git tag"
if git rev-parse "$VERSION" >/dev/null 2>&1; then
    echo "git tag $VERSION already exists — skip"
else
    git tag "$VERSION" "$SHA"
    git push "$BITBUCKET_REMOTE" "$VERSION" >/dev/null 2>&1 || echo "WARN: tag push failed — push $VERSION manually"
    echo "tagged $VERSION and pushed"
fi

# ── 6. Recreate production containers ────────────────────────────────────────
say "6/6 Recreate production containers"
if [ "$#" -gt 0 ]; then
    IDS="$*"
else
    IDS="$(docker ps --format '{{.Names}}' | sed -n 's/^aicoding-\([0-9][0-9]*\)$/\1/p' | tr '\n' ' ')"
fi
[ -n "${IDS% }" ] || die "no aicoding-<digits> prod containers running and no 工号 given"
echo "targets: $IDS"
for id in $IDS; do
    say "recreate aicoding-$id → $VERSION"
    docker rm -f "aicoding-$id" >/dev/null 2>&1 || true
    docker/prod-user-container.sh "$id" "$IMAGE_REPO:$VERSION"
done

say "Verify"
sleep 30
for id in $IDS; do
    img="$(docker inspect "aicoding-$id" --format '{{.Config.Image}}' 2>/dev/null || echo '?')"
    code="$(noproxy curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "https://aicoding-$id.gb10.jereh-pe.cn/" 2>/dev/null || echo '?')"
    jcver="$(docker exec "aicoding-$id" jc --version 2>/dev/null | tail -1 || echo '?')"
    printf '  aicoding-%s  image=%s  http=%s  jc=%s\n' "$id" "$img" "$code" "$jcver"
done

say "Done: $VERSION shipped to [$IDS]"
echo "Full smoke (optional): docker/dev-smoke-cdp.py <工号> --prefix aicoding --container aicoding-<工号>"
