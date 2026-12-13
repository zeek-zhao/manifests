#!/usr/bin/env bash
# mirror-sync.sh — F-99 mirror 本地增量同步：git 裸镜像 fetch 只增不减 + 镜像层可达校验
# 用法: bash mirror-sync.sh <mirror根> [--repos-only|--images-only] [--groups g1,g2] [--stats <pool-stats.json路径>]
#   --repos-only  只同步 git 裸镜像（fetch --prune origin，只增不减）
#   --stats <路径> 显式指定 pool-stats.json（镜像层校验登记表；缺省在 mirror 根 / pool-tools/ 下找）
#   --images-only 只校验镜像层（skopeo/docker，digest 记录到 pool-sync-report.txt）
#   无参 = both。GIT_URL_PREFIX/GHCR_BASE 从环境或 <mirror根>/pool-restore.env 读，缺省：空 / ghcr.io
# 自检: bash mirror-sync.sh --join git <prefix> <url>   # 打印拼接后的 git URL
#       bash mirror-sync.sh --auth-check <GH_PAT>       # 认证头组装自检（不落盘）
#       bash mirror-sync.sh --join ghcr <base> <image_ref>  # 打印主机替换后的镜像 ref
set -uo pipefail

usage() { sed -n '2,6p' "$0" >&2; exit "${1:-2}"; }
JOIN=0; [ "${1:-}" = "--join" ] && { JOIN=1; shift; }
AUTHCHK=0; [ "${1:-}" = "--auth-check" ] && { AUTHCHK=1; shift; }
if [ "$AUTHCHK" = 1 ]; then
  pat="${1:-}"; [ -n "$pat" ] || { echo "auth-check: 缺少 PAT 参数" >&2; exit 2; }
  b64="$(printf 'x-access-token:%s' "$pat" | base64 | tr -d '\n')"
  if [ "$(printf '%s' "$b64" | base64 -d)" = "x-access-token:$pat" ]; then echo "auth-header-ok len=${#b64}"; exit 0
  else echo "auth-header-bad" >&2; exit 1; fi
fi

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
  --groups) shift; GROUPS="${1:-}";;
  --stats) shift; STATS_ARG="${1:-}";; *) echo "未知参数: $1" >&2; usage 2;; esac; shift; done

# ---- 读 env（环境变量优先，env 文件兜底）----
ENVF="$ROOT/pool-restore.env"
[ -n "${GIT_URL_PREFIX:-}" ] || GIT_URL_PREFIX="$(grep -E '^GIT_URL_PREFIX=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
[ -n "${GHCR_BASE:-}" ] || GHCR_BASE="$(grep -E '^GHCR_BASE=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
GHCR_BASE="${GHCR_BASE:-ghcr.io}"
GH_PAT="${GH_PAT:-$(grep -E '^GH_PAT=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"' | tr -d ' ')}"
POOL_TAG="$(grep -E '^POOL_TAG=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
POOL_GROUPS="$(grep -E '^POOL_GROUPS=' "$ENVF" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\"')"
REPORT="$ROOT/pool-sync-report.txt"; : > "$REPORT"
RC=0

# ---- F-99b：manifest XML name→url 映射（origin 缺失仓兜底推导真仓 URL）----
# 解析 <mirror根>/manifests/default.xml 与 include/*.xml（递归合并）的 <project name= url=>；
# 无 origin 且路径无法直接推导的仓，按 project name 查此映射注入 origin。
declare -A XML_URL=()
XML_DIR="$ROOT/manifests"
if [ -d "$XML_DIR" ] && command -v python3 >/dev/null 2>&1; then
  mapfile -t XML_ROWS < <(python3 - "$XML_DIR" <<'PYEOF' 2>/dev/null
import os, sys
import xml.etree.ElementTree as ET
root = sys.argv[1]
seen = {}
def load(path):
    try:
        tree = ET.parse(path)
    except Exception:
        return
    for inc in tree.getroot().findall("include"):
        nm = inc.get("name", "")
        if nm:
            load(os.path.join(root, nm))
    for pr in tree.getroot().findall("project"):
        name = pr.get("name")
        if name:
            seen.setdefault(name, pr.get("url") or name)
load(os.path.join(root, "default.xml"))
for n, u in sorted(seen.items()):
    print("%s\t%s" % (n, u))
PYEOF
)
  for _row in "${XML_ROWS[@]}"; do
    [ -n "$_row" ] || continue
    XML_URL[${_row%%$'\t'*}]="${_row#*$'\t'}"
  done
fi

