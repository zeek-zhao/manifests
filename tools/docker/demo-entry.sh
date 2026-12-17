#!/bin/bash
# demo-entry.sh — F-105：测试一键入口（镜像内安装为 /usr/local/bin/demo）。
# 严格 6+1 步：[0]版本自检 [1]拉镜像 [2]取包 [3]解密 [4]落位 [5]检出 [6]验证；每步打印详情与耗时，失败即停
# 并提示 DEMO_FROM_STEP=<n> 从失败步骤重跑（已完成产物保留）。
# F-105 定案：manifest 唯一（包内 manifests/ 即 manifests 仓本体，default.xml 随仓，-g 过滤别名组
# public-test / private-test）；落位统一单一顶层 mirror/（repos 裸仓 + manifests + tools + README），
# 多组先后落位只增不减，已存在仓/清单永不覆盖（跨组增量叠加）。
# 密钥契约：统一读 /opt/keys/pool-mirror.key —— 内置测试私钥或 -v 挂载覆盖，脚本零分支差异。
# 注意：本文件在 Dockerfile.test 中以逐字 heredoc 内嵌（构建上下文不含本文件），
#       修改本脚本必须同步 Dockerfile.test 内嵌副本。
set -euo pipefail
GROUP="${DEMO_GROUP:-public-test}"
FROM_STEP="${DEMO_FROM_STEP:-1}"
OWNER="${GHCR_OWNER:-zeek-zhao}"
IMAGE_BASE="ghcr.io/${OWNER}/manifests"
KEY="/opt/keys/pool-mirror.key"
HOSTDIR="${HOSTDIR:?需提供 HOSTDIR=<宿主绝对路径>（容器挂载 -v $HOSTDIR:$HOSTDIR -w $HOSTDIR，路径字面一致）}"
TOTAL=6
CUR_STEP=0
T0_ALL=$SECONDS
IMG="(未执行)"
SHA="(未执行)"
REPO_N=0

case "$GROUP" in
  public-test|private-test) MDIR="$HOSTDIR/mirror";;
  *) echo "[FATAL] DEMO_GROUP 仅支持 public-test / private-test（当前: $GROUP）"; exit 2;;
esac
WORK="$(mktemp -d /tmp/demo-entry.XXXXXX)"
trap 'rc=$?; rm -rf "$WORK"; if [ $rc -ne 0 ] && [ "$CUR_STEP" -gt 0 ]; then echo >&2; echo "[FATAL] 步骤 [$CUR_STEP/$TOTAL] 失败，已中止。已完成的落位/检出产物保留，可设置环境变量 DEMO_FROM_STEP=$CUR_STEP 从该步重跑。" >&2; fi' EXIT

echo "== 测试一键入口 | 组 $GROUP | 从步骤 $FROM_STEP/$TOTAL 开始 =="
# F-106 P1：进程身份=宿主 uid:gid 直通（docker run --user/--group-add），产物天然属主正确，废弃旧的 chown 回填机制
echo "[提示] 内置测试私钥仅限测试；真实组请挂载覆盖 /opt/keys/pool-mirror.key"
[ -f "$KEY" ] || { echo "[FATAL] 私钥不存在: $KEY"; exit 1; }
docker version --format 'docker server {{.Server.Version}}' || { echo "[FATAL] 宿主 docker daemon 不可达（请挂载 -v /var/run/docker.sock:/var/run/docker.sock）"; exit 1; }

export HOME="${HOME:-/tmp}"; mkdir -p "$HOME" 2>/dev/null || true
git config --global --add safe.directory '*' 2>/dev/null || true
step() { CUR_STEP=$1; STEP_T0=$SECONDS; echo; echo "[步骤 $CUR_STEP/$TOTAL] $2"; }
elapsed() { echo "耗时 $((SECONDS-STEP_T0))s"; }

