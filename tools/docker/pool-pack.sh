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
GROUP=""; PUB="${AGE_PUB:-}"; PUSH=0; CLEANUP=1
while [ $# -gt 0 ]; do case "$1" in
  --pub) PUB="$2"; shift 2;; --push) PUSH=1; shift;; --no-cleanup) CLEANUP=0; shift;;
  --*) echo "未知参数 $1" >&2; exit 2;; *) if [ -z "$GROUP" ]; then GROUP="$1"; else echo "多余参数 $1" >&2; exit 2; fi; shift;;
esac; done
# F-106：任意组可打包（测试组用 demo 公钥；真实组用 config/keys/pool-real.pub 公钥池）
case "$GROUP" in public-test|private-test) IS_TEST=1;; *) IS_TEST=0;; esac
if [ -z "$PUB" ]; then
  if [ "$IS_TEST" -eq 1 ]; then PUB="$REPO_ROOT/.secrets/pool-mirror.pub"
  else PUB="$REPO_ROOT/config/keys/pool-real.pub"; fi
fi
[ -f "$PUB" ] || { echo "age 公钥不存在: $PUB（测试组: age-keygen -o .secrets/pool-mirror.key；真实组: config/keys/pool-real.pub 已在仓）" >&2; exit 2; }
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

# 3.5) repo --reference 兼容链接：repo init --reference 要求 <ref>/<manifest-name>.git
# （manifest name 带 .git → 目标名 <owner>/<repo>.git.git）。镜像目录保持干净的 <repo>.git，
# 另建同名符号链接供 repo 协商本地对象（检出端零重复下载的关键）。
( cd "$ROOT/repos" && find . -type d -name '*.git' | while read -r g; do
    case "$g" in *.git.git) continue ;; esac
    ln -sfn "$(basename "$g")" "${g}.git"
  done )

# 4) tools 同步脚本（解压即用）+ checkout 包装脚本 + README
for f in mirror-sync.sh github-proxy-config.sh; do
  cp "$REPO_ROOT/tools/consume/$f" "$ROOT/tools/$f"
done
cat > "$ROOT/tools/checkout.sh" <<'CHECKOUT'
#!/bin/bash
# checkout.sh — 包内自带检出器（F-105）：从包内 manifests/ 唯一清单源按 -g 检出到当前目录。
# 用法: GROUP=public-test bash checkout.sh   （在目标工作目录执行；幂等可重复；默认组 public-test）
# F-106：无 CHECKOUT_WS；检出守护（他组冲突→CHECKOUT_FRESH=1 例外）；落位组展示（LEDGER）。
set -u
GROUP="${GROUP:-public-test}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PWD"
git config --global --add safe.directory '*' 2>/dev/null || true
MARKER=".pool-group"
if [ -f "$MARKER" ]; then
  OLDGRP="$(cat "$MARKER")"
  if [ "$OLDGRP" != "$GROUP" ] && [ "${CHECKOUT_FRESH:-0}" != "1" ]; then
    echo "CONFLICT 本工作区已属于组【$OLDGRP】，当前要检出组【$GROUP】。"
    echo "  如确认覆盖更新，请用: CHECKOUT_FRESH=1 bash tools/checkout.sh（或换新目录）"; exit 5
  fi
  [ "$OLDGRP" != "$GROUP" ] && echo "FRESH_OVERRIDE 已有组【$OLDGRP】工作树，按 CHECKOUT_FRESH=1 覆盖更新为【$GROUP】"
fi
echo "$GROUP" > "$MARKER"   # 守护通过即落组标记（幂等重跑放行同组）
if [ -f "$ROOT/pool-landing.json" ]; then
  echo "【已落位组】"
  python3 - "$ROOT/pool-landing.json" <<'PYLED' || true
import json, sys
d = json.load(open(sys.argv[1], encoding='utf-8'))
d = d.get('groups', d)
for g in sorted(d):
    e = d[g]
    print(f"  {g}: tag={e.get('tag','-')} repos={len(e.get('repos', []))} last={e.get('last_at','-')}")
PYLED
fi
INIT_ARGS="-u $ROOT/manifests -m manifests/default.xml -b main --groups=$GROUP --reference=$ROOT/repos"
echo "REPO_INIT $INIT_ARGS"
repo init $INIT_ARGS >/dev/null 2>&1 || { echo "FAIL repo init（清单源不可用: $ROOT/manifests）"; exit 3; }
# F-99n/F-106：sync 前预置 alternates 真身行与协商 refs——私有仓/受限网络下 fetch 失败可 local-only 检出
python3 - "$ROOT/repos" <<'PYSEED' || true
import os, sys, xml.etree.ElementTree as ET
ref, root = sys.argv[1], os.getcwd()
if not ref or not os.path.isdir(ref): sys.exit(0)
mroot = os.path.join(root, '.repo', 'manifests')
seen = set(); projects = []
def load(path):
    if path in seen: return
    seen.add(path)
    try: root_el = ET.parse(path).getroot()
    except Exception: return
    for r in root_el.iter():
        tag = r.tag.rsplit('}', 1)[-1]
        if tag == 'include' and r.get('name'):
            for cand in (os.path.join(mroot, r.get('name')), os.path.join(os.path.dirname(path), r.get('name'))):
                if os.path.isfile(cand): load(cand); break
        elif tag == 'project' and r.get('name') and r.get('name') not in [x[0] for x in projects]:
            projects.append((r.get('name'), r.get('path') or r.get('name')))
for f in ('default.xml', 'manifests/default.xml'):
    p2 = os.path.join(mroot, f)
    if os.path.isfile(p2): load(p2); break
