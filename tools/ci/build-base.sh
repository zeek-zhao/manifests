#!/bin/bash
# build-base.sh — F-100 v3 M1：基础镜像构建/复用判定（哈希一致 SKIP）。
# 用法: bash tools/ci/build-base.sh [--push] [--force]
# 环境变量: OWNER(默认 zeek-zhao)；GHCR 凭证取 GHCR_TOKEN / GH_PAT / GITHUB_TOKEN 之一。
set -euo pipefail
DOCKER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../docker" && pwd)"
PUSH=0; FORCE=0
for a in "$@"; do case "$a" in --push) PUSH=1;; --force) FORCE=1;; *) echo "未知参数 $a" >&2; exit 2;; esac; done
OWNER="${OWNER:-zeek-zhao}"; IMAGE="ghcr.io/${OWNER}/manifests"
REPO_ROOT="$(git -C "$DOCKER_DIR/.." rev-parse --show-toplevel 2>/dev/null || echo "$DOCKER_DIR/..")"

# ---- 凭证 ----
TOKEN="${GHCR_TOKEN:-${GH_PAT:-${GITHUB_TOKEN:-}}}"
ghcr_login() { [ -n "$TOKEN" ] && printf '%s' "$TOKEN" | docker login ghcr.io -u "$OWNER" --password-stdin >/dev/null 2>&1 || return 0; }

# ---- 哈希（Dockerfile.base + pool-base-info + 工具清单）----
HASH_INPUT="$(cat "$DOCKER_DIR/Dockerfile.base" "$DOCKER_DIR/pool-base-info"; echo "age=1.2.1;repo=launcher;ubuntu=24.04")"
BASE_VERSION="$(printf '%s' "$HASH_INPUT" | sha256sum | cut -c1-12)"
echo "base 版本哈希: $BASE_VERSION"

# ---- 远端最新 base 的 annotation 比对 ----
remote_label() {
  local manifest
  manifest=$(docker manifest inspect "$IMAGE:base" 2>/dev/null || true)
  [ -z "$manifest" ] && return 0
  printf '%s' "$manifest" | jq -r '.config // empty | .["org.opencontainers.image.version"] // empty' 2>/dev/null || true
}
SKIP=0
if [ "$FORCE" -ne 1 ]; then
  RL="$(remote_label)"; RL="${RL:-}"
  # docker manifest inspect 可能不含 config 字段——回退 docker pull 浮标后 inspect
  if [ -z "$RL" ]; then
    if docker pull -q "$IMAGE:base" >/dev/null 2>&1; then
      RL="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$IMAGE:base" 2>/dev/null || true)"
    fi
  fi
  if [ "$RL" = "$BASE_VERSION" ]; then SKIP=1; echo "SKIP base 重建（哈希一致 $BASE_VERSION）"; fi
fi
if [ "$SKIP" -ne 1 ]; then
  # 本地已有同版本镜像时同样跳过（本地迭代不发版）
  for img in $(docker images --format '{{.Repository}}:{{.Tag}}' "$IMAGE" 2>/dev/null | grep -E ':base(-[0-9]+)?$' || true); do
    L="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$img" 2>/dev/null || true)"
    if [ "$L" = "$BASE_VERSION" ]; then SKIP=1; echo "SKIP base 重建（本地已有 $img @ $BASE_VERSION）"; fi
  done
fi

if [ "$SKIP" -ne 1 ]; then
  TS="$(date +%Y%m%d%H%M)"; TAG_BASE="$IMAGE:base-$TS"
  CTX="$(mktemp -d /tmp/pool-base-ctx.XXXXXX)"
  trap 'rm -rf "$CTX"' EXIT
  cp "$DOCKER_DIR/Dockerfile.base" "$CTX/Dockerfile"
  cp "$DOCKER_DIR/pool-base-info" "$CTX/pool-base-info"
  sed -i "s/__BASE_VERSION__/$BASE_VERSION/" "$CTX/Dockerfile"
  # manifests.git 裸仓快照（CI 每次现产；本地复用 /tmp 缓存 1 小时）
  SNAP_CACHE=/tmp/pool-manifests-snapshot.git
  if [ -d "$SNAP_CACHE" ] && [ -z "$(find "$SNAP_CACHE" -mmin -60 2>/dev/null | head -1)" ]; then SNAP_CACHE=""; fi
  SRC="${SNAP_CACHE:-$CTX/manifests.git}"
  if [ -d "$SRC" ] && git -C "$SRC" rev-parse --is-bare-repository >/dev/null 2>&1; then
    git -C "$SRC" fetch --all --prune --quiet >/dev/null 2>&1 || true
  else
    AUTH=""; [ -n "$TOKEN" ] && AUTH="x-access-token:${TOKEN}@"
    rm -rf "$SRC"
    git clone --mirror "https://${AUTH}github.com/${OWNER}/manifests.git" "$SRC" --quiet
  fi
  cp -a "$SRC" "$CTX/manifests.git"
  echo "构建 $TAG_BASE ...（manifests.git @ $(git -C "$CTX/manifests.git" rev-parse --short HEAD)）"
  docker build -q -t "$TAG_BASE" -t "$IMAGE:base" "$CTX" >/dev/null
  echo "BUILD_OK $TAG_BASE"
  if [ "$PUSH" -eq 1 ]; then
    ghcr_login; docker push "$TAG_BASE" >/dev/null && echo "PUSH_OK $TAG_BASE"; docker push "$IMAGE:base" >/dev/null && echo "PUSH_OK $IMAGE:base"
  fi
  printf 'base\t%s\t%s\t%s\n' "base-$TS" "$BASE_VERSION" "$(date +%F)" >> "$REPO_ROOT/pool-digests.txt"
  echo "DIGEST_RECORDED base-$TS"
fi
echo "BASE_VERSION=$BASE_VERSION"
