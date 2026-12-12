#!/usr/bin/env bash
# pool-env.sh —— 全离线套件激活脚本（PLN-20261210-001）：kit 解包后 source 本文件再跑 pool_restore / repo init
set -euo pipefail
export MANIFESTS_GIT_DIR="${MANIFESTS_GIT_DIR:-/opt/manifests-git/manifests.git}"  # manifests:git 镜像挂载点（可覆盖）
export REPO_REV="${REPO_REV:-main}"  # 清单分支：与打包时点快照语义一致，离线不追远端
if [ -z "${REPO_URL:-}" ]; then export REPO_URL="file://${MANIFESTS_GIT_DIR}"; fi  # kit 内本地 mirror 优先，否则回落清单仓自身
if [ ! -d "$MANIFESTS_GIT_DIR" ]; then
  echo "警告: MANIFESTS_GIT_DIR=$MANIFESTS_GIT_DIR 不存在；请先 docker run -v <宿主目录>:/opt/manifests-git manifests:git 镜像" >&2
else
  echo "OK: 清单仓 $MANIFESTS_GIT_DIR（$(git -C "$MANIFESTS_GIT_DIR" log -1 --format='%h %s' 2>/dev/null || echo '不可读')）"
fi
echo "用法: repo init -u file://\$MANIFESTS_GIT_DIR -m manifests/default.xml -b \$REPO_REV -g <组> [--reference=<镜像根>] [--mirror]"
