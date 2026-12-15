#!/bin/bash
# build-test.sh — F-100b：构建测试镜像（base + 内置 demo 私钥，见 Dockerfile.test）。
# 用法: bash tools/docker/build-test.sh [--base <镜像引用>] [--push]
#   默认 base 取 ghcr.io/$OWNER/manifests:base（本地无则拉取）；
#   产出 <image>:test-<YYYYMMDDHHmm> + 浮标 :test；公钥可 docker run --rm <test> cat /opt/keys/pool-mirror.pub 取出。
# ⚠ 仅测试链路（demo-plain/demo-enc）；真实组绝不使用内置私钥。
set -euo pipefail
OWNER="${OWNER:-zeek-zhao}"; IMAGE="ghcr.io/${OWNER}/manifests"
BASE_REF="$IMAGE:base"; PUSH=0
while [ $# -gt 0 ]; do case "$1" in
  --base) BASE_REF="$2"; shift 2;; --push) PUSH=1; shift;; *) echo "未知参数 $1" >&2; exit 2;; esac; done
docker image inspect "$BASE_REF" >/dev/null 2>&1 || docker pull -q "$BASE_REF" >/dev/null
TS="$(date +%Y%m%d%H%M)"; CTX="$(mktemp -d)"
trap 'rm -rf "$CTX"' EXIT
cp "$(dirname "$0")/Dockerfile.test" "$CTX/Dockerfile"
cp "$(dirname "$0")/fixtures/default-test.xml" "$CTX/default-test.xml"
cp "$(dirname "$0")/demo_filter.py" "$CTX/demo_filter.py"
docker build -q --build-arg BASE_IMAGE="$BASE_REF" -t "$IMAGE:test-$TS" -t "$IMAGE:test" "$CTX" >/dev/null
PUB="$(docker run --rm "$IMAGE:test" cat /opt/keys/pool-mirror.pub)"
echo "BUILD_OK $IMAGE:test-$TS"
printf 'test\ttest-%s\t%s\t%s\n' "$TS" "$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE:test" 2>/dev/null | awk -F@ '{print $2}' || echo local)" "$(date +%F)" >> "$(git rev-parse --show-toplevel 2>/dev/null || echo .)/pool-digests.txt"
if [ "$PUSH" -eq 1 ]; then
  ghcr_login() { [ -n "${GH_PAT:-}" ] && printf '%s' "$GH_PAT" | docker login ghcr.io -u "$OWNER" --password-stdin >/dev/null 2>&1 || docker login ghcr.io -u "$OWNER" --password-stdin >/dev/null; }
  ghcr_login; docker push "$IMAGE:test-$TS" >/dev/null && echo "PUSH_OK $IMAGE:test-$TS"; docker push "$IMAGE:test" >/dev/null && echo "PUSH_OK $IMAGE:test"
fi
echo "DEMO_PUB=$PUB"
