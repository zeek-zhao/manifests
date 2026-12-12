#!/usr/bin/env bash
# mirror-sync.sh — F-99 mirror 本地增量同步：git 裸镜像 fetch 只增不减 + 镜像层可达校验
# 用法: bash mirror-sync.sh <mirror根> [--repos-only|--images-only] [--groups g1,g2]
#   --repos-only  只同步 git 裸镜像（fetch --prune origin，只增不减）
#   --images-only 只校验镜像层（skopeo/docker，digest 记录到 pool-sync-report.txt）
#   无参 = both。GIT_URL_PREFIX/GHCR_BASE 从环境或 <mirror根>/pool-restore.env 读，缺省：空 / ghcr.io
# 自检: bash mirror-sync.sh --join git <prefix> <url>   # 打印拼接后的 git URL
#       bash mirror-sync.sh --join ghcr <base> <image_ref>  # 打印主机替换后的镜像 ref
set -uo pipefail

usage() { sed -n '2,6p' "$0" >&2; exit "${1:-2}"; }
JOIN=0; [ "${1:-}" = "--join" ] && { JOIN=1; shift; }

# ---- F-99 prefix_join：GIT_URL_PREFIX 拼接（防呆：尾斜杠 / CF 全 URL / 纯主机头 / 绝对路径）----
prefix_join() { local p="$1" u="$2"
  [ -z "$p" ] && { printf '%s' "$u"; return 0; }
  p="${p%/}"
  case "$p" in
    *https://github.com)  printf '%s/%s' "$p" "${u#https://github.com/}" ;;   # CF 反代：拼原 URL 去头
    /http*|/[A-Za-z0-9_./-]*) printf '%s/%s' "$p" "${u#https://github.com/}" ;; # 本地路径前缀（测试）
    *://*)                printf '%s/%s' "$p" "$u" ;;                          # 站点前缀：拼完整原 URL
    *)                    printf 'https://%s/%s' "$p" "$u" ;;                  # 纯主机头
  esac
}
# ---- GHCR 主机替换：image_ref 的主机头换为 GHCR_BASE（默认 ghcr.io）----
ghcr_ref() { local b="${1:-ghcr.io}" r="$2"; b="${b#https://}"; b="${b#http://}"; b="${b%/}"
  printf '%s/%s' "$b" "${r#*ghcr.io/}"; }
if [ "$JOIN" = 1 ]; then _jm="$1"; shift
  if [ "$_jm" = git ]; then prefix_join "$1" "$2"; else ghcr_ref "$1" "$2"; fi; exit 0; fi

[ $# -ge 1 ] || usage 2
case "$1" in -h|--help) usage 0;; esac
ROOT="$1"; shift; [ -d "$ROOT" ] || { echo "错误: mirror 根不存在: $ROOT" >&2; exit 2; }
ROOT="$(cd "$ROOT" && pwd)"
MODE="both"; GROUPS=""
while [ $# -gt 0 ]; do case "$1" in
  --repos-only) MODE="repos";; --images-only) MODE="images";;
  --groups) shift; GROUPS="${1:-}";; *) echo "未知参数: $1" >&2; usage 2;; esac; shift; done

# ---- 读 env（环境变量优先，env 文件兜底）----
ENVF="$ROOT/pool-restore.env"
[ -n "${GIT_URL_PREFIX:-}" ] || GIT_URL_PREFIX="$(grep -E '^GIT_URL_PREFIX=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
[ -n "${GHCR_BASE:-}" ] || GHCR_BASE="$(grep -E '^GHCR_BASE=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
GHCR_BASE="${GHCR_BASE:-ghcr.io}"
POOL_TAG="$(grep -E '^POOL_TAG=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
POOL_GROUPS="$(grep -E '^POOL_GROUPS=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
REPORT="$ROOT/pool-sync-report.txt"; : > "$REPORT"
RC=0

