#!/usr/bin/env bash
# pool-env.sh —— 全离线套件激活脚本（PLN-20261210-001）
# 用法：随 kit 分发；离线侧先 docker load 两个镜像（kit + manifests-git），
#       解包 kit 后 source 本文件，再跑 pool_restore / repo init。
#   export MANIFESTS_GIT_DIR=/opt/manifests-git/manifests.git   # 可覆盖（默认容器挂载点）
#   source pool-env.sh
# 之后 repo init -u file://$MANIFESTS_GIT_DIR -m manifests/default.xml 即用本地清单仓。
set -euo pipefail

# manifests.git 清单仓本地位置（manifests-git 镜像 docker run -v 挂载点，可覆盖）
export MANIFESTS_GIT_DIR="${MANIFESTS_GIT_DIR:-/opt/manifests-git/manifests.git}"
# 清单分支（快照语义：与打包时点一致；离线套件不追远端更新，更新=重拉 manifests-git 镜像）
export REPO_REV="${REPO_REV:-main}"
# repo 启动器源：kit 解包目录内 installer 已展开的本地 mirror 优先（REPO_URL 已设则不动），
# 否则回落清单仓自身（manifests.git 含完整对象，亦可充当 repo 启动器源码源）。
if [ -z "${REPO_URL:-}" ]; then
  export REPO_URL="file://${MANIFESTS_GIT_DIR}"
fi

if [ ! -d "$MANIFESTS_GIT_DIR" ]; then
  echo "警告: MANIFESTS_GIT_DIR=$MANIFESTS_GIT_DIR 不存在；请先 docker run -v <宿主目录>:/opt/manifests-git manifests-git 镜像" >&2
else
  echo "OK: 清单仓 $MANIFESTS_GIT_DIR（$(git -C "$MANIFESTS_GIT_DIR" log -1 --format='%h %s' 2>/dev/null || echo '不可读')）"
fi
echo "用法: repo init -u file://\$MANIFESTS_GIT_DIR -m manifests/default.xml -b \$REPO_REV -g <组> [--reference=<镜像根>] [--mirror=true]"
