#!/usr/bin/env bash
# pool-installer.sh — 镜像池独立安装器（零仓库克隆；TSK-20261129-022）
# 依赖：bash + curl + docker（落位另需 git）。用法：
#   pool-installer.sh [--list-only] [--group <g>] [--repos <a,b>] [--key-dir <dir>] [--mirror <prefix>]
#                     [--date <YYYYMMDD>] [--yes] [--force] [--version]
set -euo pipefail
# unbound 兜底（M25-01：外部可选变量统一默认值，禁裸引用）
JWE_KEY="${JWE_KEY:-}"
POOL_KEY_DIR="${POOL_KEY_DIR:-}"
KEY_DIR_ARG="${KEY_DIR_ARG:-}"

# 代理候选（C-2 单一来源：优先读 config/config.yaml 经 pool_config.proxy_candidates()；
# kit 脱离仓库运行时回退内嵌默认，ghcr.nju.edu.cn 为用户指定必选）
MIRROR_CANDIDATES=()
while IFS= read -r _line; do
  [ -n "$_line" ] && MIRROR_CANDIDATES+=("$_line")
done < <(python3 - 2>/dev/null <<'PY' || true
import sys, os
sys.path.insert(0, "tools")
try:
    from pool_config import proxy_candidates
    for host, desc in proxy_candidates():
        print("%s:%s" % (host, desc))
except Exception:
    sys.exit(1)
PY
)
if [ "${#MIRROR_CANDIDATES[@]}" -eq 0 ]; then
  MIRROR_CANDIDATES=("ghcr.nju.edu.cn:南京大学镜像站（默认推荐）" "docker.m.daocloud.io:DaoCloud 镜像站" "ghfast.top:GhFast 加速" "docker.1ms.run:1MS 镜像站")
fi
# M32：POOL_PROXIES 环境变量追加自定义代理（逗号分隔 host:描述 或仅 host）
if [ -n "${POOL_PROXIES:-}" ]; then
  while IFS= read -r _px; do
    [ -n "$_px" ] || continue
    case "$_px" in *:*) ;; *) _px="$_px:自定义代理" ;; esac
    MIRROR_CANDIDATES+=("$_px")
  done < <(echo "${POOL_PROXIES}" | tr ',' '\n')
fi
IMAGE="ghcr.io/zeek-zhao/manifests"
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 GROUP_ARG="" REPOS_ARG="" TOOLS_DIR="./pool-tools"
PKG="kit"; CTD="ctd-decoder"; KIT_REF=""

while [ $# -gt 0 ]; do case "$1" in
  --list-only) LIST_ONLY=1;; --group) GROUP_ARG="$2"; shift;; --repos) REPOS_ARG="$2"; shift;;
  --mirror) MIRROR="$2"; shift;; --date) DATE_TAG="$2"; shift;; --yes) ASSUME_YES=1;;
  --force) FORCE=1;; --key-dir) KEY_DIR_ARG="$2"; shift;; --kit-ref) KIT_REF="$2"; shift;; --version) echo "pool-installer v1.2（M27）"; exit 0;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done

echo "== [1/6] 环境自检 =="
# P2：docker 改为可选——无 docker 时解 kit 走 registry-API 兜底（kit_pull.py），不再硬依赖。
# curl/git/python3 必需（git 仅落位裸仓需要，缺时提示但不阻断早期流程）。
for c in curl python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（必需）"; exit 1; }
done
command -v git >/dev/null || echo "提示: 未找到 git（仅本地 mirror 落位需要，可稍后安装）"
if command -v docker >/dev/null; then echo "OK: docker/curl/python3（git=$([ -x "$(command -v git 2>/dev/null)" ] && echo 有 || echo 无)）"; else echo "OK: curl/python3（无 docker，解 kit 将走 registry-API 兜底）"; fi
HAS_DOCKER=0; command -v docker >/dev/null && HAS_DOCKER=1

