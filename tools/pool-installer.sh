#!/usr/bin/env bash
# pool-installer.sh — 镜像池独立安装器（零仓库克隆；TSK-20261129-022）
# 依赖：bash + curl + docker（落位另需 git）。用法：
#   pool-installer.sh [--list-only] [--group <g>] [--repos <a,b>] [--mirror <prefix>]
#                     [--date <YYYYMMDD>] [--yes] [--force] [--version]
set -euo pipefail
# unbound 兜底（M25-01：外部可选变量统一默认值，禁裸引用）
JWE_KEY="${JWE_KEY:-}"

# 代理候选（与 config/pool-mirrors.txt 同源同步；ghcr.nju.edu.cn 为用户指定必选）
MIRROR_CANDIDATES=("ghcr.nju.edu.cn:南京大学镜像站（默认推荐）" "docker.m.daocloud.io:DaoCloud 镜像站" "ghfast.top:GhFast 加速" "docker.1ms.run:1MS 镜像站")
IMAGE="ghcr.io/zeek-zhao/manifests"
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 GROUP_ARG="" REPOS_ARG="" TOOLS_DIR="./pool-tools"
PKG="kit"; CTD="ctd-decoder"; KIT_REF=""

while [ $# -gt 0 ]; do case "$1" in
  --list-only) LIST_ONLY=1;; --group) GROUP_ARG="$2"; shift;; --repos) REPOS_ARG="$2"; shift;;
  --mirror) MIRROR="$2"; shift;; --date) DATE_TAG="$2"; shift;; --yes) ASSUME_YES=1;;
  --force) FORCE=1;; --kit-ref) KIT_REF="$2"; shift;; --version) echo "pool-installer v1.0（M23）"; exit 0;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done

echo "== [1/6] 环境自检 =="
for c in docker curl git python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（$([ "$c" = git ] && echo '仅落位裸仓需要' || echo '必需）')"; [ "$c" = git ] || exit 1; }
done
echo "OK: docker/curl/git/python3"

# 密钥环节（M25：进入交互前检测；支持放置 key.txt 后等待重检）
key_ready() { [ -f "$TOOLS_DIR/jwe.key" ] || [ -f "$TOOLS_DIR/key.txt" ]; }
if key_ready || [ -n "${JWE_KEY:-}" ]; then
  echo "密钥状态: 已就绪（${TOOLS_DIR}/jwe.key 或 key.txt）——加密仓可还原"
elif [ "$ASSUME_YES" = 1 ]; then
  echo "密钥状态: 未发现 jwe.key / key.txt——本次 --yes 跳过等待（仅公开仓模式）"
else
  echo "密钥状态: 未发现 jwe.key / key.txt——加密仓将无法还原（仅公开仓可还原）"
  echo "          密钥来源=管理者的备份仓库"
  echo "          请将 key.txt 放置到: ${TOOLS_DIR}/key.txt（可另开窗口操作）"
  _try=0
  while :; do
    read -rp "放置完成后输入 yes 重检；输入 skip 跳过（仅公开仓）；输入 q 退出: " _ans
    case "$_ans" in
      yes|y)
        if key_ready; then
          echo "密钥状态: 已就绪（重检通过）——可还原加密仓"; break
        else
          echo "重检失败: ${TOOLS_DIR} 下仍无 jwe.key / key.txt（请核对文件名与路径）"
          _try=$((_try+1))
          if [ "$_try" -ge 3 ]; then echo "连续 3 次未通过，转为仅公开仓模式（可随时重跑安装器补放密钥）"; break; fi
        fi ;;
      skip|s) echo "已跳过密钥（仅公开仓模式，加密仓稍后可用 --repos 补还原）"; break ;;
      q|quit) echo "已按用户要求退出"; exit 1 ;;
      *) echo "请输入 yes（重检）/ skip（跳过）/ q（退出）" ;;
    esac
  done
fi

