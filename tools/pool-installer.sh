#!/usr/bin/env bash
# pool-installer.sh — 镜像池独立安装器（零仓库克隆；TSK-20261129-022）
# 依赖：bash + curl + docker（落位另需 git）。用法：
#   pool-installer.sh [--list-only] [--group <g>] [--repos <a,b>] [--mirror <prefix>]
#                     [--date <YYYYMMDD>] [--yes] [--force] [--version]
set -euo pipefail

# 代理候选（与 config/pool-mirrors.txt 同源同步；ghcr.nju.edu.cn 为用户指定必选）
MIRROR_CANDIDATES=("ghcr.nju.edu.cn:南京大学镜像站（默认推荐）" "docker.m.daocloud.io:DaoCloud 镜像站" "ghfast.top:GhFast 加速" "docker.1ms.run:1MS 镜像站")
IMAGE="ghcr.io/zeek-zhao/manifests"
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 GROUP_ARG="" REPOS_ARG="" TOOLS_DIR="./pool-tools"
PKG="kit"; CTD="ctd-decoder"

while [ $# -gt 0 ]; do case "$1" in
  --list-only) LIST_ONLY=1;; --group) GROUP_ARG="$2"; shift;; --repos) REPOS_ARG="$2"; shift;;
  --mirror) MIRROR="$2"; shift;; --date) DATE_TAG="$2"; shift;; --yes) ASSUME_YES=1;;
  --force) FORCE=1;; --version) echo "pool-installer v1.0（M23）"; exit 0;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done

echo "== [1/6] 环境自检 =="
for c in docker curl git python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（$([ "$c" = git ] && echo '仅落位裸仓需要' || echo '必需）')"; [ "$c" = git ] || exit 1; }
done
echo "OK: docker/curl/git/python3"

echo "== [2/6] 代理配置 =="
probe() { curl -sfm 8 "${1:-https://ghcr.io}/v2/" >/dev/null 2>&1; }
if [ -z "$MIRROR" ] && ! probe ""; then
  echo "ghcr.io 直连失败，请选择镜像代理源："
  i=1; for c in "${MIRROR_CANDIDATES[@]}"; do echo "  $i) ${c%%:*}  ${c#*:}"; i=$((i+1)); done
  [ "$ASSUME_YES" = 1 ] && pick=1 || { read -rp "选择编号 [1]: " pick; pick=${pick:-1}; }
  MIRROR="${MIRROR_CANDIDATES[$((pick-1))]%%:*}"
fi
[ -n "$MIRROR" ] && echo "代理源: $MIRROR（docker 与 ghcr API 同前缀改写）" || echo "直连 ghcr.io"
export GHCR_BASE="https://${MIRROR:-ghcr.io}"
PULL_REF="${MIRROR:+$MIRROR/}zeek-zhao/manifests"

echo "== [3/6] 拉取工具包并解出 =="
KIT_REF="${PULL_REF}:kit${DATE_TAG:+-$DATE_TAG}"
if [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then echo "复用 $TOOLS_DIR（--force 重取）";
else
  mkdir -p "$TOOLS_DIR"
  docker pull -q "$KIT_REF"
  docker create --name pool-installer-tmp "$KIT_REF" true >/dev/null
  docker cp pool-installer-tmp:/kit/. "$TOOLS_DIR/"
  docker rm pool-installer-tmp >/dev/null
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt)
  echo "工具已就绪: $TOOLS_DIR"
fi

echo "== [4/6] 仓库清单（动态，来自镜像）=="
if [ -n "$GROUP_ARG" ]; then GROUPS=("$GROUP_ARG"); else
  mapfile -t GROUPS < <(curl -sfm 15 "$GHCR_BASE/v2/zeek-zhao/manifests/tags/list" -H "Accept: application/json" \
    | python3 -c "import json,sys; ts=[t for t in json.load(sys.stdin)['tags'] if '-meta' not in t and '-big' not in t and t!='kit' and not t[0].isdigit()]; print('\n'.join(sorted(set(t.split('-')[0] if t[-8:].isdigit() and '-' in t else t for t in ts))))")
fi
echo "可选组: ${GROUPS[*]}"
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 结束"; exit 0; }
[ -n "$GROUP_ARG" ] && GROUP="$GROUP_ARG" || { read -rp "选择组 [${GROUPS[0]}]: " GROUP; GROUP=${GROUP:-${GROUPS[0]}}; }
python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$GROUP" --list

echo "== [5/6] 勾选仓库 =="
[ -n "$REPOS_ARG" ] || {
  read -rp "输入要还原的仓库名（逗号分隔；直接回车=全选该组）: " REPOS_ARG
}
echo "== [6/6] 还原与落位 =="
RESTORE_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --out "$TOOLS_DIR/restore/$GROUP" --repos "$REPOS_ARG" --jobs 4)
if [ -f "$TOOLS_DIR/jwe.key" ]; then RESTORE_ARGS+=(--key "$TOOLS_DIR/jwe.key" --decoder "$TOOLS_DIR/$CTD");
else echo "提示: 未发现 $TOOLS_DIR/jwe.key——加密仓将无法还原（密钥分发渠道=管理者备份仓库）；公开仓不受影响"; fi
python3 "$TOOLS_DIR/pool_restore.py" "${RESTORE_ARGS[@]}"
OUT="$TOOLS_DIR/restore/$GROUP"
if [ "$ASSUME_YES" = 0 ]; then read -rp "是否落位为裸仓（repo 可用，file:// 指向）? [y/N]: " yn; fi
if [ "${yn:-n}" = y ]; then
  python3 "$TOOLS_DIR/pool_mirror.py" --image "manifests:$GROUP" --mirror-root "$TOOLS_DIR/mirror" --all --flat --fetch-base "file://$PWD/$TOOLS_DIR/mirror/$GROUP/"
  echo "落位完成: $TOOLS_DIR/mirror/$GROUP/（清单 mirror-manifest.txt / pool-manifest.xml）"
fi
echo "完成。还原产物: $OUT；后续可用 repo init -u $PWD/$TOOLS_DIR/mirror/$GROUP/pool-manifest.xml && repo sync -l 或 git clone file://..."
