#!/bin/bash
# pack-all.sh — F-106 P3：12 组全量镜像打包一键入口（本地与 CI 同一逻辑）。
# 用法: bash tools/docker/pack-all.sh [组1 组2 ...] [--exclude 组] [--no-push]
#   默认组=快照 12 组（public/private/tools/log/base/linux/firefly-linux/apollo/QT/Robotics/UI/100askTeam）；
#   测试组（*-test）自动用 demo 公钥，真实组自动用 config/keys/pool-real.pub（pool-pack.sh 自动判定）。
#   组顺序执行，单组失败不中断（最后汇总 FAIL 列表并以非零退出）。
set -uo pipefail
DOCKER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_GROUPS="public private tools log base linux firefly-linux apollo QT Robotics UI 100askTeam"
ONLY=""; EXCLUDE=""; PUSH=1
while [ $# -gt 0 ]; do case "$1" in
  --exclude) EXCLUDE="$EXCLUDE $2"; shift 2;;
  --no-push) PUSH=0; shift;;
  --*) echo "未知参数 $1" >&2; exit 2;;
  *) ONLY="$ONLY $1"; shift;;
esac; done
GROUPS="${ONLY:-$DEFAULT_GROUPS}"
FAILED=""; DONE=0
for g in $GROUPS; do
  skip=0
  for x in $EXCLUDE; do [ "$x" = "$g" ] && skip=1; done
  [ "$skip" -eq 1 ] && { echo "== SKIP $g（--exclude）"; continue; }
  echo "== PACK $g"
  PUSHFLAG=""; [ "$PUSH" -eq 1 ] && PUSHFLAG="--push"
  if bash "$DOCKER_DIR/pool-pack.sh" "$g" $PUSHFLAG; then
    DONE=$((DONE+1)); echo "== PACK_OK $g"
  else
    FAILED="$FAILED $g"; echo "== PACK_FAIL $g（继续下一组）"
  fi
done
echo "== pack-all 汇总: 成功 $DONE 组${FAILED:+，失败组:$FAILED}"
[ -z "$FAILED" ]
