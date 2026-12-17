#!/bin/bash
# pool-unpack.sh — F-100 v3 M3：拉取组镜像 → digest 比对（有新版 tty 询问 [Y/n]）→ 容器内 age 解密解包 → 增量落位。
# 用法: bash tools/consume/pool-unpack.sh <组> <目录> [-k 私钥] [--tag <tag>] [--registry-base <前缀>] [--yes] [--fresh]
#   <组>    public-test / private-test / 真实组
#   <目录>  落位目录（裸仓根；已存在仓增量复用 fetch，不覆盖删除——只增不减）
#   -k      age 私钥（加密镜像必填；私钥 600 本地保存，不提交不进镜像）
#   --tag   钉版本（默认浮标 :<组>）；--registry-base 换源（如 ghcr.nju.edu.cn）；--yes 跳过更新询问
# 统计: 输出 NEW_X REUSE_X 落位统计行 + 每仓来源。
set -euo pipefail
OWNER="${OWNER:-zeek-zhao}"; IMAGE_BASE="ghcr.io/${OWNER}/manifests"
GROUP=""; DIR=""; KEY=""; TAG=""; RB=""; YES=0; FRESH=0
while [ $# -gt 0 ]; do case "$1" in
  -k) KEY="$2"; shift 2;; --tag) TAG="$2"; shift 2;; --registry-base) RB="$2"; shift 2;;
  --yes) YES=1; shift;; --fresh) FRESH=1; YES=1; shift;;
  --*) echo "未知参数 $1" >&2; exit 2;; *) if [ -z "$GROUP" ]; then GROUP="$1"; elif [ -z "$DIR" ]; then DIR="$1"; else echo "多余参数 $1" >&2; exit 2; fi; shift;;
esac; done
[ -z "$GROUP" ] || [ -z "$DIR" ] && { echo "用法: pool-unpack.sh <组> <目录> [-k 私钥] [--tag t] [--registry-base p] [--yes]" >&2; exit 2; }
if [ -n "$RB" ]; then IMG="$RB/${IMAGE_BASE#ghcr.io/}"; else IMG="$IMAGE_BASE"; fi
[ -n "$TAG" ] || TAG="$GROUP"
REF="$IMG:$TAG"

# digest 比对（远端/本地新版判断；--yes 或非 tty 自动沿用 --yes 语义）
LOCAL_DIGEST="$(docker image inspect --format '{{index .RepoDigests 0}}' "$REF" 2>/dev/null | awk -F@ '{print $2}' || true)"
echo "PULL $REF"
docker pull -q "$REF" >/dev/null
REMOTE_DIGEST="$(docker image inspect --format '{{index .RepoDigests 0}}' "$REF" | awk -F@ '{print $2}')"
if [ -n "$LOCAL_DIGEST" ] && [ "$LOCAL_DIGEST" != "$REMOTE_DIGEST" ]; then
  if [ "$YES" -eq 1 ] || [ ! -t 0 ]; then
    echo "UPDATE_DIGEST $LOCAL_DIGEST -> $REMOTE_DIGEST（自动更新）"
  else
    printf '检测到新版镜像（digest %s -> %s），更新并重新落位? [Y/n] ' "$LOCAL_DIGEST" "$REMOTE_DIGEST"
    read -r ans; case "$ans" in n|N|no|No) echo "沿用本地镜像（不重新解包落位）"; exit 0;; esac
  fi
fi

