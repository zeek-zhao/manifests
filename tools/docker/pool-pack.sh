#!/bin/bash
# pool-pack.sh — F-100 v3 M3：按组构建整包镜像（repo 镜像 → tar → age 整包加密 → docker build/push）。
# 用法: bash tools/docker/pool-pack.sh <组名> [--manifest <xml>] [--pub <公钥>] [--push] [--no-cleanup]
#   <组名>     demo-plain / demo-enc / 未来真实组
#   --manifest fixtures XML（默认 tools/docker/fixtures/default-test.xml；真实组用真仓 default.xml）
#   --pub      age 公钥文件（默认 $AGE_PUB 或 .secrets/pool-mirror.pub）
# 产物: ghcr.io/$OWNER/manifests:<组>-<YYYYMMDDHHmm> + 浮标 :<组>；digest 记 pool-digests.txt；
#       同类型保留最新 3 个版本 tag（pool-tag-cleanup.sh，默认 dry-run）。
set -euo pipefail
OWNER="${OWNER:-zeek-zhao}"; IMAGE="ghcr.io/${OWNER}/manifests"
DOCKER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$DOCKER_DIR/../.." rev-parse --show-toplevel 2>/dev/null || echo "$DOCKER_DIR/../..")"
GROUP=""; MANIFEST="$DOCKER_DIR/fixtures/default-test.xml"; PUB="${AGE_PUB:-$REPO_ROOT/.secrets/pool-mirror.pub}"; PUSH=0; CLEANUP=1
while [ $# -gt 0 ]; do case "$1" in
  --manifest) MANIFEST="$2"; shift 2;; --pub) PUB="$2"; shift 2;; --push) PUSH=1; shift;; --no-cleanup) CLEANUP=0; shift;;
  --*) echo "未知参数 $1" >&2; exit 2;; *) if [ -z "$GROUP" ]; then GROUP="$1"; shift; else echo "多余参数 $1" >&2; exit 2; fi;;
esac; done
[ -z "$GROUP" ] && { echo "用法: pool-pack.sh <组名> [--manifest xml] [--pub key] [--push] [--no-cleanup]" >&2; exit 2; }
[ -f "$MANIFEST" ] || { echo "manifest 不存在: $MANIFEST" >&2; exit 2; }
[ -f "$PUB" ] || { echo "age 公钥不存在: $PUB（age-keygen -o .secrets/pool-mirror.key && age-keygen -y .secrets/pool-mirror.key > .secrets/pool-mirror.pub）" >&2; exit 2; }
TOKEN="${GHCR_TOKEN:-${GH_PAT:-${GITHUB_TOKEN:-}}}"
ghcr_login() { [ -n "$TOKEN" ] && printf '%s' "$TOKEN" | docker login ghcr.io -u "$OWNER" --password-stdin >/dev/null 2>&1 || return 0; }

TS="$(date -u +%Y%m%d%H%M)"; TAG="$IMAGE:$GROUP-$TS"   # stamp 一律 UTC
WORK="$(mktemp -d /tmp/pool-pack-$GROUP.XXXXXX)"; trap 'rm -rf "$WORK"' EXIT

# 1) base 钉扎 digest（优先本地浮标，回退远端 pull）
BASE_REF="$IMAGE@$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE:base" 2>/dev/null | awk -F@ '{print $2}')"
if [ "${BASE_REF#*@sha256:}" = "$BASE_REF" ]; then
  docker pull -q "$IMAGE:base" >/dev/null
  BASE_REF="$IMAGE@$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE:base" | awk -F@ '{print $2}')"
fi

# 2) 组内裸仓镜像（repo sync --mirror 等价：逐仓 clone --mirror，revision 锚定）
mkdir -p "$WORK/mirror"
python3 - "$MANIFEST" "$GROUP" <<'PY' > "$WORK/projects.txt"
import sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1]); grp = sys.argv[2]
root = tree.getroot()
default_remote = (root.find('default').get('remote') if root.find('default') is not None else None) or 'origin'
remote = {r.get('name'): r.get('fetch') for r in root.iter('remote')}
for p in root.iter('project'):
    if grp in (p.get('groups') or '').split(','):
        fetch = remote[p.get('remote') or default_remote]
        print('%s\t%s\t%s' % (p.get('name'), p.get('revision') or 'refs/heads/main', fetch))
PY
while IFS=$'\t' read -r name rev fetch; do
  [ -z "$name" ] && continue
  d="$WORK/mirror/$name.git"
  AUTH=""; [ -n "$TOKEN" ] && AUTH="x-access-token:${TOKEN}@"
  git clone --mirror "${fetch}${name}" "$d" --quiet
  git -C "$d" rev-parse --verify "$rev" >/dev/null || { echo "revision 缺失 $name@$rev" >&2; exit 3; }
  echo "MIRROR_OK $name @ $(git -C "$d" rev-parse --short "$rev")"
done < "$WORK/projects.txt"

# 3) 整包 tar + age 加密
tar czf "$WORK/pool-$GROUP.tar.gz" -C "$WORK" mirror
if command -v age >/dev/null 2>&1; then
  age -r "$(cat "$PUB")" -o "$WORK/pool.tar.gz.age" "$WORK/pool-$GROUP.tar.gz"
else
  docker run --rm --user "$(id -u):$(id -g)" -v "$WORK:/w" "$IMAGE:base" age -r "$(cat "$PUB")" -o /w/pool.tar.gz.age "/w/pool-$GROUP.tar.gz"
fi
echo "PACK_OK $(du -h "$WORK/pool.tar.gz.age" | cut -f1) $GROUP（$(grep -c . "$WORK/projects.txt") 仓）"

# 4) docker build（FROM base@sha256 钉扎）
cat > "$WORK/Dockerfile" <<EOF
FROM $BASE_REF
COPY pool.tar.gz.age /opt/pool.tar.gz.age
LABEL org.opencontainers.image.title="pool-manifests-group" org.opencontainers.image.version="$GROUP-$TS"
EOF
cp "$WORK/pool.tar.gz.age" "$WORK/pool.tar.gz.age" 2>/dev/null || true
docker build -q -t "$TAG" -t "$IMAGE:$GROUP" "$WORK" >/dev/null
echo "BUILD_OK $TAG"

# 5) push + digest 记录
if [ "$PUSH" -eq 1 ]; then
  ghcr_login
  docker push "$TAG" >/dev/null && echo "PUSH_OK $TAG"
  docker push "$IMAGE:$GROUP" >/dev/null && echo "PUSH_OK $IMAGE:$GROUP"
fi
DIG="$(docker image inspect --format '{{index .RepoDigests 0}}' "$TAG" 2>/dev/null | awk -F@ '{print "@"$2}')"
[ -n "$DIG" ] && [ "$DIG" != "@" ] || DIG="local-未推送"
printf '%s\t%s\t%s\t%s\n' "$GROUP" "$GROUP-$TS" "$DIG" "$(date +%F)" >> "$REPO_ROOT/pool-digests.txt"
echo "DIGEST_RECORDED $GROUP-$TS"

# 6) 同类型清理（保留最新 3 个版本 tag；默认 dry-run）
if [ "$CLEANUP" -eq 1 ]; then bash "$DOCKER_DIR/pool-tag-cleanup.sh" "$GROUP"; fi
echo "PACK_DONE $GROUP"