# 密钥环节（M27 目录化：只读引用用户给的目录，不复制不移动）
# K-3：探测函数保留在此，但“是否询问 JWE 私钥”后移到选仓之后——仅当勾选子集含加密仓时才问。
key_dir_probe() {  # $1=目录或密钥文件路径（Windows 反斜杠自动归一）→ 命中则 echo 密钥所在目录
  local p="${1//\\//}"
  [ -n "$p" ] || return 1
  if [ -f "$p" ]; then
    case "$(basename "$p")" in jwe.key|key.txt) dirname "$p"; return 0;; *) return 1;; esac
  fi
  { [ -f "$p/jwe.key" ] || [ -f "$p/key.txt" ]; } && { echo "$p"; return 0; }
  return 1
}
KEY_FOUND=""
# K-3/K-5：key 询问后移到选仓之后——仅勾选含加密仓时才问，交互模式必问完整路径（空输入重问）。
# JWE 私钥（还原 ghcr 加密层）与 GitHub PAT（拉取私有包/克隆 manifest/回推）是两类不同凭证，分层处理。
# --key-dir 给了就先探测（不询问）；交互询问推迟到 [5/6] 勾选完成且确有加密仓时。
if [ -n "$KEY_DIR_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_DIR_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key-dir 指定路径未找到 jwe.key / key.txt"; exit 1; }
fi

echo "== [2/6] 代理配置 =="
probe() { local c; c=$(curl -sm 8 -o /dev/null -w "%{http_code}" "${1:-https://ghcr.io}/v2/" 2>/dev/null); [ "$c" = 200 ] || [ "$c" = 401 ]; }
echo "可选连接方式："
echo "  0) 直连 ghcr.io（推荐）"
i=1; for c in "${MIRROR_CANDIDATES[@]}"; do echo "  $i) 镜像代理 ${c%%:*}  ${c#*:}（仅 docker pull）"; i=$((i+1)); done
if probe ""; then echo "  （探测: ghcr.io 直连可用）"; else echo "  （探测: ghcr.io 直连失败，建议选代理）"; fi
# K-3：非交互模式必须给 --group；--key-dir 可选（全 public 组无需 JWE 私钥，缺 key 只跳过加密仓）。
[ "$ASSUME_YES" = 1 ] && [ -z "$GROUP_ARG" ] && { echo "非交互模式需要 --group（--key-dir 可选，全公开仓无需密钥）" >&2; exit 1; }
if [ "$ASSUME_YES" = 1 ]; then
  echo "非交互模式：直连 ghcr.io（--key-dir 未给则仅还原公开仓）"
  pick=0
else
while :; do
  read -rp "选择连接方式编号（0=直连）: " pick
  case "$pick" in "") echo "不能为空，请重新输入"; continue ;; *[!0-9]*) echo "无效编号「$pick」，请重新输入"; continue ;; esac
  [ "$pick" -le "${#MIRROR_CANDIDATES[@]}" ] || { echo "编号超范围，请重新输入"; continue; }
  break
done
if [ "$pick" = 0 ]; then
  MIRROR=""
  echo "当前模式: 直连 ghcr.io"
else
  MIRROR="${MIRROR_CANDIDATES[$((pick-1))]%%:*}"
  echo "当前镜像源: $MIRROR（docker pull 走代理；API 还原链仍直连 ghcr.io）"
fi
fi
# docker pull 走 mirror 前缀（kit 无加密层，mirror 可用）；API 还原链始终直连 ghcr.io
# （实测：ghcr 代理站对 owner 路径的 API 直拉为"尽力而为"，直连为首选；如需强制 API 代理：export GHCR_BASE=https://<mirror>）
export GHCR_BASE="${GHCR_BASE:-https://ghcr.io}"
PULL_REF="${MIRROR:+$MIRROR/}ghcr.io/zeek-zhao/manifests"

