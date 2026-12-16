#!/bin/bash
# pool-tag-cleanup.sh — F-100 v3.6：同类型版本 tag 保留策略=浮标 + 最新 1 个时间戳；默认 dry-run，--apply（或 --yes 兼容）才真删。
# 用法: bash tools/docker/pool-tag-cleanup.sh <类型前缀> [--apply]
# 凭证: GHCR_TOKEN / GH_PAT / GITHUB_TOKEN（删除需 packages 写权限；CI 用 GITHUB_TOKEN）。
set -euo pipefail
OWNER="${OWNER:-zeek-zhao}"; PKG="manifests"; KEEP=1
TYPE="${1:?用法: pool-tag-cleanup.sh <类型> [--apply]}"; APPLY=0
case "${2:-}" in --apply|--yes) APPLY=1;; esac
TOKEN="${GHCR_TOKEN:-${GH_PAT:-${GITHUB_TOKEN:-}}}"
[ -n "$TOKEN" ] || { echo "缺 GHCR_TOKEN/GH_PAT/GITHUB_TOKEN" >&2; exit 2; }
api() { curl -fsS -H "Authorization: token $TOKEN" -H "Accept: application/vnd.github+json" "$@"; }
# 找到该用户的 container package id（同 repo 的包通常与仓同名）
PID="$(api "https://api.github.com/users/$OWNER/packages/container/$PKG" | jq -r '.id // empty')" || PID=""
if [ -z "$PID" ]; then echo "CLEANUP_SKIP（package $PKG 不存在或无权限）"; exit 0; fi
VERSIONS_JSON="[]"
PAGE=1
while :; do
  CHUNK="$(api "https://api.github.com/users/$OWNER/packages/container/$PKG/versions?per_page=100&page=$PAGE")"
  N="$(printf '%s' "$CHUNK" | jq -r 'length')"
  [ "$N" -gt 0 ] || break
  VERSIONS_JSON="$(printf '%s' "$VERSIONS_JSON" "$CHUNK" | jq -s 'add')"
  [ "$N" -lt 100 ] && break
  PAGE=$((PAGE+1))
done
# 版本 tag 形如 <类型>-YYYYMMDDHHmm；按 version 分组（同一 tag 可能挂在多个 version 上），
# 以该 version 内最大时间戳排序，保留最新 KEEP 个 version，其余整版本删除（v3.6）
DELETABLE="$(printf '%s' "$VERSIONS_JSON" | python3 -c "
import sys, json, re
typ = '$TYPE'
versions = []
for v in json.load(sys.stdin):
    all_tags = (v.get('metadata', {}).get('container', {}).get('tags') or [])
    tags = [t for t in all_tags if re.fullmatch(re.escape(typ) + r'-(\d{12})', t)]
    if not tags:
        continue
    if typ in all_tags:
        print('#SKIP-FLOAT', max(tags), v['id'], file=sys.stderr)  # 该 version 同时挂浮标，永不删除
        continue
    versions.append((max(tags), v['id'], sorted(tags)))
versions.sort(reverse=True)
for t, vid, tags in versions[$KEEP:]:
    print(t, vid)
")"
if [ -z "$DELETABLE" ]; then echo "CLEANUP_OK $TYPE：保留浮标 + 最新 $KEEP 个时间戳，无更旧版本"; exit 0; fi
echo "$DELETABLE" | awk '{print "将删除 tag:", $1, "(dry-run)"}'
if [ "$APPLY" -ne 1 ]; then echo "CLEANUP_DRYRUN $TYPE（--apply 才真删）"; exit 0; fi
echo "$DELETABLE" | while read -r t vid; do
  code="$(curl -s -o /dev/null -w '%{http_code}' -X DELETE -H "Authorization: token $TOKEN" "https://api.github.com/users/$OWNER/packages/container/$PKG/versions/$vid")"
  echo "DELETED $t [$code]"
done
echo "CLEANUP_DONE $TYPE"
