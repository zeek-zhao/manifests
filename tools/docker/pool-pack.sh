#!/bin/bash
# pool-pack.sh — F-105：测试组打包（ghcr 整包 age 加密）。
# 用法: bash tools/docker/pool-pack.sh <组名> [--pub <公钥>] [--push] [--no-cleanup]
#   <组名>  public-test / private-test（manifests 仓 default.xml 中的别名组）
# 定案（F-105）：manifest 唯一——直接打包 manifests 仓本体（default.xml 随仓，Excel 单一数据源
# 生成），不再生成/使用任何 default-test.xml fixture；组过滤按 default.xml group 属性（逗号分段）。
# 包内布局（解压后单一顶层）:
#   mirror/
#   ├── manifests/              # manifests 仓本体（唯一 manifest 源；repo init -u 它 -m manifests/default.xml）
#   ├── repos/<owner>/<repo>.git# 组内裸仓镜像（revision 锚定；--reference 用）
#   ├── tools/                  # mirror-sync.sh / github-proxy-config.sh / checkout.sh（解压即用同步脚本）
#   └── README.txt              # 三步上手说明
# 产物: ghcr.io/$OWNER/manifests:<组>-<YYYYMMDDHHmm> + 浮标 :<组>；digest 记 pool-digests.txt；
#       同类型旧 tag 清理（默认 dry-run，pool-tag-cleanup.sh）。
set -euo pipefail
DOCKER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$DOCKER_DIR/../.." rev-parse --show-toplevel 2>/dev/null || echo "$DOCKER_DIR/../..")"
OWNER="${OWNER:-zeek-zhao}"; IMAGE="ghcr.io/${OWNER}/manifests"
GROUP=""; PUB="${AGE_PUB:-$REPO_ROOT/.secrets/pool-mirror.pub}"; PUSH=0; CLEANUP=1
while [ $# -gt 0 ]; do case "$1" in
  --pub) PUB="$2"; shift 2;; --push) PUSH=1; shift;; --no-cleanup) CLEANUP=0; shift;;
  --*) echo "未知参数 $1" >&2; exit 2;; *) if [ -z "$GROUP" ]; then GROUP="$1"; else echo "多余参数 $1" >&2; exit 2; fi; shift;;
esac; done
case "$GROUP" in public-test|private-test) ;; *) echo "[FATAL] 组仅支持 public-test / private-test（当前: $GROUP）" >&2; exit 2;; esac
[ -f "$PUB" ] || { echo "age 公钥不存在: $PUB（age-keygen -o .secrets/pool-mirror.key && age-keygen -y .secrets/pool-mirror.key > .secrets/pool-mirror.pub）" >&2; exit 2; }
TOKEN="${GHCR_TOKEN:-${GH_PAT:-${GITHUB_TOKEN:-}}}"
ghcr_login() { [ -n "$TOKEN" ] && printf '%s' "$TOKEN" | docker login ghcr.io -u "$OWNER" --password-stdin >/dev/null 2>&1 || return 0; }

TS="$(date -u +%Y%m%d%H%M)"; TAG="$IMAGE:$GROUP-$TS"   # stamp 一律 UTC
WORK="$(mktemp -d /tmp/pool-pack-$GROUP.XXXXXX)"; trap 'rm -rf "$WORK"' EXIT
ROOT="$WORK/mirror"; mkdir -p "$ROOT/repos" "$ROOT/tools"

# 1) base 钉扎 digest（优先本地浮标，回退远端 pull）
BASE_REF="$IMAGE@$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE:base" 2>/dev/null | awk -F@ '{print $2}')"
if [ "${BASE_REF#*@sha256:}" = "$BASE_REF" ]; then
  docker pull -q "$IMAGE:base" >/dev/null
  BASE_REF="$IMAGE@$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE:base" | awk -F@ '{print $2}')"
fi