echo "== [3/6] 拉取工具包并解出 =="
# kit 默认拉固定 tag :kit（CI sync 最新稳定版）；--date 仅作用于池镜像 tag（M31：默认最新功能）
IMG_REF="${KIT_REF:-${PULL_REF}:kit}"
# 完整性校验（M26-01：关键文件缺失自动降级强制重取；M26-02：复用时 checksums 仅警告）
# C-1：kit 打包清单以 config.yaml(kit.files) 为权威源；kit 脱离仓库运行时回退内嵌默认。
KIT_FILES="pool_restore.py pool_mirror.py pool_installer.py pool-installer.sh ctd-decoder README.txt checksums.txt"
_kit_from_yaml=$(python3 - 2>/dev/null <<'PY' || true
import sys
sys.path.insert(0, "tools")
try:
    from pool_config import kit_files
    print(" ".join(kit_files()))
except Exception:
    sys.exit(1)
PY
)
[ -n "$_kit_from_yaml" ] && KIT_FILES="$_kit_from_yaml"
kit_ok() { for f in $KIT_FILES; do [ -f "$TOOLS_DIR/$f" ] || return 1; done; return 0; }
if [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then
  if ! kit_ok; then
    echo "检测到 $TOOLS_DIR 不完整（缺关键文件，可能为密钥放置目录或旧版布局）——自动降级为强制重取"
    FORCE=1
  elif ! (cd "$TOOLS_DIR" && sha256sum -c checksums.txt >/dev/null 2>&1); then
    echo "警告: 复用目录 checksums 校验未通过（跨机拷贝差异请忽略）；如异常可用 --force 重取"
  fi
fi
# P2：registry-API 解 kit 兜底（无 docker 时用 urllib 直接拉 OCI 层，无需 docker 守护进程）。
# kit 镜像 = FROM scratch + COPY ... /kit/（单层，层内路径 kit/<file>）；self-contained，不依赖 pool_restore。
kit_pull_registry() {  # $1=image_ref  $2=dest → 0 成功
  python3 - "$1" "$2" <<'PY' || return 1
import base64, io, json, sys, tarfile, urllib.request
ref, dest = sys.argv[1], sys.argv[2]
ref = ref if "/" in ref.rsplit(":", 1)[0] else "ghcr.io/zeek-zhao/" + ref
repo, tag = ref.rsplit(":", 1)[0].replace("https://", ""), ref.rsplit(":", 1)[1]
base = __import__("os").environ.get("GHCR_BASE", "https://ghcr.io")
accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
def fetch(url, tok=None):
    req = urllib.request.Request(url, headers={"Accept": accept})
    if tok: req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
def blob(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=120) as r: return r.read()
tok = fetch(base + "/token?service=ghcr.io&scope=repository:%s:pull" % repo)["token"]
man = fetch(base + "/v2/%s/manifests/%s" % (repo, tag), tok)
if "manifests" in man:
    cand = [m for m in man["manifests"] if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
    if len(cand) != 1: raise SystemExit("kit index 无法唯一定位平台层")
    man = fetch(base + "/v2/%s/manifests/%s" % (repo, cand[0]["digest"]), tok)
import os
os.makedirs(dest, exist_ok=True)
count = 0
for layer in man.get("layers", []):
    raw = blob(base + "/v2/%s/blobs/%s" % (repo, layer["digest"]), tok)
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for m in tf.getmembers():
            p = m.name.split("/")
            if len(p) < 2 or p[0] not in ("kit", "."): continue
            f = tf.extractfile(m)
            if f is None: continue
            rel = "/".join(p[1:])
            target = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as out: out.write(f.read())
            count += 1
print("registry-API 解包 %d 文件 -> %s" % (count, dest))
PY
}

if [ "$FORCE" = 1 ] || [ ! -d "$TOOLS_DIR" ]; then
  mkdir -p "$TOOLS_DIR"
  while :; do
    if [ "$HAS_DOCKER" = 1 ]; then
      docker pull -q "$IMG_REF" || echo "（远端拉取失败，尝试使用本地已有镜像）"
      if docker create --name pool-installer-tmp "$IMG_REF" true >/dev/null 2>&1 \
         && docker cp pool-installer-tmp:/kit/. "$TOOLS_DIR/" \
         && docker rm pool-installer-tmp >/dev/null; then
        break
      fi
      docker rm -f pool-installer-tmp >/dev/null 2>&1 || true
    else
      # 无 docker：registry-API 兜底直拉 kit 层
      if kit_pull_registry "$IMG_REF" "$TOOLS_DIR"; then break; fi
    fi
    [ "$ASSUME_YES" = 1 ] && { echo "--yes: 工具包重取失败即退出"; exit 1; }
    read -rp "工具包拉取/解包失败，重试(r) 或 退出(q): " _a
    case "$_a" in r|R) continue ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
  done
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt) || echo "警告: checksums 校验未通过（跨机差异请忽略）"
  [ -f "$TOOLS_DIR/ctd-decoder" ] && chmod +x "$TOOLS_DIR/ctd-decoder" 2>/dev/null || true
  [ -f "$TOOLS_DIR/pool-installer.sh" ] && chmod +x "$TOOLS_DIR/pool-installer.sh" 2>/dev/null || true
  echo "工具已就绪: $TOOLS_DIR"
  # 密钥保留提示（M26-03：解包为合并拷贝，用户放置的 key 不受影响）
  if [ -f "$TOOLS_DIR/key.txt" ] || [ -f "$TOOLS_DIR/jwe.key" ]; then
    echo "密钥保留: $TOOLS_DIR 中的 key.txt / jwe.key 未被覆盖——加密仓可还原"
  fi
