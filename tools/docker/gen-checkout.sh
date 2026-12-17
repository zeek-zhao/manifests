#!/bin/bash
# gen-checkout.sh — F-100 v3：生成 checkout.sh（docker 链检出器，语义对齐旧链 F-95/97/99e/n）。
# 用法: bash tools/docker/gen-checkout.sh -m <fixture-manifest-git-url> -g <组> [--reference <mirror根>] -o <workdir>
# 生成的 workdir/checkout.sh 用法: bash checkout.sh（在 workdir 内执行；幂等可重复）。
# F-106：①无 CHECKOUT_WS（脚本目录即工作区）；②落位组展示（读落位根 pool-landing.json LEDGER）；
# ③前置守护：工作区已属其他组→报错退出（CHECKOUT_FRESH=1 例外覆盖）；④--user 直通由调用方负责，脚本不涉身份。
set -euo pipefail
MURL=""; GROUP=""; REF=""; OUT=""
while [ $# -gt 0 ]; do case "$1" in
  -m) MURL="$2"; shift 2;; -g) GROUP="$2"; shift 2;; --reference) REF="$2"; shift 2;; -o) OUT="$2"; shift 2;;
  *) echo "未知参数 $1" >&2; exit 2;;
esac; done
[ -n "$MURL" ] && [ -n "$GROUP" ] && [ -n "$OUT" ] || { echo "用法: gen-checkout.sh -m <manifest-git> -g <组> [--reference mirror] -o <workdir>" >&2; exit 2; }
mkdir -p "$OUT"
MURL_ABS="$MURL"
if [ -n "$REF" ]; then REF_ABS="$REF"; [ -d "$REF" ] && REF_ABS="$(cd "$REF" && pwd)"; else REF_ABS=""; fi
OUT_ABS="$(cd "$OUT" && pwd)"
cat > "$OUT/checkout.sh" <<CHECKOUT
#!/bin/bash
# checkout.sh — 自动生成（gen-checkout.sh；组=$GROUP manifest=$MURL_ABS reference=${REF_ABS:-无}）
# F-106：检出守护 + 落位组展示；工作区=本脚本所在目录；重复执行幂等。
set -u
cd "\$(dirname "\$(readlink -f "\$0")")"
git config --global --add safe.directory '*' 2>/dev/null || true
FIXTURE_URL="$MURL_ABS"; GROUP="$GROUP"; REFERENCE="$REF_ABS"
MARKER=".pool-group"

# ---- 前置守护：检出前核对工作区归属 ----
if [ -f "\$MARKER" ]; then
  OLDGRP="\$(cat "\$MARKER")"
  if [ "\$OLDGRP" != "\$GROUP" ] && [ "\${CHECKOUT_FRESH:-0}" != "1" ]; then
    echo "CONFLICT 本工作区已属于组【\$OLDGRP】，当前要检出组【\$GROUP】。"
    echo "  如确认覆盖更新，请用: CHECKOUT_FRESH=1 bash checkout.sh（或换新目录）"; exit 5
  fi
  [ "\$OLDGRP" != "\$GROUP" ] && echo "FRESH_OVERRIDE 已有组【\$OLDGRP】工作树，按 CHECKOUT_FRESH=1 覆盖更新为【\$GROUP】"
else
  # 无标记但已有检出内容（他处手工检出）→ 拒绝（fresh 例外）
  if [ -d .repo ] && [ "\${CHECKOUT_FRESH:-0}" != "1" ]; then
    echo "CONFLICT 目录已有 .repo 检出内容但无组标记（可能来自其他组）。"
    echo "  如确认覆盖，请用: CHECKOUT_FRESH=1 bash checkout.sh（或换新目录）"; exit 5
  fi
fi

# ---- 落位组展示（LEDGER：落位根 pool-landing.json）----
if [ -n "\$REFERENCE" ] && [ -f "\$REFERENCE/pool-landing.json" ]; then
  echo "【已落位组】"
  python3 - "\$REFERENCE/pool-landing.json" <<'PYLED' || true