# ---------- [0/6] 版本自检：本地 /opt/build-stamp vs ghcr 最新 test-<stamp> tag（stamp 一律 UTC，纯字符串比较） ----------
if [ "${DEMO_SKIP_VERSION_CHECK:-0}" != "1" ] && [ -f /opt/build-stamp ]; then
CUR_STEP=0; echo
echo "[步骤 0/$TOTAL] 版本自检"
LOCAL_STAMP="$(cat /opt/build-stamp)"
RT="$(curl -fsS --max-time 20 "https://ghcr.io/token?service=ghcr.io&scope=repository:${OWNER}/manifests:pull" 2>/dev/null | jq -r .token 2>/dev/null || true)"
if [ -n "${RT:-}" ] && [ "$RT" != "null" ]; then
  TEST_HTTP="$(curl -sS --max-time 30 -H "Authorization: Bearer $RT" "https://ghcr.io/v2/${OWNER}/manifests/tags/list?n=1000" 2>/dev/null | jq -r '[.tags[]? | select(test("^test-[0-9]{12}$"))] | max // ""' 2>/dev/null || true)"
  LATEST_TEST="${TEST_HTTP#test-}"
  if [ -n "$LATEST_TEST" ]; then
    if [ "$LOCAL_STAMP" \> "$LATEST_TEST" ] || [ "$LOCAL_STAMP" = "$LATEST_TEST" ]; then
      echo "本地 build-stamp=$LOCAL_STAMP == ghcr 最新 test（$LATEST_TEST），镜像为最新，继续"
    else
      echo "[FATAL] 本地 test 镜像过旧（本地 build-stamp=$LOCAL_STAMP < ghcr 最新 $LATEST_TEST）。请先执行："
      echo "  docker pull ${IMAGE_BASE}:test"
      echo "然后重跑 demo（或设 DEMO_SKIP_VERSION_CHECK=1 跳过本检查）。"
      exit 10
    fi
  else
    echo "[警告] ghcr 无 test-<stamp> 时间戳 tag，跳过版本比对（不阻断）"
  fi
else
  echo "[警告] ghcr token 获取失败，跳过版本自检（不阻断）"
fi
fi

# ---------- [1/6] 拉镜像：浮标优先，时间戳回退（ghcr tag 列表推导，本地镜像兜底） ----------
if [ "$FROM_STEP" -le 1 ]; then
step 1 "拉镜像"
TAG=""
LOCAL_TAGS="$(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E "^${IMAGE_BASE}:${GROUP}-[0-9]{12}$" | sed "s|^${IMAGE_BASE}:||" | sort -u || true)"
RT="$(curl -fsS --max-time 20 "https://ghcr.io/token?service=ghcr.io&scope=repository:${OWNER}/manifests:pull" 2>/dev/null | jq -r .token 2>/dev/null || true)"
if [ -n "${RT:-}" ] && [ "$RT" != "null" ]; then
  # n=1000：ghcr tags/list 默认分页仅前 100（*-test 组按字典序排后会被截掉，WSL 真机首跑 FATAL 根因）
  TAGS_HTTP="$(curl -sS --max-time 30 -w $'\n%{http_code}' -H "Authorization: Bearer $RT" "https://ghcr.io/v2/${OWNER}/manifests/tags/list?n=1000" 2>/dev/null || true)"
  TAGS_CODE="${TAGS_HTTP##*$'\n'}"; TAGS_BODY="${TAGS_HTTP%$'\n'*}"
  REMOTE_TAGS="$(echo "$TAGS_BODY" | jq -r '.tags[]?' 2>/dev/null | grep -E "^${GROUP}-[0-9]{12}$" | sort -u || true)"
  NTOTAL="$(echo "$TAGS_BODY" | jq -r '.tags | length' 2>/dev/null || echo 0)"
  NDEMOS="$(printf '%s' "$REMOTE_TAGS" | grep -c . || true)"
  echo "[debug] tag 发现: http=$TAGS_CODE 远端 tag 总数 $NTOTAL / 匹配 ${GROUP}-<YYYYMMDDHHmm> $NDEMOS 个"
else
  echo "[debug] ghcr token 获取失败，跳过远端 tag 列表（仅用本地镜像）"
  REMOTE_TAGS=""
fi
TAG=""; TAG_KIND=""
# 浮标优先：ensure-dec（CI/本地 E2E）保证 :$GROUP 浮标与当前 test 镜像密钥一致；
# 时间戳 tag 可能是旧公钥加密的陈旧包（CI 复验 FAIL 根因），故仅作回退。
if docker manifest inspect "$IMAGE_BASE:$GROUP" >/dev/null 2>&1; then
  TAG="$GROUP"; TAG_KIND="浮标"
  echo "[debug] 选中: 浮标 $IMAGE_BASE:$GROUP"