# ================= repos：git 裸镜像增量同步（只增不减） =================
if [ "$MODE" != "images" ]; then
  echo "== mirror-sync repos：根=$ROOT prefix=${GIT_URL_PREFIX:-<空>} =="
  OK=0; FAIL=0
  mapfile -t REPOS < <(find "$ROOT" -type d -name '*.git' 2>/dev/null | sort)
  for r in "${REPOS[@]}"; do
    name="${r#"$ROOT"/}"; base="$(basename "$r" .git)"
    url="$(git -C "$r" config --get remote.origin.url 2>/dev/null || true)"
    if [ -z "$url" ]; then
      case "$r" in
        *manifests.git) target="$(prefix_join "$GIT_URL_PREFIX" "https://github.com/${POOL_OWNER:-zeek-zhao}/manifests.git")";;
        */projects/*) rel="${r#*/projects/}"; rel="${rel%.git}"; target="$(prefix_join "$GIT_URL_PREFIX" "https://github.com/${rel}.git")";;
        *) echo "SKIP $name（无 origin 且无法推导真仓 URL）" | tee -a "$REPORT"; continue;;
      esac
      if git -C "$r" remote add origin "$target" 2>/dev/null; then url="$target"; else echo "FAIL $name（origin 写入失败）" | tee -a "$REPORT"; FAIL=$((FAIL+1)); RC=1; continue; fi
    else
      if [ -n "$GIT_URL_PREFIX" ] && [[ "$url" != "$GIT_URL_PREFIX"* ]]; then echo "WARN $name origin 前缀与 GIT_URL_PREFIX 不一致（保留现 origin，仅 fetch）" | tee -a "$REPORT"; fi
    fi
    ahead=""
    if git -C "$r" fetch --prune origin >>"$REPORT" 2>&1; then
      def="$(git -C "$r" symbolic-ref --short HEAD 2>/dev/null || git -C "$r" for-each-ref --format='%(refname:short)' 'refs/heads/*' | head -1)"
      [ -n "$def" ] && ahead="$(git -C "$r" rev-list --count "refs/remotes/origin/${def#refs/heads/}..refs/heads/$def" 2>/dev/null || echo '?')"
      echo "OK $name${ahead:+（ahead $ahead）}" | tee -a "$REPORT"; OK=$((OK+1))
    else
      echo "FAIL $name（fetch 失败，本地引用未动）" | tee -a "$REPORT"; FAIL=$((FAIL+1)); RC=1
    fi
  done
  echo "== repos 完成: OK=$OK FAIL=$FAIL（只增不减，未删任何本地分支/引用）=="
  [ "$FAIL" -eq 0 ] || RC=1
fi

# ================= images：镜像层可达校验 + digest 记录 =================
if [ "$MODE" != "repos" ]; then
  echo "== mirror-sync images：base=$GHCR_BASE tag=${POOL_TAG:-稳定} =="
  STATS=""
  for c in "$ROOT/pool-tools/pool-stats.json" "$ROOT/pool-stats.json"; do [ -f "$c" ] && STATS="$c" && break; done
  IO=0; IFAIL=0
  if [ -n "$STATS" ] && command -v python3 >/dev/null 2>&1; then
    mapfile -t IMGS < <(python3 - "$STATS" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
vals = d.get("embedded", d) if isinstance(d.get("embedded"), dict) and len(d) == 1 else d
for k, v in d.items():
    if isinstance(v, dict) and v.get("image_ref"):
        print(k, v["image_ref"])
PYEOF
)
    for row in "${IMGS[@]}"; do
      img="${row%% *}"; ref="${row#* }"; ref="${ref#*://}"
      if [ -n "$POOL_TAG" ]; then ref="${ref%:*}:${img}-${POOL_TAG}"; fi
      if [ -n "$GROUPS" ]; then keep=0; IFS=',' read -ra gs <<< "$GROUPS"; for g in "${gs[@]}"; do [ "$img" = "${g// /}" ] && keep=1; done; [ "$keep" = 1 ] || continue; fi
      ref="$(ghcr_ref "$GHCR_BASE" "$ref")"
      if command -v skopeo >/dev/null 2>&1; then
        dg="$(skopeo inspect --format '{{.Digest}}' "docker://$ref" 2>/dev/null)"
      else
        dg=""; docker pull -q "$ref" >/dev/null 2>&1 && dg="(docker-pulled)"
      fi
      if [ -n "$dg" ]; then echo "IMAGE-OK $ref digest=$dg" | tee -a "$REPORT"; IO=$((IO+1))
      else echo "IMAGE-FAIL $ref（skopeo/docker 均不可达）" | tee -a "$REPORT"; IFAIL=$((IFAIL+1)); RC=1; fi
    done
  else
    echo "IMAGE-SKIP 未找到 pool-stats.json（镜像层校验需要 image:tag 登记表）" | tee -a "$REPORT"
  fi
  echo "== images 完成: OK=$IO FAIL=$IFAIL =="
fi

echo "报告: $REPORT"
exit "$RC"