import json, sys
d = json.load(open(sys.argv[1], encoding='utf-8'))
for g in sorted(d):
    e = d[g]
    print(f"  {g}: tag={e.get('tag','-')} repos={len(e.get('repos', []))} last={e.get('last_at','-')}")
PYLED
fi

echo "\$GROUP" > "\$MARKER"   # 守护通过即落组标记（检出中断也可识别归属，幂等重跑放行同组）
INIT_ARGS="-u \$FIXTURE_URL -m manifests/default.xml -b main --groups=\$GROUP"
[ -n "\$REFERENCE" ] && [ -d "\$REFERENCE" ] && INIT_ARGS="\$INIT_ARGS --reference=\$REFERENCE"
echo "REPO_INIT \$INIT_ARGS"
repo init \$INIT_ARGS >/dev/null 2>&1 || { echo "FAIL repo init（manifest 源不可用: \$FIXTURE_URL）"; exit 3; }
# F-99n/F-106：sync 前预置 alternates 真身行与协商 refs——私有仓/受限网络下 fetch 失败可 local-only 检出
python3 - "\$REFERENCE/repos" <<'PYSEED' || true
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
repo sync -c -l -j4 2>&1 | grep -Ev '^(Fetching|Checking out|From )' || true   # fetch 失败仓用本地对象兜底检出
LOCAL_HITS=0; NET_FALLBACK=0; REPO_N=0
repo list 2>/dev/null | while read -r path _sep name; do
  [ -n "\${name:-}" ] || continue
  [ -d "\$path/.git" ] || continue
  REMOTE="\$(git -C "\$path" remote | head -1)"
  if git -C "\$path" checkout -qB main "\$REMOTE/main" 2>/dev/null \
     || git -C "\$path" checkout -qB main mirror-seed/head 2>/dev/null \
     || git -C "\$path" checkout -qB main 2>/dev/null; then
    echo "BRANCH \$path -> main"
  else
    echo "WARN \$path 分支切换失败（detached）"
  fi
  git -C "\$path" pull --ff-only -q >/dev/null 2>&1 || true   # 幂等：重复执行无副作用
  ok=0
  if [ -n "\$REFERENCE" ]; then
    # F-99n：真身在 .repo/project-objects/<name>.git（repo 自写 .repo/projects/ 下无独立对象目录）
    alt=".repo/project-objects/\$name.git/objects/info/alternates"
    real="\$REFERENCE/\$name/objects"; [ -d "\$real" ] || real="\$REFERENCE/\$name.git/objects"   # repo list 的 name 可能无 .git 后缀
    if [ -d "\$real" ]; then
      mkdir -p "\$(dirname "\$alt")"
      grep -qsxF "\$real" "\$alt" 2>/dev/null || echo "\$real" >> "\$alt"
      echo "CHECKOUT_OK \$path [本地对象]"; ok=1
    fi
  fi
  [ "\$ok" -eq 0 ] && echo "CHECKOUT_OK \$path [网络回退]"
done | { while read -r line; do
    echo "\$line"
    case "\$line" in
      *"[本地对象]") LOCAL_HITS=\$((LOCAL_HITS+1)); REPO_N=\$((REPO_N+1));;
      *"[网络回退]") NET_FALLBACK=\$((NET_FALLBACK+1)); REPO_N=\$((REPO_N+1));;
    esac
  done
  echo "【检出统计】仓数 \$REPO_N（本地对象命中 \$LOCAL_HITS / 网络回退 \$NET_FALLBACK）"; }
echo "自查: cat .repo/project-objects/*/*.git/objects/info/alternates"
CHECKOUT
chmod 0755 "$OUT/checkout.sh"
echo "GEN_CHECKOUT_OK $OUT/checkout.sh（组 $GROUP）"