else
  TAG="$(printf '%s\n%s\n' "${REMOTE_TAGS:-}" "${LOCAL_TAGS:-}" | sort -u | tail -1)"
  if [ -n "$TAG" ]; then
    TAG_KIND="时间戳"
    echo "[debug] 选中: 时间戳 $IMAGE_BASE:$TAG（浮标不可用）"
  else
    echo "[FATAL] ghcr 与本地均无 ${IMAGE_BASE}:${GROUP}-<YYYYMMDDHHmm> tag，浮标 :$GROUP 也不存在。请先运行 pool-pack.sh ${GROUP}（CI push 或本地打包顶替）。"; exit 3
  fi
fi
IMG="$IMAGE_BASE:$TAG"
if echo "$LOCAL_TAGS" | grep -qx "$TAG"; then
  echo "使用本地已存在镜像 $IMG（跳过 pull；ghcr 最新 tag 与本地一致或 ghcr 不可达）"
else
  docker pull -q "$IMG" || { echo "[FATAL] docker pull 失败: $IMG"; exit 3; }
  echo "已拉取 $IMG"
fi
elapsed
fi

# ---------- [2/6] 取包：docker create + docker cp 取出加密整包 ----------
if [ "$FROM_STEP" -le 2 ]; then
step 2 "取包"
CID="$(docker create "$IMG")"
docker cp "$CID:/opt/pool.tar.gz.age" "$WORK/pool.tar.gz.age"
docker rm -f "$CID" >/dev/null
SHA="$(sha256sum "$WORK/pool.tar.gz.age" | awk '{print $1}')"
echo "加密整包 $(du -h "$WORK/pool.tar.gz.age" | cut -f1)  sha256=$SHA"
elapsed
fi

# ---------- [3/6] 解密：age -d（/opt/keys/pool-mirror.key） ----------
if [ "$FROM_STEP" -le 3 ]; then
step 3 "解密"
if ! age -d -i "$KEY" -o "$WORK/pool.tar.gz" "$WORK/pool.tar.gz.age" 2>/dev/null; then
  # 二次防御：时间戳 tag 可能是旧公钥加密的陈旧包（CI 复验 FAIL 根因）→ 改拉浮标重试一次
  if [ "$TAG_KIND" = "时间戳" ] && [ "$TAG" != "$GROUP" ]; then
    echo "时间戳包密钥不一致，回退浮标 $IMAGE_BASE:$GROUP"
    docker pull -q "$IMAGE_BASE:$GROUP" >/dev/null
    CID="$(docker create "$IMAGE_BASE:$GROUP")"; docker cp "$CID:/opt/pool.tar.gz.age" "$WORK/pool.tar.gz.age"; docker rm -f "$CID" >/dev/null
    age -d -i "$KEY" -o "$WORK/pool.tar.gz" "$WORK/pool.tar.gz.age" || { echo "[FATAL] 浮标包解密亦失败: $IMAGE_BASE:$GROUP"; exit 5; }
    TAG="$GROUP"; TAG_KIND="浮标(回退)"
  else
    echo "[FATAL] age 解密失败（包与内置/挂载私钥不匹配）"; exit 5
  fi
fi
REPOS="$(tar tzf "$WORK/pool.tar.gz" | grep -E '^mirror/repos/.*/[^/]+\.git/$' | sed 's|^mirror/repos/||; s|/$||' | sort -u)"
echo "解密成功，内容清单（裸仓镜像）:"
echo "$REPOS" | sed 's/^/  - /'
echo "共 $(echo "$REPOS" | grep -c .) 仓（另含 manifests/ 清单仓 + tools/ 同步脚本 + README.txt）"
elapsed
fi