# 解密解包 + 增量落位（容器内）
if [ -z "$KEY" ]; then
  if [ "${GROUP#*-test}" != "$GROUP" ]; then
    # F-105：测试组缺省取测试镜像内置私钥（仅测试；真实组仍必须 -k）
    TEST_IMG="${TEST_IMAGE:-$IMG:test}"
    KEYTMP="$(mktemp "${TMPDIR:-/tmp}/pool-demo-key.XXXXXX")"
    CID="pool-key-extract-$$"
    docker create --name "$CID" "$TEST_IMG" >/dev/null 2>&1 || { echo "测试镜像不可用（$TEST_IMG）；demo 组请 -k 指定私钥" >&2; exit 2; }
    docker cp "$CID:/opt/keys/pool-mirror.key" "$KEYTMP" >/dev/null && docker rm -f "$CID" >/dev/null
    chmod 600 "$KEYTMP"; KEY="$KEYTMP"; trap 'rm -f "${KEYTMP:-}"' EXIT
    echo '使用测试镜像内置测试私钥（仅测试）'
  else
    echo "缺 age 私钥（-k <文件>）；镜像为整包加密，无法解包" >&2; exit 2
  fi
fi
[ -f "$KEY" ] || { echo "age 私钥不存在：$KEY" >&2; exit 2; }
chmod 600 "$KEY" 2>/dev/null || true
mkdir -p "$DIR"
KABS="$(cd "$(dirname "$KEY")" && pwd)/$(basename "$KEY")"; DABS="$(cd "$DIR" && pwd)"
docker run --rm -i \
  -v "$KABS":/run/pool.key:ro -v "$DABS":/out \
  -e UNPACK_GROUP="$GROUP" \
  "$REF" bash -s <<'UNPACK'
set -e
umask 022
git config --global --add safe.directory '*' 2>/dev/null || true
TMP=$(mktemp -d /tmp/unpack.XXXXXX)
if ! age -d -i /run/pool.key /opt/pool.tar.gz.age > "$TMP/pool.tar.gz" 2>"$TMP/age.err"; then
  echo "UNPACK_FAIL age 解密失败（私钥错误或镜像损坏）；原文: $(tail -1 "$TMP/age.err")" >&2
  exit 4
fi
tar xzf "$TMP/pool.tar.gz" -C "$TMP"
NEW=0; REUSE=0
cd "$TMP/mirror"
# F-105 布局：repos/ 裸仓逐仓增量落位（只增不减；repo --reference 需 <name>.git.git 别名符号链接）
for repo in $(find repos -name '*.git' -type d 2>/dev/null); do
  r="${repo#repos/}"
  if [ -d "/out/repos/$r" ]; then
    git -C "/out/repos/$r" remote update --prune --quiet >/dev/null 2>&1 || true   # 离线/无凭据时 fetch 失败不阻断复用
    echo "UNPACK_REUSE $r @ $(git -C "/out/repos/$r" rev-parse --short HEAD 2>/dev/null || echo '-')"
    REUSE=$((REUSE+1))
  else
    mkdir -p "/out/repos/$(dirname "$r")"
    cp -a "$repo" "/out/repos/$r"
    echo "UNPACK_NEW $r @ $(git -C "/out/repos/$r" rev-parse --short HEAD)"
    NEW=$((NEW+1))
  fi
  b="$(basename "$r")"; [ -e "/out/repos/$r.git" ] || ln -s "$b" "/out/repos/$r.git"   # repo 2.45 reference 约定：<name>.git.git（name 已含 .git）
done
# manifests 清单仓（唯一 manifest 源）：已存在→ff 增量更新；tools/README：随包刷新
if [ -d manifests ] && [ -d manifests/.git ]; then
  if [ -d "/out/manifests/.git" ]; then
    git -C /out/manifests fetch --quiet origin && git -C /out/manifests merge --ff-only --quiet FETCH_HEAD 2>/dev/null || true
    echo "UNPACK_REUSE manifests（增量 ff 更新，不覆盖）"; REUSE=$((REUSE+1))
  else
    cp -a manifests /out/manifests; echo "UNPACK_NEW manifests（清单仓本体）"; NEW=$((NEW+1))
  fi
fi
[ -d tools ] && mkdir -p /out/tools && cp -a tools/. /out/tools/
[ -f README.txt ] && cp -a README.txt /out/README.txt
rm -rf "$TMP"
echo "落位统计（$UNPACK_GROUP）: 新增 $NEW，复用 $REUSE（只增不减）"
UNPACK
echo "UNPACK_DONE $GROUP -> $DIR"