else
  echo "复用 $TOOLS_DIR（--force 重取）"
fi

echo "== [4/6] 仓库清单（动态，来自镜像）=="
# 全量清单缓存：逐组 --list（编号菜单与仓菜单共用，不二次 API）
if [ -n "$GROUP_ARG" ]; then IFS=, read -ra POOL_GROUPS <<< "$GROUP_ARG"; else
  GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --list-groups > "$TOOLS_DIR/.groups.txt" 2>"$TOOLS_DIR/.groups.err" || {
    echo "组清单获取失败："; cat "$TOOLS_DIR/.groups.err"; exit 1; }
  mapfile -t POOL_GROUPS < "$TOOLS_DIR/.groups.txt"
fi
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 结束"; exit 0; }
declare -A GROUP_COUNTS=()
declare -A GROUP_REPOS=()
IDX=0
for g in "${POOL_GROUPS[@]}"; do
  IDX=$((IDX+1))
  GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$g" --list > "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true
  GROUP_COUNTS[$g]=$(grep -c "^  - " "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true)
  if [ "${GROUP_COUNTS[$g]}" = 0 ]; then
    echo "$IDX) $g（0 仓，清单获取失败）"
  else
    echo "$IDX) $g（${GROUP_COUNTS[$g]} 仓）"
  fi
done
if [ -n "$GROUP_ARG" ]; then
  IFS=, read -ra SELECTED <<< "$GROUP_ARG"; MULTI=0; [ "${#SELECTED[@]}" -gt 1 ] && MULTI=1
else
  echo "0) owner——我的全部仓库（公开+私有，跨组收集）"
  echo "可选组（编号，可多选：空格分隔如 1 2 3）："
  while :; do
    read -rp "选择组编号: " picks
    case "$picks" in "") echo "不能为空，请重新输入（选我的仓库输 0）"; continue ;; esac
    if [[ " $picks " == *" 0 "* && "$picks" != "0" ]]; then
      echo "0 只能单独输入（=owner 全克隆），不能与其它组编号组合——请重新输入"; continue
    fi
    if [ "$picks" = 0 ]; then
      OWNER_PREFIX="$(echo "$IMAGE" | cut -d/ -f2)"
      echo "-- owner 模式：收集 $OWNER_PREFIX 名下全部仓库（逐组清单过滤）--"
      # M32/K-5：GitHub PAT 只用于拉私有包/克隆 manifest/回推——与解加密层的 JWE 私钥不同，分层说明。
      # （ghcr 匿名 token 拉私有包 403）——未注入 GH_PAT 时交互必问（屏蔽回显）
      # §4：GH_PAT 变量名由 config.yaml credentials.ghcr_env 声明，脚本侧沿用该约定（shell 不解析 YAML）。
      if [ -z "${GH_PAT:-}" ]; then
        echo "【凭证二 / GitHub PAT】仅用于拉私有包、克隆 manifest 仓与回推代码；与解加密层的 JWE 私钥(jwe.key)不同、不可互换。"
        printf "请输入 GitHub PAT（访问私有仓必需；回车=仅还原公开仓）: "
        read -rs GH_PAT_INPUT
        echo
        if [ -n "$GH_PAT_INPUT" ]; then
          export GH_PAT="$GH_PAT_INPUT"
        else
          echo "（未提供 PAT：私有仓将被跳过或失败，仅公开仓可还原）"
        fi
      fi
      OWNER_LIST=""; OWNER_PLAN=""; OWNER_GROUPS=()
      for g in "${POOL_GROUPS[@]}"; do
        GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$g" --list --owner "$OWNER_PREFIX" > "$TOOLS_DIR/.list-owner-$g.txt" 2>/dev/null || true
        grep '^  - ' "$TOOLS_DIR/.list-owner-$g.txt" > "$TOOLS_DIR/.list-owner-rows-$g.txt" || true
        gr=""
        while IFS= read -r line; do
          nm=$(echo "$line" | sed 's/^  - \([^ ]*\).*/\1/')
          [ -n "$nm" ] || continue
          OWNER_LIST="$OWNER_LIST $nm"; gr="$gr,$nm"
        done < "$TOOLS_DIR/.list-owner-rows-$g.txt"
        if [ -n "$gr" ]; then
          gr="${gr#,}"
          OWNER_PLAN="$OWNER_PLAN;$g:$gr"
          OWNER_GROUPS+=("$g")
        fi
      done
      [ -n "$(echo "$OWNER_LIST" | tr -d ' ')" ] || { echo "owner 名下无池内仓库"; continue; }
      REPOS_ARG=$(echo "$OWNER_LIST" | tr ' ' '\n' | sed '/^$/d' | paste -sd, -)
      echo "owner 模式已选 ${#OWNER_GROUPS[@]} 组共 $(echo "$OWNER_LIST" | wc -w) 仓: $REPOS_ARG"
      SELECTED=("${OWNER_GROUPS[@]}"); MULTI=1 OWNER_MODE=1  # owner=跨组分段还原（每段只还原该组名下仓）
      echo "（可在下一步逐组勾选调整要还原的仓；直接回车=全选该组）"
      break
    fi
    SEL_JSON=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_group_selection