# ---------- [4/6] 落位：解包到 $HOSTDIR/mirror 单一顶层（只增不减；跨组增量叠加，已存在仓永不覆盖） ----------
if [ "$FROM_STEP" -le 4 ]; then
step 4 "落位"
mkdir -p "$MDIR"
tar xzf "$WORK/pool.tar.gz" -C "$WORK"
N_ADD=0; N_UPD=0
# repos 裸仓：已存在→增量 fetch（内容不变），缺失→新增
for src in "$WORK"/mirror/repos/*/*.git; do
  [ -d "$src" ] || continue
  rel="${src#"$WORK"/mirror/repos/}"; dst="$MDIR/repos/$rel"
  if [ -d "$dst" ]; then
    git -C "$dst" fetch --quiet --tags "$src" '+refs/heads/*:refs/heads/*' || { echo "[FATAL] 增量 fetch 失败: $rel"; exit 4; }
    N_UPD=$((N_UPD+1)); echo "  已存在→增量 fetch: $rel"
  else
    mkdir -p "$(dirname "$dst")"; cp -a "$src" "$dst"
    N_ADD=$((N_ADD+1)); echo "  新增: $rel"
  fi
done
# manifests 清单仓（唯一 manifest 源）：已存在→ff 增量更新（不覆盖工作区），缺失→整体放入
if [ -d "$MDIR/manifests/.git" ]; then
  git -C "$MDIR/manifests" fetch --quiet origin && git -C "$MDIR/manifests" merge --ff-only --quiet FETCH_HEAD 2>/dev/null || true
  echo "  manifests/ 已存在→增量更新（ff-only，不覆盖）"
elif [ -d "$WORK/mirror/manifests" ]; then
  cp -a "$WORK/mirror/manifests" "$MDIR/manifests"
  echo "  manifests/ 新增（清单仓本体，唯一 manifest 源）"
fi
# tools 同步脚本 + README（交付物，随包刷新）
[ -d "$WORK/mirror/tools" ] && cp -a "$WORK/mirror/tools/." "$MDIR/tools/" 2>/dev/null || true
[ -f "$WORK/mirror/README.txt" ] && cp -a "$WORK/mirror/README.txt" "$MDIR/README.txt" 2>/dev/null || true
echo "落位 $MDIR：裸仓 $(find "$MDIR/repos" -mindepth 2 -maxdepth 2 -name '*.git' 2>/dev/null | wc -l) 个（新增 $N_ADD / 增量 $N_UPD），体积 $(du -sh "$MDIR" | cut -f1)"
# F-106 P2：pool-landing.json 落位清单（幂等合并，只更新本组，不删他组）
LEDGER="$MDIR/pool-landing.json"   # 落位根=mirror（与 pool-unpack.sh 写入位置一致）
LEDGER_DIGEST="$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMG" 2>/dev/null | awk -F@ '{print $2}' || echo "$SHA")"
python3 - "$LEDGER" "$GROUP" "$TAG" "$LEDGER_DIGEST" "$(find "$MDIR/repos" -mindepth 2 -maxdepth 2 -name '*.git' 2>/dev/null | wc -l)" <<'PYLEDGER' || { echo "[FATAL] LEDGER 写入失败"; exit 4; }
import json, sys, pathlib, datetime
p = pathlib.Path(sys.argv[1]); g = sys.argv[2]
d = json.loads(p.read_text(encoding="utf-8")) if p.exists() and p.read_text(encoding="utf-8").strip() else {"groups": {}}
d.setdefault("groups", {})
d["groups"][g] = {"tag": sys.argv[3], "digest": sys.argv[4],
                  "last_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "repos": int(sys.argv[5])}
p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PYLEDGER
echo "  落位清单已更新: $LEDGER（组 $GROUP）"
elapsed
fi

# ---------- [5/6] 检出：离线 repo init（manifests/ 本体 + -g 别名组过滤）+ sync + 切分支到 $HOSTDIR/work ----------
if [ "$FROM_STEP" -le 5 ]; then
step 5 "检出"
WS="$HOSTDIR/work"
mkdir -p "$WS"; cd "$WS"
export HOME="$WORK/home"; mkdir -p "$HOME"
git config --global --add safe.directory '*' 2>/dev/null || true
# F-106 P2 检出守护：工作区已属其他组→拒绝（CHECKOUT_FRESH=1 例外覆盖）
MARKER="$WS/.pool-group"
if [ -f "$MARKER" ]; then
  OLDGRP="$(cat "$MARKER")"
  if [ "$OLDGRP" != "$GROUP" ] && [ "${CHECKOUT_FRESH:-0}" != "1" ]; then
    echo "CONFLICT 本工作区已属于组【$OLDGRP】，当前要检出组【$GROUP】。"
    echo "  如确认覆盖更新，请用: CHECKOUT_FRESH=1 bash（或换新目录）"; exit 5
  fi
  [ "$OLDGRP" != "$GROUP" ] && echo "FRESH_OVERRIDE 已有组【$OLDGRP】工作树，按 CHECKOUT_FRESH=1 覆盖更新为【$GROUP】"
fi
# F-106 P2 落位组展示（LEDGER）
LEDGER="$MDIR/pool-landing.json"
if [ -f "$LEDGER" ]; then
  echo "【已落位组】"
  python3 - "$LEDGER" <<'PYLED' || true
import json, sys
d = json.load(open(sys.argv[1], encoding='utf-8'))
for g in sorted(d):
    e = d[g]
    print(f"  {g}: tag={e.get('tag','-')} repos={len(e.get('repos', []))} last={e.get('last_at','-')}")
PYLED
fi
MSRC="$MDIR/manifests"
[ -d "$MSRC" ] || { echo "[FATAL] 落位目录缺 manifests/ 清单仓（唯一 manifest 源）: $MSRC"; exit 5; }
echo "repo init -u $MSRC -m manifests/default.xml -b main --groups=$GROUP --reference=$MDIR/repos"
repo init -u "$MSRC" -m manifests/default.xml -b main --groups="$GROUP" --reference="$MDIR/repos" >/dev/null 2>&1 || { echo "[FATAL] repo init 失败（manifest=$MSRC reference=$MDIR/repos）"; exit 5; }
# PYSEED：sync 前预置本地镜像 alternates（repo --reference 在 project-objects 共享布局下不落盘，
# 手动写入绝对路径行，随后由下方相对化循环统一改写为相对路径）
python3 - "$MDIR/repos" <<'PYSEED' || true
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
repo sync -c -j4 2>&1 | grep -Ev '^(Fetching|Checking out|From )' || true
# ---------- [5/6.5] alternates 相对路径化（F-100 T9）----------
# repo --reference 生成的 objects/info/alternates 写的是容器绝对路径（$HOSTDIR/mirror/repos/...），
# 整目录拷回宿主后 git pull 报「unable to normalize alternate object path」。
# git 官方支持相对引用（相对其所在 objects 目录解析），故统一改写为相对路径；
# 仅对新检出生效，不做旧迁移。os.path.relpath 纯路径运算，不解析符号链接。
ALT_FILES=0
while read -r path _ name; do
  [ -n "${name:-}" ] || continue
  for alt in "$path/.git/objects/info/alternates" ".repo/project-objects/$name.git/objects/info/alternates"; do
    [ -f "$alt" ] || continue
    if grep -q '^/' "$alt"; then
      echo "  [alternates] $alt 改写前: $(paste -sd' ' "$alt")"
      python3 - "$alt" <<'PYALT' || { echo "[FATAL] alternates 相对化失败: $alt"; exit 5; }
import os, sys
alt = sys.argv[1]
# git 将相对 alternates 解析为该文件「真实路径」所在目录（.git/projects 均为符号链接，
# 必须对 base 做 realpath；目标 $HOSTDIR/... 保持字面量不解析符号链接）
base = os.path.dirname(os.path.dirname(os.path.realpath(alt)))  # git 以 objects 目录为基准解析相对行
out = []
for ln in open(alt, encoding='utf-8').read().splitlines():
    s = ln.strip()
    if s.startswith('/'):
        if os.path.exists(s):
            rel = os.path.relpath(s, base)
            out.append(rel); print(f'  [alternates]   改写后: {rel}')
        else:
            out.append(ln); print(f'  [WARN] alternates 目标不存在，保留原行: {s}')
    else:
        out.append(ln)
open(alt, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
PYALT
      ALT_FILES=$((ALT_FILES+1))
    fi
    break
  done
done < <(repo list 2>/dev/null)
echo "【alternates 相对化】改写文件 $ALT_FILES 个（绝对路径→相对，拷回宿主可直接 git pull）"
LOCAL_HITS=0; NET_FALLBACK=0; REPO_N=0
while read -r path _ name; do
  [ -n "${name:-}" ] || continue
  [ -d "$path/.git" ] || continue
  REMOTE="$(git -C "$path" remote | head -1)"
  git -C "$path" checkout -qB main "$REMOTE/main" 2>/dev/null || { echo "[FATAL] $path 分支切换失败"; exit 5; }
  REPO_N=$((REPO_N+1))
  ok=0
  for alt in "$path/.git/objects/info/alternates" ".repo/project-objects/$name.git/objects/info/alternates"; do
    [ -f "$alt" ] || continue
    if [ -d "$MDIR/repos/$name.git/objects" ]; then echo "  $path [本地对象]"; ok=1; fi
    break
  done
  if [ "$ok" -eq 1 ]; then LOCAL_HITS=$((LOCAL_HITS+1)); else NET_FALLBACK=$((NET_FALLBACK+1)); echo "  $path [网络回退]"; fi
done < <(repo list 2>/dev/null)
echo "【本地对象】检出仓 $REPO_N 个（本地对象命中 $LOCAL_HITS / 网络回退 $NET_FALLBACK），branch=main 断言全部通过"
echo "$GROUP" > "$MARKER"   # F-106：检出成功落组标记（守护依据）
elapsed
fi

# ---------- [6/6] 验证：git pull 幂等 + symbolic-ref 断言 ----------
if [ "$FROM_STEP" -le 6 ]; then
step 6 "验证"
cd "$HOSTDIR/work"
PULL_N=0
while read -r path _ name; do
  [ -n "${name:-}" ] || continue
  [ -d "$path/.git" ] || continue
  git -C "$path" pull --ff-only -q >/dev/null 2>&1 || { echo "[FATAL] git pull 幂等验证失败: $path"; exit 6; }
  BR="$(git -C "$path" symbolic-ref HEAD)"
  [ "$BR" = "refs/heads/main" ] || { echo "[FATAL] $path symbolic-ref 断言失败: $BR"; exit 6; }
  PULL_N=$((PULL_N+1))
  # F-106：alternates 相对化——不得含退役容器路径（/pd|/ws|/out）；相对行回解析后目标必须存在
  for alt in "$path/.git/objects/info/alternates" ".repo/project-objects/$name.git/objects/info/alternates"; do
    [ -f "$alt" ] || continue
    if grep -qE '^/(pd|ws|out)/' "$alt"; then echo "[FATAL] $path alternates 仍含退役容器路径(/pd|/ws|/out): $(paste -sd' ' "$alt")"; exit 6; fi
    while IFS= read -r ln; do
      [ -n "$ln" ] || continue
      case "$ln" in /*) continue;; esac
      TGT="$(readlink -f "$(dirname "$alt")/../$ln")"
      [ -d "$TGT" ] || { echo "[FATAL] $path alternates 相对行回解析失败: $ln -> $TGT"; exit 6; }
    done < "$alt"
    break
  done
done < <(repo list 2>/dev/null)
# F-100 T10「形态一致」三连：对落位裸仓逐仓 git fsck --full / rev-parse HEAD / log -1 --oneline
FSCK_N=0
for r in "$MDIR"/repos/*/*.git; do
  [ -d "$r" ] || continue
  git -C "$r" fsck --full >/dev/null 2>&1 || { echo "[FATAL] fsck --full 失败: $r"; exit 6; }
  git -C "$r" rev-parse HEAD >/dev/null 2>&1 || { echo "[FATAL] rev-parse HEAD 失败: $r"; exit 6; }
  git -C "$r" log -1 --oneline >/dev/null 2>&1 || { echo "[FATAL] log -1 失败: $r"; exit 6; }
  echo "  [fsck] OK $(basename "$r") HEAD=$(git -C "$r" rev-parse --short HEAD)"
  FSCK_N=$((FSCK_N+1))
done
[ "$FSCK_N" -ge 1 ] || { echo "[FATAL] 落位目录无裸仓: $MDIR/repos"; exit 6; }
echo
echo "================【DEMO PASS】================"
echo " 组:            $GROUP"
echo " 镜像:          $IMG"
echo " 整包 sha256:   $SHA"
echo " 落位顶层:      $MDIR（manifests/ + repos/ + tools/ + README.txt）"
echo " 裸仓镜像:      $MDIR/repos（$(find "$MDIR/repos" -mindepth 2 -maxdepth 2 -name '*.git' | wc -l) 仓，$(du -sh "$MDIR/repos" | cut -f1)）"
echo " 检出工作区:    $HOSTDIR/work（仓 $REPO_N，branch=main，本地对象命中 ${LOCAL_HITS:-0}）"
echo " git pull 幂等: $PULL_N 仓全部通过 + symbolic-ref=refs/heads/main + alternates 相对化断言通过"
echo " 完整性 fsck: $FSCK_N 仓 OK（fsck --full + rev-parse + log 三连）"
echo "============================================="
echo "总耗时 $((SECONDS-T0_ALL))s"
fi