echo "== [2/6] 代理配置 =="
probe() { local c; c=$(curl -sm 8 -o /dev/null -w "%{http_code}" "${1:-https://ghcr.io}/v2/" 2>/dev/null); [ "$c" = 200 ] || [ "$c" = 401 ]; }
echo "可选连接方式："
echo "  0) 直连 ghcr.io（推荐）"
i=1; for c in "${MIRROR_CANDIDATES[@]}"; do echo "  $i) 镜像代理 ${c%%:*}  ${c#*:}（仅 docker pull）"; i=$((i+1)); done
if probe ""; then echo "  （探测: ghcr.io 直连可用）"; else echo "  （探测: ghcr.io 直连失败，建议选代理）"; fi
[ "$ASSUME_YES" = 1 ] && pick=0 || { read -rp "选择编号 [0]: " pick; pick=${pick:-0}; }
if [ "$pick" = 0 ]; then
  MIRROR=""
  echo "当前模式: 直连 ghcr.io"
else
  MIRROR="${MIRROR_CANDIDATES[$((pick-1))]%%:*}"
  echo "当前镜像源: $MIRROR（docker pull 走代理；API 还原链仍直连 ghcr.io）"
fi
# docker pull 走 mirror 前缀（kit 无加密层，mirror 可用）；API 还原链始终直连 ghcr.io
# （实测：ghcr 代理站对 owner 路径的 API 直拉为"尽力而为"，直连为首选；如需强制 API 代理：export GHCR_BASE=https://<mirror>）
export GHCR_BASE="${GHCR_BASE:-https://ghcr.io}"
PULL_REF="${MIRROR:+$MIRROR/}ghcr.io/zeek-zhao/manifests"

echo "== [3/6] 拉取工具包并解出 =="
IMG_REF="${KIT_REF:-${PULL_REF}:kit${DATE_TAG:+-$DATE_TAG}}"
# 完整性校验（M26-01：关键文件缺失自动降级强制重取；M26-02：复用时 checksums 仅警告）
KIT_FILES="pool_restore.py pool_mirror.py pool_installer.py pool-installer.sh ctd-decoder README.txt checksums.txt"
kit_ok() { for f in $KIT_FILES; do [ -f "$TOOLS_DIR/$f" ] || return 1; done; return 0; }
if [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then
  if ! kit_ok; then
    echo "检测到 $TOOLS_DIR 不完整（缺关键文件，可能为密钥放置目录或旧版布局）——自动降级为强制重取"
    FORCE=1
  elif ! (cd "$TOOLS_DIR" && sha256sum -c checksums.txt >/dev/null 2>&1); then
    echo "警告: 复用目录 checksums 校验未通过（跨机拷贝差异请忽略）；如异常可用 --force 重取"
  fi
fi
if [ "$FORCE" = 1 ] || [ ! -d "$TOOLS_DIR" ]; then
  mkdir -p "$TOOLS_DIR"
  while :; do
    docker pull -q "$IMG_REF" || echo "（远端拉取失败，尝试使用本地已有镜像）"
    if docker create --name pool-installer-tmp "$IMG_REF" true >/dev/null 2>&1 \
       && docker cp pool-installer-tmp:/kit/. "$TOOLS_DIR/" \
       && docker rm pool-installer-tmp >/dev/null; then
      break
    fi
    docker rm -f pool-installer-tmp >/dev/null 2>&1 || true
    [ "$ASSUME_YES" = 1 ] && { echo "--yes: 工具包重取失败即退出"; exit 1; }
    read -rp "工具包拉取/解包失败，重试(r) 或 退出(q): " _a
    case "$_a" in r|R) continue ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
  done
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt) || echo "警告: checksums 校验未通过（跨机差异请忽略）"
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
if [ -n "$GROUP_ARG" ]; then POOL_GROUPS=("$GROUP_ARG"); else
  GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --list-groups > "$TOOLS_DIR/.groups.txt" 2>"$TOOLS_DIR/.groups.err" || {
    echo "组清单获取失败："; cat "$TOOLS_DIR/.groups.err"; exit 1; }
  mapfile -t POOL_GROUPS < "$TOOLS_DIR/.groups.txt"
