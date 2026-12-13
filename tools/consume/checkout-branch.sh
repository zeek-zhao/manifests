#!/usr/bin/env bash
# checkout-branch.sh — F-99d 方案 D + F-99e 增强：repo sync（detached HEAD）后转到远端默认分支
# 用法: bash checkout-branch.sh <检出根> [--selftest]
# 默认分支解析序（逐仓）：
#   1) .repo/manifests/*.xml（含 include 递归）里该 project 的 dest-branch（F-99e）
#   2) origin/HEAD 符号引用
#   3) 回退 main / master
# 切换后逐仓输出 ahead/behind（相对 origin/<默认分支>，git rev-list --count）；
# 已在分支的仓同样报 ahead/behind；detached/异常仓显式标注原因，不出空值。
# 被 checkout.sh 在 repo sync 成功后自动调用（F-99e 整合），也可独立手动运行。
# 退出码 1 表示有仓失败，不影响其余仓。
set -uo pipefail
usage() { sed -n '2,16p' "$0" >&2; exit "${1:-2}"; }

DEF_CANDS="main master"

# ---- F-99e：解析 .repo/manifests 清单，输出 "键\tdest-branch"（键含 path 与 name 两行）----
xml_dest_map() { # $1=检出根
  python3 - "$1/.repo/manifests" <<'PYEOF' 2>/dev/null
import os, sys
import xml.etree.ElementTree as ET
root = sys.argv[1]
if not os.path.isdir(root):
    raise SystemExit(0)
seen = {}
def load(path):
    try:
        tree = ET.parse(path)
    except Exception:
        return
    for inc in tree.getroot().findall("include"):
        nm = inc.get("name", "")
        if nm:
            load(os.path.join(root, nm))
    for pr in tree.getroot().findall("project"):
        db = pr.get("dest-branch")
        if not db:
            continue
        for key in filter(None, [pr.get("path") or pr.get("name")]):
            seen.setdefault(key, db)
load(os.path.join(root, "default.xml"))
for k, v in sorted(seen.items()):
    print("%s\t%s" % (k, v))
PYEOF
}

# 默认分支解析：$1=dest-branch(可空) $2=remote 名 → 输出分支名，取不到回退候选序
default_branch() {
  local d="$1" r="$2" c
  [ -n "$d" ] && git show-ref --verify --quiet "refs/remotes/$r/$d" && { printf '%s' "$d"; return 0; }
  d="$(git symbolic-ref --short "refs/remotes/$r/HEAD" 2>/dev/null | sed "s#^$r/##")"
  [ -n "$d" ] && { printf '%s' "$d"; return 0; }
  for c in $DEF_CANDS; do git show-ref --verify --quiet "refs/remotes/$r/$c" && { printf '%s' "$c"; return 0; }; done
  printf '%s' "${DEF_CANDS%% *}"; }

# ahead/behind 相对 <remote>/<分支>；任一引用缺失输出 n/a，不出空值
ahead_behind() { # $1=仓 $2=remote $3=分支
  local a b
  a="$(git -C "$1" rev-list --count "refs/remotes/$2/$3..HEAD" 2>/dev/null)" || a="n/a"
  b="$(git -C "$1" rev-list --count "HEAD..refs/remotes/$2/$3" 2>/dev/null)" || b="n/a"
  printf 'ahead=%s behind=%s' "${a:-n/a}" "${b:-n/a}"; }

if [ "${1:-}" = "--selftest" ]; then
  [ "$DEF_CANDS" = "main master" ] || { echo "selftest-bad: 候选序异常" >&2; exit 1; }
  command -v python3 >/dev/null 2>&1 || { echo "selftest-bad: 缺 python3" >&2; exit 1; }
  T="$(mktemp -d)"; mkdir -p "$T/.repo/manifests"
  cat > "$T/.repo/manifests/default.xml" <<'XML'
<manifest><include name="inc.xml"/>
<project name="a" path="p/a" dest-branch="master"/>
<project name="b" path="p/b"/></manifest>
XML
  printf '<manifest><project name="c" path="p/c" dest-branch="dev"/></manifest>\n' > "$T/.repo/manifests/inc.xml"
  got="$(xml_dest_map "$T" | sort | tr '\n' ';')"
  rm -rf "$T"
  [ "$got" = "p/a	master;p/c	dev;" ] && echo "selftest-ok candidates=$DEF_CANDS dest-map=include递归+path键" || { echo "selftest-bad got=[$got]" >&2; exit 1; }
  exit 0; fi

[ $# -ge 1 ] || usage 2
case "$1" in -h|--help) usage 0;; esac
ROOT="$1"; [ -d "$ROOT" ] || { echo "错误: 检出根不存在: $ROOT" >&2; exit 2; }
ROOT="$(cd "$ROOT" && pwd)"
command -v git >/dev/null 2>&1 || { echo "错误: 需要 git" >&2; exit 2; }

# dest-branch 映射：rel 路径 → 分支（按 path 键查，回退 basename/name 键）
declare -A DEST=()
while IFS=$'\t' read -r k v; do [ -n "$k" ] && DEST[$k]="$v"; done < <(xml_dest_map "$ROOT")

OK=0; FAIL=0; RC=0
# 逐个工作仓（.git 目录/文件，含 submodule/worktree 形态），跳过裸仓
while IFS= read -r d; do
  [ -d "$d" ] || continue
  name="${d#"$ROOT"/}"; [ -n "$name" ] || name="."
  cur="$(git -C "$d" symbolic-ref -q --short HEAD || true)"
  rem="$(git -C "$d" remote | head -1)"; rem="${rem:-origin}"
  if [ -n "$cur" ]; then
    echo "OK $name（已在分支 $cur，$(ahead_behind "$d" "$rem" "${cur#*/}")）"; OK=$((OK+1)); continue
  fi
  db="${DEST[$name]:-}"; [ -n "$db" ] || db="${DEST[${name##*/}]:-}"
  def="$(cd "$d" && default_branch "$db" "$rem")"
  if git -C "$d" checkout -q -B "$def" --track "$rem/$def" 2>/dev/null || git -C "$d" checkout -q -B "$def" "$rem/$def" 2>/dev/null; then
    echo "OK $name（detached → $def，已 track $rem/$def，git pull 可用；$(ahead_behind "$d" "$rem" "$def")）"; OK=$((OK+1))
  else
    echo "FAIL $name（无法确定/切换默认分支（remote=$rem 引用缺失或为空仓），保持 detached；可手动 git checkout -b <分支> $rem/<分支>）"; FAIL=$((FAIL+1)); RC=1
  fi
done < <(find "$ROOT" -name .git \( -type d -o -type f -o -type l \) 2>/dev/null | sed 's#/.git$##' | sort)
echo "== checkout-branch 完成: OK=$OK FAIL=$FAIL（失败仓不影响其余）=="
exit "$RC"