# 2) manifests 仓本体（唯一 manifest 源）+ 组内项目清单（default.xml include 递归合并，group 属性逗号分段过滤）
AUTH=""; [ -n "$TOKEN" ] && AUTH="x-access-token:${TOKEN}@"
git clone --quiet "https://${AUTH}github.com/${OWNER}/manifests.git" "$ROOT/manifests"
git -C "$ROOT/manifests" -c user.name=pack -c user.email=pack@local gc --quiet 2>/dev/null || true
python3 - "$ROOT/manifests/manifests/default.xml" "$GROUP" <<'PY' > "$WORK/projects.txt"
import sys, os, xml.etree.ElementTree as ET
base = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[1])))  # 仓库根（default.xml 位于 <repo>/manifests/ 下）
grp = sys.argv[2]
seen, remotes, projects = set(), {}, []
DR = {'remote': 'origin'}
def load(path):
    if path in seen: return
    seen.add(path)
    root = ET.parse(path).getroot()
    for r in root.findall('remote'): remotes[r.get('name')] = r.get('fetch')
    d = root.find('default')
    if d is not None and d.get('remote'): DR['remote'] = d.get('remote')
    for p in root.iter('project'): projects.append(p)
    for inc in root.findall('include'):
        load(os.path.normpath(os.path.join(base, inc.get('name'))))
load(sys.argv[1])
for p in projects:
    if grp in (p.get('groups') or '').split(','):
        fetch = remotes[p.get('remote') or DR['remote']]
        print('%s\t%s\t%s' % (p.get('name'), p.get('revision') or 'refs/heads/main', fetch))
PY

# 3) 组内裸仓镜像（逐仓 clone --mirror，revision 锚定；fetch 为主机根，name 补 / 前缀，AUTH 注入私有仓）
while IFS=$'\t' read -r name rev fetch; do
  [ -z "$name" ] && continue
  case "$name" in *.git) ;; *) name="$name.git";; esac
  url="${fetch%/}/$name"
  [ -n "$AUTH" ] && url="${url/https:\/\//https://$AUTH}"
  d="$ROOT/repos/$name"
  git clone --mirror "$url" "$d" --quiet
  git -C "$d" rev-parse --verify "$rev" >/dev/null || { echo "revision 缺失 $name@$rev" >&2; exit 3; }
  git -C "$d" remote set-url origin "https://github.com/$name" 2>/dev/null || true   # 落位 origin 不携带凭证
  echo "MIRROR_OK $name @ $(git -C "$d" rev-parse --short "$rev")"
done < "$WORK/projects.txt"

# 4) tools 同步脚本（解压即用）+ checkout 包装脚本 + README
for f in mirror-sync.sh github-proxy-config.sh; do
  cp "$REPO_ROOT/tools/consume/$f" "$ROOT/tools/$f"
done
cat > "$ROOT/tools/checkout.sh" <<'CHECKOUT'
#!/bin/bash
# checkout.sh — 包内自带检出器（F-105）：从包内 manifests/ 唯一清单源按 -g 检出到当前目录。
# 用法: GROUP=public-test bash checkout.sh   （在目标工作目录执行；幂等可重复；默认组 public-test）
set -u
GROUP="${GROUP:-public-test}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${CHECKOUT_WS:-$PWD}"
git config --global --add safe.directory '*' 2>/dev/null || true
INIT_ARGS="-u $ROOT/manifests -m manifests/default.xml -b main --groups=$GROUP --reference=$ROOT/repos"
echo "REPO_INIT $INIT_ARGS"
repo init $INIT_ARGS >/dev/null 2>&1 || { echo "FAIL repo init（清单源不可用: $ROOT/manifests）"; exit 3; }
SYNC_LOG="$(mktemp)"
if repo sync -c -j4 >"$SYNC_LOG" 2>&1; then
  grep -Ev '^(Fetching|Checking out|From )' "$SYNC_LOG" || true
else
  grep -Ev '^(Fetching|Checking out|From )' "$SYNC_LOG" | tail -5 || true
  echo "SYNC_FALLBACK_LOCAL（网络同步失败，改用本地对象检出）"
  repo sync -l 2>&1 | tail -2 || true
fi
rm -f "$SYNC_LOG"
LOCAL_HITS=0; NET_FALLBACK=0; REPO_N=0
repo list 2>/dev/null | while read -r path _sep name; do
  [ -n "${name:-}" ] || continue
  [ -d "$path/.git" ] || continue
  REMOTE="$(git -C "$path" remote | head -1)"
  git -C "$path" checkout -qB main 2>/dev/null || echo "WARN $path 分支切换失败（detached）"
  echo "BRANCH $path -> main"
  git -C "$path" pull --ff-only -q >/dev/null 2>&1 || true   # 幂等：重复执行无副作用
  if [ -f ".repo/projects/$path.git/objects/info/alternates" ] && [ -d "$ROOT/repos/$name.git/objects" ]; then
    echo "CHECKOUT_OK $path [本地对象]"
  else
    echo "CHECKOUT_OK $path [网络回退]"
  fi
