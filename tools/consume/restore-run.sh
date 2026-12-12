#!/usr/bin/env bash
# restore-run.sh — 一键还原第二阶段：env 加载→pool-installer.sh --yes 六步流水（env→CLI 单一映射）
# 用法: bash restore-run.sh [pool-restore.env 路径] [透传 installer 额外参数]；失败默认继续提示（不自动重试）
set -euo pipefail
ENV_FILE="${1:-}"; shift || true; [ -n "$ENV_FILE" ] && [ -f "$ENV_FILE" ] || {
  echo "用法: bash restore-run.sh <pool-restore.env> [额外 installer 参数]" >&2
  echo "pool-restore.env 由 pool-installer.sh 交互流程末尾生成于落位根目录" >&2; exit 2; }
source "$ENV_FILE" # shellcheck disable=SC1090
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; INSTALLER="$HERE/pool-installer.sh"
[ -f "$INSTALLER" ] || INSTALLER="$(dirname "$ENV_FILE")/pool-tools/pool-installer.sh"
[ -f "$INSTALLER" ] || { echo "错误: 找不到 pool-installer.sh（restore-run.sh 须与 kit 同目录，或 env 同目录有 pool-tools/）" >&2; exit 2; }
ARGS=(--group "${POOL_GROUPS:?POOL_GROUPS 未设置}" --yes)
[ -n "${POOL_TAG:-}" ] && ARGS+=(--date "$POOL_TAG"); [ -n "${POOL_LANDING:-}" ] && ARGS+=(--landing-root "$POOL_LANDING")
[ -n "${POOL_KEY_DIR:-}" ] && ARGS+=(--key-dir "$POOL_KEY_DIR")
[ -n "${POOL_GHCR_BASE:-}" ] && ARGS+=(--mirror "$POOL_GHCR_BASE"); [ -n "${POOL_JOBS:-}" ] && ARGS+=(--jobs "$POOL_JOBS")
echo "== restore-run：组=$POOL_GROUPS tag=${POOL_TAG:-当日} 落位=${POOL_LANDING:-默认} =="
set +e; bash "$INSTALLER" "${ARGS[@]}" "$@"; rc=$?; set -e
if [ "$rc" -ne 0 ]; then
  echo "restore-run: 上次流水 rc=$rc（失败默认继续提示，不自动重试）。" >&2
  echo "处置：按上方「下一步」修正后重跑同命令；已落位仓自动续做（幂等并集）。" >&2
fi
exit "$rc"
