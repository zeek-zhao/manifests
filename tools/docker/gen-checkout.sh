#!/bin/bash
# gen-checkout.sh — F-100 v3：生成 checkout.sh（docker 链检出器，语义对齐旧链 F-95/97/99e/n）。
# 用法: bash tools/docker/gen-checkout.sh -m <fixture-manifest-git-url> -g <组> [--reference <mirror根>] -o <workdir>
# 生成的 workdir/checkout.sh 用法: bash checkout.sh（在 workdir 内执行；幂等可重复）。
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
set -u
cd "\${CHECKOUT_WS:-\$PWD}"
git config --global --add safe.directory '*' 2>/dev/null || true
FIXTURE_URL="$MURL_ABS"; GROUP="$GROUP"; REFERENCE="$REF_ABS"
INIT_ARGS="-u \$FIXTURE_URL -m manifests/default.xml -b main --groups=\$GROUP"
[ -n "\$REFERENCE" ] && [ -d "\$REFERENCE" ] && INIT_ARGS="\$INIT_ARGS --reference=\$REFERENCE"
echo "REPO_INIT \$INIT_ARGS"
repo init \$INIT_ARGS >/dev/null 2>&1 || { echo "FAIL repo init（manifest 源不可用: \$FIXTURE_URL）"; exit 3; }
repo sync -c -j4 2>&1 | grep -Ev '^(Fetching|Checking out|From )' || true
LOCAL_HITS=0; NET_FALLBACK=0; REPO_N=0
repo list 2>/dev/null | while read -r path _sep name; do
  [ -n "\${name:-}" ] || continue
  [ -d "\$path/.git" ] || continue
  REMOTE="\$(git -C "\$path" remote | head -1)"
  git -C "\$path" checkout -qB main "\$REMOTE/main" 2>/dev/null || echo "WARN \$path 分支切换失败（detached）"
  echo "BRANCH \$path -> main"
  git -C "\$path" pull --ff-only -q >/dev/null 2>&1 || true   # 幂等：重复执行无副作用
  ok=0
  if [ -n "\$REFERENCE" ]; then
    for alt in "\$path/.git/objects/info/alternates" ".repo/projects/\$path.git.git/objects/info/alternates"; do
      if [ -f "\$alt" ]; then
        real="\$REFERENCE/\$name.git/objects"
        if [ -d "\$real" ]; then
          grep -qsxF "\$real" "\$alt" || echo "\$real" >> "\$alt"
          echo "CHECKOUT_OK \$path [本地对象]"; ok=1
        fi
        break
      fi
    done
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
echo "自查: cat .repo/projects/*/*.git.git/objects/info/alternates"
CHECKOUT
chmod 0755 "$OUT/checkout.sh"
echo "GEN_CHECKOUT_OK $OUT/checkout.sh（组 $GROUP）"
