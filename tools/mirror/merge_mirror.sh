#!/bin/bash
# merge_mirror.sh — P1: 将 lstorage 两棵 mirror 树合并为统一树 ~/git-mirror
#   - le3.0 整树 mv 为主体（同盘 rename，秒级）
#   - le1.0 逐仓并入: 目标无该仓 -> 整仓 mv; 已有 -> git fetch '+refs/*:refs/*' refs 并集（禁 rsync 覆盖）
#   - 合并对账: le1.0 每仓 ref 数 <= 合并后目标仓 ref 数，全部通过才删除 le1.0
# 用法: bash merge_mirror.sh            （环境变量可覆盖默认路径）
#   LS1=/home/jenkins/lstorage/git-sa525m-le1.0
#   LS3=/home/jenkins/lstorage/git-sa525m-le3.0
#   DST=/home/jenkins/git-mirror
set -euo pipefail

LS1="${LS1:-/home/jenkins/lstorage/git-sa525m-le1.0}"
LS3="${LS3:-/home/jenkins/lstorage/git-sa525m-le3.0}"
DST="${DST:-/home/jenkins/git-mirror}"
TMP="/tmp/merge_mirror.$$"

[ -d "$LS1" ] || { echo "FATAL 缺待并入树 $LS1"; exit 1; }

if [ -e "$DST" ] && [ -n "$(find "$DST" -mindepth 1 -name '*.git' -type d -print -quit 2>/dev/null)" ]; then
  echo "RESUME 目标树已存在，续传模式: 跳过 [1/4] mv"
else
  [ -e "$DST" ] && { echo "FATAL 目标 $DST 存在但不含 .git，状态异常"; exit 1; }
  [ -d "$LS3" ] || { echo "FATAL 缺主体树 $LS3"; exit 1; }
  echo "[1/4] mv 主体树 $LS3 -> $DST"
  mv "$LS3" "$DST"
fi

echo "[2/4] le1.0 并入"
cd "$LS1"
find . -mindepth 1 -name '*.git' -type d | sed 's|^\./||; s|\.git$||' | sort > "$TMP.names"
total_le1=$(wc -l < "$TMP.names")
echo "  le1.0 共 $total_le1 仓"
moved=0; fetched=0; fetch_fail=0
while IFS= read -r name; do
  src="$LS1/${name}.git"
  dst="$DST/${name}.git"
  if [ ! -e "$dst" ]; then
    mkdir -p "$(dirname "$dst")"
    mv "$src" "$dst"
    moved=$((moved+1))
  else
    if git -C "$dst" fetch --quiet "$src" '+refs/*:refs/*'; then
      fetched=$((fetched+1))
    else
      echo "  WARN fetch 失败: $name"
      fetch_fail=$((fetch_fail+1))
    fi
  fi
done < "$TMP.names"
echo "  新移入 $moved, refs 并集 $fetched, fetch 失败 $fetch_fail"

echo "[3/4] 合并对账（le1.0 -> DST ref 数单调性）"
audit_fail=0
while IFS= read -r name; do
  src="$LS1/${name}.git"
  dst="$DST/${name}.git"
  n_src=$(git -C "$src" for-each-ref --format='%(refname)' 2>/dev/null | wc -l)
  n_dst=$(git -C "$dst" for-each-ref --format='%(refname)' 2>/dev/null | wc -l)
  if [ "$n_src" -gt "$n_dst" ]; then
    echo "  AUDIT FAIL $name: le1.0 $n_src > 合并后 $n_dst"
    audit_fail=$((audit_fail+1))
  fi
done < "$TMP.names"
if [ "$audit_fail" -gt 0 ] || [ "$fetch_fail" -gt 0 ]; then
  echo "FATAL 对账未过（audit_fail=$audit_fail fetch_fail=$fetch_fail），保留 $LS1 不删除"
  exit 1
fi

echo "[4/4] 校验通过，删除 le1.0"
rm -rf "$LS1"
rm -f "$TMP.names"
echo "DONE 统一树: $DST"
git_count=$(find "$DST" -name '*.git' -type d -mindepth 1 | wc -l)
echo "  合并后共 $git_count 仓"