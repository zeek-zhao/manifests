#!/bin/bash
# mirror_sync.sh — P2: 按 manifest_all.xml 清单并发同步统一 mirror 树
#   缺仓 -> git clone --mirror git://$GERRIT_HOST/<name>；已有仓 -> git fetch '+refs/*:refs/*' 增量
# 用法: bash mirror_sync.sh [--xml manifest_all.xml] [--jobs 8]
# 环境变量: GERRIT_HOST(默认10.22.61.53) TREE(默认~/git-mirror) XML JOBS
set -uo pipefail

GERRIT_HOST="${GERRIT_HOST:-10.22.61.53}"
TREE="${TREE:-/home/jenkins/git-mirror}"
XML="${XML:-$TREE/manifest_all.xml}"
JOBS="${JOBS:-8}"
TMP="/tmp/mirror_sync.$$"

grep -oP '(?<=<project name=")[^"]+' "$XML" | sort -u > "$TMP.list"
# manifest.git 不在 project 清单里，单独补上（repo init 需要）
echo "manifest" >> "$TMP.list"
sort -u "$TMP.list" -o "$TMP.list"
total=$(wc -l < "$TMP.list")
echo "同步目标 $total 仓（含 manifest.git），源 git://$GERRIT_HOST, 并发 $JOBS"
echo "树: $TREE"

export GERRIT_HOST TREE
sync_one() {
  local name="$1"
  local dst="$TREE/${name}.git"
  local url="git://${GERRIT_HOST}/${name}"
  if [ ! -e "$dst" ]; then
    mkdir -p "$(dirname "$dst")"
    for i in 1 2; do
      git clone --mirror --quiet "$url" "$dst" 2>/dev/null && { echo "CLONE_OK $name"; return 0; }
      sleep 2
    done
    echo "CLONE_FAIL $name"
    return 1
  fi
  for i in 1 2; do
    git -C "$dst" fetch --quiet "$url" '+refs/*:refs/*' 2>/dev/null && return 0
    sleep 2
  done
  echo "FETCH_FAIL $name"
  return 1
}
export -f sync_one

xargs -a "$TMP.list" -I{} -P "$JOBS" bash -c 'sync_one "$@"' _ {} \
  | tee "$TMP.log" | grep -E '^(CLONE_OK|CLONE_FAIL|FETCH_FAIL)' || true

clone_ok=$(grep -c '^CLONE_OK' "$TMP.log" || true)
clone_fail=$(grep -c '^CLONE_FAIL' "$TMP.log" || true)
fetch_fail=$(grep -c '^FETCH_FAIL' "$TMP.log" || true)
echo "===="
echo "同步完成: 新 clone $clone_ok / 失败 $clone_fail, 增量 fetch 失败 $fetch_fail (其余为无变化)"
[ "$clone_fail" -eq 0 ] && [ "$fetch_fail" -eq 0 ] && rc=0 || rc=1
rm -f "$TMP.list" "$TMP.log"
exit $rc