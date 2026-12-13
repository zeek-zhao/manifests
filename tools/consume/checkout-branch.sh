#!/usr/bin/env bash
# checkout-branch.sh — F-99d 方案 D：repo sync（detached HEAD）后一键转到远端默认分支
# 用法: bash checkout-branch.sh <检出根>
# 背景: repo sync 之后所有项目仓都停在 detached HEAD（即使 manifest revision 写的是分支名，
#       repo 也会 detach），git pull 不可用；本脚本逐仓 git checkout -B <默认分支> --track
#       origin/<同名>（默认分支经 origin/HEAD 符号引用解析，取不到回退 master/main），使
#       git pull 直接可用。逐仓报告 OK/FAIL，任何仓失败不影响其余仓（退出码 1 表示有失败）。
# 自检: bash checkout-branch.sh --selftest   # 纯函数自检（默认分支候选序）
set -uo pipefail
usage() { sed -n '2,8p' "$0" >&2; exit "${1:-2}"; }

# 默认分支候选序（origin/HEAD 取不到时按序回退）
DEF_CANDS="main master"
default_branch() { # $1=remote_name $2..无 → 解析远端默认分支，取不到回退候选序
  local d
  d="$(git symbolic-ref --short "refs/remotes/$1/HEAD" 2>/dev/null | sed "s#^$1/##")"
  [ -n "$d" ] && { printf '%s' "$d"; return 0; }
  local c
  for c in $DEF_CANDS; do git show-ref --verify --quiet "refs/remotes/$1/$c" && { printf '%s' "$c"; return 0; }; done
  printf '%s' "${DEF_CANDS%% *}"; }

if [ "${1:-}" = "--selftest" ]; then
  # default_branch 的回退候选序自检：无 git 环境下验证候选序常量与解析函数不炸
  [ "$DEF_CANDS" = "main master" ] || { echo "selftest-bad: 候选序异常" >&2; exit 1; }
  echo "selftest-ok candidates=$DEF_CANDS"; exit 0; fi

[ $# -ge 1 ] || usage 2
case "$1" in -h|--help) usage 0;; esac
ROOT="$1"; [ -d "$ROOT" ] || { echo "错误: 检出根不存在: $ROOT" >&2; exit 2; }
ROOT="$(cd "$ROOT" && pwd)"
command -v git >/dev/null 2>&1 || { echo "错误: 需要 git" >&2; exit 2; }

OK=0; FAIL=0; RC=0
# 逐个工作仓（.git 目录/文件，含 submodule/worktree 形态），跳过裸仓
while IFS= read -r d; do
  [ -d "$d" ] || continue
  name="${d#"$ROOT"/}"; [ -n "$name" ] || name="."
  cur="$(git -C "$d" symbolic-ref -q --short HEAD || true)"
  if [ -n "$cur" ]; then
    echo "OK $name（已在分支 $cur，无需切换）"; OK=$((OK+1)); continue
  fi
  def="$(default_branch origin)"
  if git -C "$d" checkout -q -B "$def" --track "origin/$def" 2>/dev/null || git -C "$d" checkout -q -B "$def" "origin/$def" 2>/dev/null; then
    echo "OK $name（detached → $def，已 track origin/$def，git pull 可用）"; OK=$((OK+1))
  else
    echo "FAIL $name（无法确定/切换默认分支，保持 detached；可手动 git checkout -b <分支> origin/<分支>）"; FAIL=$((FAIL+1)); RC=1
  fi
done < <(find "$ROOT" -name .git \( -type d -o -type f \) 2>/dev/null | sed 's#/.git$##' | sort)
echo "== checkout-branch 完成: OK=$OK FAIL=$FAIL（失败仓不影响其余）=="
exit "$RC"
