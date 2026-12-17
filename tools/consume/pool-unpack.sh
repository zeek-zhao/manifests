#!/bin/bash
# pool-unpack.sh — F-100 v3 M3：拉取组镜像 → digest 比对（有新版 tty 询问 [Y/n]）→ 容器内 age 解密解包 → 增量落位。
# 用法: bash tools/consume/pool-unpack.sh <组> <目录> [-k 私钥] [--tag <tag>] [--registry-base <前缀>] [--yes] [--fresh]
#   <组>    public-test / private-test / 真实组
#   <目录>  落位目录（裸仓根；已存在仓增量复用 fetch，不覆盖删除——只增不减）
#   -k      age 私钥（加密镜像必填；私钥 600 本地保存，不提交不进镜像）
#   --tag   钉版本（默认浮标 :<组>）；--registry-base 换源（如 ghcr.nju.edu.cn）；--yes 跳过更新询问
# 统计: 输出 NEW_X REUSE_X 落位统计行 + 每仓来源；落位根写 pool-landing.json（F-106 LEDGER，
# groups→{tag,digest,last_at,repos} 幂等合并，同组更新不删他组）。
# F-106：容器进程=宿主 uid:gid 直通（--user + HOME=/tmp，不 root 不 chown）；挂载路径字面一致。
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
    echo '使用测试镜像内置 demo 私钥（仅测试）'
  else
    echo "缺 age 私钥（-k <文件>）；镜像为整包加密，无法解包" >&2; exit 2
  fi
fi
[ -f "$KEY" ] || { echo "age 私钥不存在：$KEY" >&2; exit 2; }
chmod 600 "$KEY" 2>/dev/null || true
mkdir -p "$DIR"
KABS="$(cd "$(dirname "$KEY")" && pwd)/$(basename "$KEY")"; DABS="$(cd "$DIR" && pwd)"
docker run --rm -i \
  --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$KABS":/run/pool.key:ro -v "$DABS:$DABS" -w "$DABS" \
  -e UNPACK_GROUP="$GROUP" -e UNPACK_OUT="$DABS" \
  "$REF" bash -s <<'UNPACK'
set -e
umask 022
git config --global --add safe.directory '*' 2>/dev/null || true
OUT="$UNPACK_OUT"
TMP=$(mktemp -d /tmp/unpack.XXXXXX)
if ! age -d -i /run/pool.key /opt/pool.tar.gz.age > "$TMP/pool.tar.gz" 2>"$TMP/age.err"; then
  echo "UNPACK_FAIL age 解密失败（私钥错误或镜像损坏）；原文: $(tail -1 "$TMP/age.err")" >&2
  exit 4
fi
tar xzf "$TMP/pool.tar.gz" -C "$TMP"
NEW=0; REUSE=0
cd "$TMP/mirror"
# F-105/F-106 布局：repos/ 裸仓逐仓增量落位（只增不减；落位根=宿主字面路径）
for repo in $(find repos -name '*.git' -type d 2>/dev/null | sed 's#^repos/##'); do
  DEST="$OUT/repos/$repo"
  if [ -d "$DEST" ]; then
    git -C "$DEST" remote update --prune --quiet >/dev/null 2>&1 || true   # 离线/无凭据时 fetch 失败不阻断复用
    echo "UNPACK_REUSE $repo @ $(git -C "$DEST" rev-parse --short HEAD 2>/dev/null || echo '-')"
    REUSE=$((REUSE+1))
  else
    mkdir -p "$OUT/repos/$(dirname "$repo")"
    cp -a "repos/$repo" "$DEST"
    echo "UNPACK_NEW $repo @ $(git -C "$DEST" rev-parse --short HEAD)"
    NEW=$((NEW+1))
  fi
  b="$(basename "$DEST")"; [ -e "$DEST.git" ] || ln -s "$b" "$DEST.git"   # repo 2.45 reference 约定：<name>.git.git（name 已含 .git）
done
# repo --reference 兼容链接（幂等补建，旧镜像也补）：<ref>/<manifest-name>.git → <owner>/<repo>.git
( cd "$OUT/repos" 2>/dev/null && find . -type d -name '*.git' | while read -r g; do
    case "$g" in *.git.git) continue ;; esac
    ln -sfn "$(basename "$g")" "${g}.git"
  done )
# manifests 清单仓（唯一 manifest 源）：已存在→ff 增量更新；tools/README：随包刷新
if [ -d manifests ] && [ -d manifests/.git ]; then
  if [ -d "$OUT/manifests/.git" ]; then
    git -C "$OUT/manifests" fetch --quiet origin && git -C "$OUT/manifests" merge --ff-only --quiet FETCH_HEAD 2>/dev/null || true
    echo "UNPACK_REUSE manifests（增量 ff 更新，不覆盖）"; REUSE=$((REUSE+1))
  else
    cp -a manifests "$OUT/manifests"; echo "UNPACK_NEW manifests（清单仓本体）"; NEW=$((NEW+1))
  fi
fi
[ -d tools ] && mkdir -p "$OUT/tools" && cp -a tools/. "$OUT/tools/"
[ -f README.txt ] && cp -a README.txt "$OUT/README.txt"
rm -rf "$TMP"
echo "落位统计（$UNPACK_GROUP）: 新增 $NEW，复用 $REUSE（只增不减）"
UNPACK
echo "UNPACK_DONE $GROUP -> $DIR"

# F-106 LEDGER：落位根 pool-landing.json 幂等合并（python3 stdlib，无 jq 依赖）
LDBG="$DIR/pool-landing.json"
[ -f "$LDBG" ] || echo '{}' > "$LDBG"
IMGNAME="$(docker image inspect --format '{{index .RepoDigests 0}}' "$REF" 2>/dev/null || echo "$REF")"
REPOS_JSON="$(python3 - "$DIR/repos" <<'PYLED'
import json, os, sys
root = sys.argv[1]
out = []
for dirpath, dirnames, filenames in os.walk(root):
    if dirpath.endswith('.git') or '.git' in dirnames:
        if '.git' in dirnames or os.path.basename(dirpath).endswith('.git'):
            out.append(os.path.relpath(dirpath, root).replace(os.sep, '/'))
    dirnames[:] = [d for d in dirnames if d != '.git']
print(json.dumps(sorted(set(out))))
PYLED
)"
python3 - "$LDBG" "$GROUP" "$TAG" "$IMGNAME" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$REPOS_JSON" <<'PYLED'
import json, sys
led, grp, tag, digest, ts, repos = sys.argv[1:7]
d = json.load(open(led, encoding='utf-8'))
d[grp] = {"tag": tag, "digest": digest, "last_at": ts, "repos": json.loads(repos)}
json.dump(d, open(led, 'w', encoding='utf-8'), ensure_ascii=False, indent=2, sort_keys=True)
PYLED
echo "LEDGER_UPDATED $LDBG"