import subprocess as sp
for (name, pattr) in projects:
    if name in ('manifests', 'repo'): continue
    for cand in (os.path.join(ref, name), os.path.join(ref, name + '.git')):
        if os.path.isdir(os.path.join(cand, 'objects')):
            po = os.path.join(root, '.repo', 'project-objects', name + '.git')
            if os.path.isdir(po):
                os.makedirs(os.path.join(po, 'objects', 'info'), exist_ok=True)
                alt = os.path.join(po, 'objects', 'info', 'alternates')
                old = open(alt, encoding='utf-8').read() if os.path.exists(alt) else ''
                if cand not in old.splitlines(): open(alt, 'a', encoding='utf-8').write(cand + '\n')
                pg = os.path.join(root, '.repo', 'projects', pattr + '.git')
                if os.path.isdir(pg):
                    os.makedirs(os.path.join(pg, 'refs', 'mirror-seed'), exist_ok=True)
                    try:
                        head = sp.check_output(['git', '--git-dir', cand, 'rev-parse', 'HEAD'], stderr=sp.DEVNULL).decode().strip()
                        if head: open(os.path.join(pg, 'refs', 'mirror-seed', 'head'), 'w', encoding='utf-8').write(head + '\n')
                    except Exception: pass
            break
PYSEED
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
  if git -C "$path" checkout -qB main "$REMOTE/main" 2>/dev/null \
     || git -C "$path" checkout -qB main mirror-seed/head 2>/dev/null \
     || git -C "$path" checkout -qB main 2>/dev/null; then
    echo "BRANCH $path -> main"
  else
    echo "WARN $path 分支切换失败（detached）"
  fi
  git -C "$path" pull --ff-only -q >/dev/null 2>&1 || true   # 幂等：重复执行无副作用
  ok=0
  # F-99n：真身在 .repo/project-objects/<name>.git；镜像侧 <mirror>/<name>/objects
  alt=".repo/project-objects/$name.git/objects/info/alternates"
  real="$ROOT/repos/$name/objects"; [ -d "$real" ] || real="$ROOT/repos/$name.git/objects"   # repo list 的 name 可能无 .git 后缀
  if [ -d "$real" ]; then
    mkdir -p "$(dirname "$alt")"
    grep -qsxF "$real" "$alt" 2>/dev/null || echo "$real" >> "$alt"
    echo "CHECKOUT_OK $path [本地对象]"; ok=1
  fi
  [ "$ok" -eq 0 ] && echo "CHECKOUT_OK $path [网络回退]"
done | { while read -r line; do
    echo "$line"
    case "$line" in
      *"[本地对象]") LOCAL_HITS=$((LOCAL_HITS+1)); REPO_N=$((REPO_N+1));;
      *"[网络回退]") NET_FALLBACK=$((NET_FALLBACK+1)); REPO_N=$((REPO_N+1));;
    esac
  done
  echo "【检出统计】仓数 $REPO_N（本地对象命中 $LOCAL_HITS / 网络回退 $NET_FALLBACK）"; }
echo "自查: cat .repo/project-objects/*/*.git/objects/info/alternates"
CHECKOUT
chmod 0755 "$ROOT/tools/checkout.sh"
# F-106 ⑻：README 纯使用向（一键还原两条命令 + 全组一览 + LEDGER 动态段 + 常见错误）
GROUP_TABLE="$(python3 - "$GROUP" <<'PYGT'
import sys
g = sys.argv[1]
rows = [
    ("public", "公开桶主组", "是"), ("private", "私有桶（加密）", "是"),
    ("tools", "工具仓", "否"), ("log", "日志仓", "否"),
    ("base", "基线仓", "否"), ("linux", "Linux 基线", "否"),
    ("firefly-linux", "Firefly 板卡", "否"), ("apollo", "Apollo", "否"),
    ("QT", "Qt 工程", "否"), ("Robotics", "机器人", "否"),
    ("UI", "UI 工程", "否"), ("100askTeam", "100ask 教学", "否"),
]
print("组名             说明            整包加密")
for name, desc, enc in rows:
    mark = " <-- 本包" if name == g else ""
    print(f"{name:<16} {desc:<14} {enc}{mark}")
PYGT
)"
cat > "$ROOT/README.txt" <<README
pool 镜像组包（F-106）— 使用向
════════════════════════════════════
一、一键还原两条命令
  1) 解包落位: bash tools/../pool-unpack.sh（或容器内解包本包到落位目录）
  2) 检出代码: bash tools/checkout.sh   （环境变量 GROUP=<组名> 选组，默认 public-test）

二、检出说明
  - 工作区=checkout.sh 所在检出目录；重复执行幂等；换组检出被拒绝时用 CHECKOUT_FRESH=1 覆盖。
  - 已存在仓永不覆盖（只增不减）；【检出统计】行显示本地对象命中/网络回退。

三、全组一览（12 组）
$GROUP_TABLE

四、已落位组（pool-landing.json，随解包/落位自动更新）
  cat pool-landing.json   # groups→{tag,digest,last_at,repos}

五、增量同步与代理
  bash tools/mirror-sync.sh <本目录>          # 只增不减
  bash tools/github-proxy-config.sh set|status|unset

常见错误
  1) CONFLICT 本工作区已属于组 X  → 换目录或 CHECKOUT_FRESH=1 bash tools/checkout.sh
  2) age 解密失败                → -k 私钥不对；真实组用线下分发的 pool-real.key
  3) repo init manifest 源不可用  → 确认 manifests/ 目录在且完整；直连超时设 GIT_URL_PREFIX=CF 后重跑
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