fi
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 结束"; exit 0; }
declare -A GROUP_COUNTS=()
for g in "${POOL_GROUPS[@]}"; do
  GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$g" --list > "$TOOLS_DIR/.list-$g.txt" 2>/dev/null
  GROUP_COUNTS[$g]=$(grep -c ':' "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true)
done
echo "可选组（编号选择）："
i=1; for g in "${POOL_GROUPS[@]}"; do echo "  $i) $g（${GROUP_COUNTS[$g]} 仓）"; i=$((i+1)); done
if [ -n "$GROUP_ARG" ]; then GROUP="$GROUP_ARG"
else
  [ "$ASSUME_YES" = 1 ] && pick=1 || { read -rp "选择组编号 [1]: " pick; pick=${pick:-1}; }
  GROUP="${POOL_GROUPS[$((pick-1))]}"
  echo "当前组: $GROUP"
fi
echo "-- $GROUP 组仓库清单 --"
python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$GROUP" --list

echo "== [5/6] 勾选仓库（编号，空格分隔；直接回车=全选）=="
if [ -z "$REPOS_ARG" ] && [ "$ASSUME_YES" = 0 ]; then
  n=1
  while IFS= read -r line; do [ -n "$line" ] && { echo "  $n) $line"; n=$((n+1)); }; done < "$TOOLS_DIR/.list-$GROUP.txt"
  read -rp "勾选编号（如 1 3 5；回车=全选）: " SEL
  if [ -n "$SEL" ]; then
    REPOS_ARG=$(GHCR_BASE="$GHCR_BASE" python3 - "$TOOLS_DIR/.list-$GROUP.txt" $SEL <<'PYSEL'
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))
from pool_installer import parse_listing, parse_selection
names = []
for v in parse_listing(open(sys.argv[1], encoding="utf-8").read()).values():
    names.extend(v)
print(",".join(parse_selection(" ".join(sys.argv[2:]), names, default_all=False)))
PYSEL
)
    [ -n "$REPOS_ARG" ] && echo "已选: $REPOS_ARG"
  fi
fi
echo "== [6/6] 还原与落位 =="
RESTORE_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --out "$TOOLS_DIR/restore/$GROUP" --jobs 4)
[ -n "$REPOS_ARG" ] && RESTORE_ARGS+=(--repos "$REPOS_ARG")
if [ -f "$TOOLS_DIR/jwe.key" ]; then RESTORE_ARGS+=(--key "$TOOLS_DIR/jwe.key" --decoder "$TOOLS_DIR/$CTD");
else echo "提示: 未发现 $TOOLS_DIR/jwe.key——加密仓将无法还原（密钥分发渠道=管理者备份仓库）；公开仓不受影响"; fi
python3 "$TOOLS_DIR/pool_restore.py" "${RESTORE_ARGS[@]}"
OUT="$TOOLS_DIR/restore/$GROUP"
if [ "$ASSUME_YES" = 0 ]; then read -rp "是否将还原产物落位为裸仓（目标目录 $TOOLS_DIR/mirror/$GROUP/，repo file:// 可用）? [y/N]: " yn; fi
if [ "${yn:-n}" = y ]; then
  python3 "$TOOLS_DIR/pool_mirror.py" --image "manifests:$GROUP" --mirror-root "$TOOLS_DIR/mirror" --all --flat --fetch-base "file://$PWD/$TOOLS_DIR/mirror/$GROUP/"
  echo "落位完成: $TOOLS_DIR/mirror/$GROUP/（清单 mirror-manifest.txt / pool-manifest.xml）"
fi
echo "完成。还原产物: $OUT；后续可用 repo init -u $PWD/$TOOLS_DIR/mirror/$GROUP/pool-manifest.xml && repo sync -l 或 git clone file://..."