groups = [l.strip() for l in open(sys.argv[2], encoding="utf-8") if l.strip()]
r, e = parse_group_selection(sys.argv[1], groups)
print("\n".join(r) if r else "ERR:" + (e or "未知错误"))' "$picks" "$TOOLS_DIR/.groups.txt")
    case "$SEL_JSON" in ERR:*) echo "${SEL_JSON#ERR:}"; [ "$ASSUME_YES" = 1 ] && exit 1; continue ;; *) break ;; esac
  done
  if [ -n "${SEL_JSON:-}" ]; then  # owner 模式不经 SEL_JSON（SELECTED 已按有仓组设置）
    mapfile -t SELECTED <<< "$SEL_JSON"
    MULTI=0; [ "${#SELECTED[@]}" -gt 1 ] && MULTI=1
    [ "$MULTI" = 1 ] && echo "多组模式：${#SELECTED[@]} 组（每组编号挑选，回车=全选该组）" || echo "当前组: ${SELECTED[0]}"
  fi
fi

_ok_sum=0; _skip_sum=0
for GROUP in "${SELECTED[@]}"; do
  echo "-- $GROUP 组仓库清单 --"
  python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$GROUP" --list

  echo "== [5/6] 勾选仓库（编号，空格分隔；直接回车=全选）=="
  REPOS_ARG=""
  if [ -n "${OWNER_MODE:-}" ]; then
    echo "owner 勾选：$GROUP 组（编号挑选，直接回车=全选该组）"
  elif [ "$MULTI" = 1 ]; then
    echo "多组模式：$GROUP 组（编号挑选，直接回车=全选该组）"
    if [ "$ASSUME_YES" = 1 ]; then
      REPOS_ARG=""
    else
      n=1
      while IFS= read -r line; do [[ "$line" == "  - "* ]] || continue; echo "  $n) $(printf '%s' "$line" | sed 's/^  - //')"; n=$((n+1)); done < "$TOOLS_DIR/.list-$GROUP.txt"
      while :; do
        read -rp "勾选编号（空格分隔；直接回车=全选该组）: " SEL
        [ -z "$SEL" ] && { REPOS_ARG=""; break; }
        REPOS_ARG=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_selection
from pool_installer import parse_listing
names = []
names.extend(parse_listing(open(sys.argv[1], encoding="utf-8").read()))
try:
    r, e = parse_selection(" ".join(sys.argv[2:]), names, default_all=True)
    print(",".join(r) if r else "ERR:" + (e or "未知错误"))
except ValueError:
    print("ERR:请输入数字编号（空格分隔），或直接回车=全选")' "$TOOLS_DIR/.list-$GROUP.txt" $SEL)
        case "$REPOS_ARG" in ERR:*) echo "${REPOS_ARG#ERR:}"; continue ;; esac
        [ -n "$REPOS_ARG" ] && echo "已选: $REPOS_ARG（✓ 生效）" && break
      done
    fi
  elif [ -z "$REPOS_ARG" ] && [ "$ASSUME_YES" = 0 ]; then
    n=1
    while IFS= read -r line; do [[ "$line" == "  - "* ]] || continue; echo "  $n) $(printf '%s' "$line" | sed 's/^  - //')"; n=$((n+1)); done < "$TOOLS_DIR/.list-$GROUP.txt"
    while :; do
      read -rp "勾选编号（如 1 3 5；回车=全选）: " SEL
      [ -z "$SEL" ] && { REPOS_ARG=""; break; }
      REPOS_ARG=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_selection