done | { while read -r line; do
    echo "$line"
    case "$line" in
      *"[本地对象]") LOCAL_HITS=$((LOCAL_HITS+1)); REPO_N=$((REPO_N+1));;
      *"[网络回退]") NET_FALLBACK=$((NET_FALLBACK+1)); REPO_N=$((REPO_N+1));;
    esac
  done
  echo "【检出统计】仓数 $REPO_N（本地对象命中 $LOCAL_HITS / 网络回退 $NET_FALLBACK）"; }
echo "自查: cat .repo/projects/*/*.git.git/objects/info/alternates"
CHECKOUT
chmod 0755 "$ROOT/tools/checkout.sh"
cat > "$ROOT/README.txt" <<README
pool 测试组包（F-105）— 解压即用三步
1) 本目录即落位顶层（建议整体保持在 mirror/ 下）：repos/ 裸仓、manifests/ 清单仓（唯一 manifest 源）、tools/ 同步脚本。
2) 检出（按组过滤，多组可先后叠加，已存在内容永不覆盖）:
     GROUP=public-test bash tools/checkout.sh    # 或 GROUP=private-test
3) 增量同步（后续更新）:
     bash tools/mirror-sync.sh <本目录>           # 只增不减
代理/镜像源配置（可选）: bash tools/github-proxy-config.sh set|status|unset
加密组（private-test）: 整包 age 加密，解密需私钥（demo 私钥仅测试；真实组密钥线下分发）。
README

# 5) 整包 tar + age 加密
tar czf "$WORK/pool.tar.gz" -C "$WORK" mirror
if command -v age >/dev/null 2>&1; then
  age -r "$(cat "$PUB")" -o "$WORK/pool.tar.gz.age" "$WORK/pool.tar.gz"
else
  docker run --rm --user "$(id -u):$(id -g)" -v "$WORK:/w" "$IMAGE:base" age -r "$(cat "$PUB")" -o /w/pool.tar.gz.age "/w/pool.tar.gz"
fi
echo "PACK_OK $(du -h "$WORK/pool.tar.gz.age" | cut -f1) $GROUP（$(grep -c . "$WORK/projects.txt") 仓 + manifests 仓 + tools）"

# 6) docker build（FROM base@sha256 钉扎）
cat > "$WORK/Dockerfile" <<EOF
FROM $BASE_REF
COPY pool.tar.gz.age /opt/pool.tar.gz.age
LABEL org.opencontainers.image.title="pool-manifests-group" org.opencontainers.image.version="$GROUP-$TS"
EOF
docker build -q -t "$TAG" -t "$IMAGE:$GROUP" "$WORK" >/dev/null
echo "BUILD_OK $TAG"

# 7) push + digest 记录
if [ "$PUSH" -eq 1 ]; then
  ghcr_login
  docker push "$TAG" >/dev/null && echo "PUSH_OK $TAG"
  docker push "$IMAGE:$GROUP" >/dev/null && echo "PUSH_OK $IMAGE:$GROUP"
fi
DIG="$(docker image inspect --format '{{index .RepoDigests 0}}' "$TAG" 2>/dev/null | awk -F@ '{print "@"$2}')"
[ -n "$DIG" ] && [ "$DIG" != "@" ] || DIG="local-未推送"
printf '%s\t%s\t%s\t%s\n' "$GROUP" "$GROUP-$TS" "$DIG" "$(date +%F)" >> "$REPO_ROOT/pool-digests.txt"
echo "DIGEST_RECORDED $GROUP-$TS"

# 8) 同类型清理（保留最新版本 tag；默认 dry-run）
if [ "$CLEANUP" -eq 1 ]; then bash "$DOCKER_DIR/pool-tag-cleanup.sh" "$GROUP"; fi
echo "PACK_DONE $GROUP"