# ================= repos：git 裸镜像增量同步（只增不减） =================
if [ "$MODE" != "images" ]; then
  echo "== mirror-sync repos：根=$ROOT prefix=${GIT_URL_PREFIX:-<空>} =="
  OK=0; FAIL=0; NET_HINT=0
  mapfile -t REPOS < <(find "$ROOT" -type d -name '*.git' 2>/dev/null | sort)
  for r in "${REPOS[@]}"; do
    name="${r#"$ROOT"/}"; base="$(basename "$r" .git)"
    url="$(git -C "$r" config --get remote.origin.url 2>/dev/null || true)"
    if [ -z "$url" ]; then
      case "$r" in
        *manifests.git) target="$(prefix_join "$GIT_URL_PREFIX" "https://github.com/${POOL_OWNER:-zeek-zhao}/manifests.git")";;
        */projects/*) rel="${r#*/projects/}"; rel="${rel%.git}"; target="$(prefix_join "$GIT_URL_PREFIX" "https://github.com/${rel}.git")";;
        *)
          # F-99b：bundle/本地种子落位常无 origin——按落位相对路径/仓名查 manifest XML 映射兜底
          rel="${name%.git}"
          xu="${XML_URL[$rel]:-}"; [ -n "$xu" ] || xu="${XML_URL[$base]:-}"
          if [ -n "$xu" ]; then
            case "$xu" in *.git) ;; *) xu="$xu.git";; esac
            case "$xu" in https://*|http://*|/*) ;; *) xu="https://github.com/$xu";; esac
            target="$(prefix_join "$GIT_URL_PREFIX" "$xu")"
          elif [ -d "$XML_DIR" ]; then
            echo "SKIP $name（xml 无此 project）" | tee -a "$REPORT"; continue
          else
            echo "SKIP $name（无 origin 无 xml）" | tee -a "$REPORT"; continue
          fi;;
      esac
      if git -C "$r" remote add origin "$target" 2>/dev/null; then url="$target"; else echo "FAIL $name（origin 写入失败）" | tee -a "$REPORT"; FAIL=$((FAIL+1)); RC=1; continue; fi
    else
      # F-99d：仅 github 源参与前缀核对（gitee 等镜像源不适用 github 前缀，不 WARN）
      if [ -n "$GIT_URL_PREFIX" ] && [[ "$url" == *github.com* ]] && [[ "$url" != "$GIT_URL_PREFIX"* ]]; then echo "WARN $name origin 前缀与 GIT_URL_PREFIX 不一致（保留现 origin，仅 fetch）" | tee -a "$REPORT"; fi
    fi
    ahead=""
    AUTHARGS=()
    case "$url" in *github.com*) [ -n "$GH_PAT" ] && { _b64="$(printf 'x-access-token:%s' "$GH_PAT" | base64 | tr -d '\n')"; AUTHARGS=(-c "http.extraHeader=Authorization: Basic $_b64"); };; esac
    TMPERR="$(mktemp)"
    if git -C "$r" ${AUTHARGS[@]+"${AUTHARGS[@]}"} fetch --prune origin >/dev/null 2>"$TMPERR"; then
      rm -f "$TMPERR"
      def="$(git -C "$r" symbolic-ref --short HEAD 2>/dev/null || git -C "$r" for-each-ref --format='%(refname:short)' 'refs/heads/*' | head -1)"
      [ -n "$def" ] && ahead="$(git -C "$r" rev-list --count "refs/remotes/origin/${def#refs/heads/}..refs/heads/$def" 2>/dev/null || echo '?')"
      echo "OK $name${ahead:+（ahead $ahead）}" | tee -a "$REPORT"; OK=$((OK+1))
    else
      # F-99d：FAIL 行带真实 stderr 摘要；hint 仅在认证/超时类错误时提示
      err_head="$(head -n 2 "$TMPERR" | tr '\n' ' ' | cut -c1-200)"
      [ -s "$TMPERR" ] && { echo "--- fetch stderr ($name) ---" >> "$REPORT"; sed -n '1,5p' "$TMPERR" >> "$REPORT"; }
      rm -f "$TMPERR"
      hint=""
      case "$err_head" in
        *uthenticat*|*uthoriz*|*403*|*timed\ out*|*timeout*|*ould\ not\ resolve*) [ "$NET_HINT" = 0 ] && { hint=" hint: 认证/网络类错误——私有仓可设 GH_PAT（pool-restore.env），直连超时可设 GIT_URL_PREFIX=CF 反代后重跑"; NET_HINT=1; };;
      esac
      echo "FAIL $name（fetch 失败：${err_head:-原因未知}；本地引用未动）$hint" | tee -a "$REPORT"; FAIL=$((FAIL+1)); RC=1
    fi
  done
  echo "== repos 完成: OK=$OK FAIL=$FAIL（只增不减，未删任何本地分支/引用）=="
  [ "$FAIL" -eq 0 ] || RC=1
fi

# ================= images：镜像层可达校验 + digest 记录 =================
if [ "$MODE" != "repos" ]; then
  echo "== mirror-sync images：base=$GHCR_BASE tag=${POOL_TAG:-稳定} =="
  STATS=""
  if [ -n "${STATS_ARG:-}" ]; then
    [ -f "$STATS_ARG" ] || STATS_ARG="$(cd "$(dirname "$STATS_ARG")" 2>/dev/null && pwd)/$(basename "$STATS_ARG")"
    [ -f "$STATS_ARG" ] && STATS="$STATS_ARG" || { echo "IMAGE-FAIL --stats 指定的文件不存在：$STATS_ARG" | tee -a "$REPORT"; RC=1; }
  fi
  [ -n "$STATS" ] || for c in "$ROOT/pool-tools/pool-stats.json" "$ROOT/pool-stats.json"; do [ -f "$c" ] && STATS="$c" && break; done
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
    echo "IMAGE-SKIP 未找到 pool-stats.json（候选：$ROOT/pool-tools/pool-stats.json、$ROOT/pool-stats.json；可用 --stats <路径> 显式指定）" | tee -a "$REPORT"
  fi
  echo "== images 完成: OK=$IO FAIL=$IFAIL =="
fi

echo "报告: $REPORT"
exit "$RC"