from pool_installer import parse_listing
names = []
names.extend(parse_listing(open(sys.argv[1], encoding="utf-8").read()))
try:
    r, e = parse_selection(" ".join(sys.argv[2:]), names, default_all=True)
    print(",".join(r) if r else "ERR:" + (e or "未知错误"))
except ValueError:
    print("ERR:请输入数字编号（空格分隔），或直接回车=全选")' "$TOOLS_DIR/.list-$GROUP.txt" $SEL)
      case "$REPOS_ARG" in ERR:*) echo "${REPOS_ARG#ERR:}"; continue ;; esac
      [ -n "$REPOS_ARG" ] && echo "已选: $REPOS_ARG（✓ 生效）" && break
    done
  fi
  GROUP_REPOS[$GROUP]="$REPOS_ARG"   # 每组勾选清单留档（落位透传用）

  # K-3：JWE 私钥询问后移到选仓之后——仅当本组勾选子集含加密仓时才问；全 public 子集不弹 key。
  if [ -z "$KEY_FOUND" ]; then
    _need_key=$(GHCR_BASE="$GHCR_BASE" python3 - "$TOOLS_DIR/.list-$GROUP.txt" "$REPOS_ARG" <<'PY'
import sys
names = set()
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("  - "):
        parts = line[4:].strip().split(" / ")
        nm, enc = parts[0].strip(), (parts[2].strip() if len(parts) > 2 else "")
        if enc == "加密":
            names.add(nm)
sel = [r.strip() for r in (sys.argv[2] or "").split(",") if r.strip()]
print("1" if (not sel or any(n in names for n in sel)) else "0")
PY
)
    if [ "$_need_key" = 1 ]; then
      echo "-- $GROUP 组勾选含加密仓，需要 JWE 私钥（≠ GitHub PAT，见分层说明）--"
      # K-5：JWE 私钥只用于还原 ghcr 加密层；GitHub PAT 只在 owner 模式拉私有包/manifest 回推时另问。
      echo "凭证分层：JWE 私钥(jwe.key/key.txt)=解 ghcr 加密镜像层；GitHub PAT=拉私有包/克隆 manifest/回推代码，二者互不可替代。"
      if [ "$ASSUME_YES" = 1 ]; then
        echo "非交互模式：--key-dir 未提供且勾选含加密仓——将跳过加密仓、仅还原公开仓" >&2
      else
        while :; do
          read -rp "请输入 key 文件完整路径（JWE 私钥 jwe.key / key.txt；回车=本次不还原加密仓、仅还原公开仓）: " _kd
          [ -n "$_kd" ] || { echo "未提供密钥——本次仅可还原公开仓"; break; }
          KEY_FOUND=$(key_dir_probe "$_kd" || true)
          if [ -n "$KEY_FOUND" ]; then
            echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）——加密仓可还原"
            break
          fi
          echo "该路径未找到 jwe.key / key.txt，无效，请重新输入（或回车跳过）"
        done
      fi
    else
      echo "-- $GROUP 组勾选均为公开仓，无需 JWE 私钥（跳过密钥询问）--"
    fi
  fi

# ===== M33：manifest 三问（列候选选编号，全交互无默认；F-53 还原产物与 manifest 对齐）=====
MANIFEST_URL=""; MANIFEST_XML=""; MANIFEST_BRANCH=""
MANIFEST_GIT="$TOOLS_DIR/.manifest-ask.git"
if [ "$ASSUME_YES" = 0 ]; then
  echo "== manifest 对齐（repo mirror 布局）=="
  _OWNER_PREFIX="$(echo "$IMAGE" | cut -d/ -f2)"
  while :; do
    echo "manifest 仓候选："
    _MCANDS=(); _mi=1
    for g in "${SELECTED[@]}"; do
      [ -f "$TOOLS_DIR/.list-$g.txt" ] || continue
      while IFS= read -r line; do
        case "$line" in "  - "*manifest*)
          nm=$(printf '%s' "$line" | sed 's/^  - \([^ ]*\).*/\1/')
          echo "  $_mi) $nm（池内）"; _MCANDS+=("$nm"); _mi=$((_mi+1)) ;;
        esac
      done < "$TOOLS_DIR/.list-$g.txt"
    done
    echo "  M) 手动输入 GitHub URL"
    MS=""
    while :; do
      read -rp "选择编号或输入 M: " MS
      [ -n "$MS" ] && break
      echo "不能为空，请重新输入"
    done
    if [ "$MS" = "M" ] || [ "$MS" = "m" ]; then
      MU=""
      while :; do read -rp "GitHub URL（如 https://github.com/org/manifests.git）: " MU; [ -n "$MU" ] && break; echo "不能为空"; done
      MANIFEST_URL="$MU"
    else
      [[ "$MS" =~ ^[0-9]+$ ]] || { echo "无效输入「$MS」"; continue; }
      nm=""
      [ "$MS" -ge 1 ] && [ "$MS" -le ${#_MCANDS[@]} ] && nm="${_MCANDS[$((MS-1))]}"
      [ -n "$nm" ] || { echo "编号越界，请重新选择"; continue; }
      MANIFEST_URL="https://github.com/$_OWNER_PREFIX/$nm.git"
    fi
    # XML + 分支（现场列出可选，无凭空输入）
    rm -rf "$MANIFEST_GIT"
    _clone_url="$MANIFEST_URL"
    [ -n "${GH_PAT:-}" ] && _clone_url="$(printf '%s' "$MANIFEST_URL" | sed "s#https://#https://x-access-token:$GH_PAT@#")"
    if git clone --bare --quiet "$_clone_url" "$MANIFEST_GIT" 2>/dev/null; then
      mapfile -t _XMLS < <(git -C "$MANIFEST_GIT" ls-tree --name-only HEAD '*.xml' 2>/dev/null)
      if [ "${#_XMLS[@]}" -eq 0 ]; then echo "该仓无 *.xml 清单文件，请换仓"; continue; fi
      echo "可用 XML 清单："; _xi=1; for x in "${_XMLS[@]}"; do echo "  $_xi) $x"; _xi=$((_xi+1)); done
      while :; do
        read -rp "选择 XML 编号: " MX
        [ -n "$MX" ] && [[ "$MX" =~ ^[0-9]+$ ]] && [ "$MX" -ge 1 ] && [ "$MX" -le ${#_XMLS[@]} ] && { MANIFEST_XML="${_XMLS[$((MX-1))]}"; break; }
        echo "无效编号，请重新输入"
      done
      mapfile -t _BRS < <(git -C "$MANIFEST_GIT" for-each-ref --format='%(refname:short)' refs/heads 2>/dev/null)
      echo "可用分支："; _bi=1; for b in "${_BRS[@]}"; do echo "  $_bi) $b"; _bi=$((_bi+1)); done
      while :; do
        read -rp "选择分支编号: " MB
        [ -n "$MB" ] && [[ "$MB" =~ ^[0-9]+$ ]] && [ "$MB" -ge 1 ] && [ "$MB" -le ${#_BRS[@]} ] && { MANIFEST_BRANCH="${_BRS[$((MB-1))]}"; break; }
        echo "无效编号，请重新输入"
      done
      echo "manifest 对齐：$MANIFEST_URL（$MANIFEST_XML @ $MANIFEST_BRANCH）"
      break
    else
      echo "manifest 仓克隆失败（URL 或权限问题）：$MANIFEST_URL —— 请重选"
      continue
    fi
  done
else
  echo "（非交互模式：跳过 manifest 对齐问询，产物保持池目录结构）"
fi

echo "== [6/6] 还原与落位 =="
_KEYF=""
for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do
  [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }
done
[ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"
# M31-06 / K-1 / K-2：下载前按勾选子集校验密钥；退出码 2=密钥不可用(终止)、3=缺 key(跳过加密仓)。
_CHECK_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --check-key --decoder "$TOOLS_DIR/$CTD")
[ -n "$REPOS_ARG" ] && _CHECK_ARGS+=(--repos "$REPOS_ARG")
[ -n "$_KEYF" ] && _CHECK_ARGS+=(--key "$_KEYF")
set +e
GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" "${_CHECK_ARGS[@]}"
_check_rc=$?
set -e
case "$_check_rc" in
  0) : ;;  # 全 public 子集或试解通过
  3) echo "提示：$GROUP 组缺 JWE 私钥——本次跳过加密仓、仅还原公开仓（可用 --key-dir 提供密钥后重跑）" ;;
  *) echo "错误：$GROUP 组密钥校验未通过（密钥不可用/损坏）——终止（请核对密钥后重跑）"; exit 1 ;;
esac
RESTORE_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --out "$TOOLS_DIR/restore/$GROUP" --jobs 4)
[ -n "$REPOS_ARG" ] && RESTORE_ARGS+=(--repos "$REPOS_ARG")
[ -n "$MANIFEST_URL" ] && RESTORE_ARGS+=(--manifest-url "$MANIFEST_URL" --manifest-xml "$MANIFEST_XML" --manifest-branch "$MANIFEST_BRANCH")
[ -n "$_KEYF" ] && RESTORE_ARGS+=(--key "$_KEYF" --decoder "$TOOLS_DIR/$CTD")
python3 "$TOOLS_DIR/pool_restore.py" "${RESTORE_ARGS[@]}"
  _gok=$(python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$GROUP" --list 2>/dev/null | grep -c ':' || true)
  echo "[$GROUP 逐组小结] 还原产物: $TOOLS_DIR/restore/$GROUP（仓数 $_gok）"
  _ok_sum=$((_ok_sum+1))
done
echo "== 汇总：完成 $_ok_sum/${#SELECTED[@]} 组 =="
IFS=, read -ra GROUP_ARR <<< "${GROUP_ARG:-}"; [ ${#GROUP_ARR[@]} -gt 0 ] || GROUP_ARR=("${SELECTED[@]}")
OUT="$TOOLS_DIR/restore/$GROUP"
if [ "$ASSUME_YES" = 0 ]; then
  while :; do
    read -rp "是否将还原产物落位为裸仓（目标目录 $TOOLS_DIR/mirror/，repo file:// 可用）? [y/n，请输入]: " yn
    case "$yn" in y|Y|n|N) break ;; *) echo "无效，请输入 y 或 n";; esac
  done
else
  yn=y
fi
if [ -d "$MANIFEST_GIT" ]; then
  rm -rf "$TOOLS_DIR/restore/manifests.git"
  mv "$MANIFEST_GIT" "$TOOLS_DIR/restore/manifests.git"
  echo "manifest 仓已落盘: $TOOLS_DIR/restore/manifests.git"
fi
if [ "${yn:-n}" = y ]; then
  MIRROR_ROOT_ABS="$(cd "$TOOLS_DIR" && pwd)/mirror"
  for g in "${SELECTED[@]}"; do
    echo "-- 落位 $g 组（复用还原产物，零二次下载）--"
    _mr=()
    [ -n "${GROUP_REPOS[$g]:-}" ] && _mr=(--repos "${GROUP_REPOS[$g]}")
    python3 "$TOOLS_DIR/pool_mirror.py" --from-restore "$TOOLS_DIR/restore/$g" --mirror-root "$MIRROR_ROOT_ABS" --flat --fetch-base "file://$MIRROR_ROOT_ABS/" "${_mr[@]}"
    echo "落位完成[$g]: $MIRROR_ROOT_ABS/（清单 mirror-manifest.txt / pool-manifest.xml）"
  done
  echo "提示: repo 工具在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录（如 ~/）中使用 file:// manifest；单仓可直接："
  echo "  git clone file://$MIRROR_ROOT_ABS/<仓>.git"
  echo "落位为移动语义：还原目录 projects/ 已移空，裸仓仅保留 $MIRROR_ROOT_ABS 一份（单份拷贝）"
  echo "mirror 更新: 重新运行本安装器即可（拉取新日期 tag 后原子覆盖 $MIRROR_ROOT_ABS）"
  echo "本地仓回推远端: cd <仓> && git remote set-url origin https://github.com/zeek-zhao/<仓>.git（凭据按 GitHub 惯例）后 git push"
fi
if [ "${yn:-n}" = y ]; then echo "完成。落位产物: $MIRROR_ROOT_ABS/（清单 mirror-manifest.txt）；还原清单: $TOOLS_DIR/restore/<组>/pools-manifest.json"; else echo "完成。还原产物: $TOOLS_DIR/restore/<组>/（未落位，可重跑选 y）"; fi
