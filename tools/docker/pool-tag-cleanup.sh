#!/bin/bash
# pool-tag-cleanup.sh — F-100 v3：同类型版本 tag 保留最新 3 个（浮标不计入）；默认 dry-run，--yes 才真删。
# 用法: bash tools/docker/pool-tag-cleanup.sh <类型前缀> [--yes]
# 凭证: GHCR_TOKEN / GH_PAT / GITHUB_TOKEN（删除需 packages 写权限；CI 用 GITHUB_TOKEN）。
set -euo pipefail
OWNER="${OWNER:-zeek-zhao}"; PKG="manifests"; KEEP=3
TYPE="${1:?用法: pool-tag-cleanup.sh <类型> [--yes]}"; YES=0
[ "${2:-}" = "--yes" ] && YES=1
TOKEN="${GHCR_TOKEN:-${GH_PAT:-${GITHUB_TOKEN:-}}}"
[ -n "$TOKEN" ] || { echo "缺 GHCR_TOKEN/GH_PAT/GITHUB_TOKEN" >&2; exit 2; }
api() { curl -fsS -H "Authorization: token $TOKEN" -H "Accept: application/vnd.github+json" "$@"; }
# 找到该用户的 container package id（同 repo 的包通常与仓同名）
PID="$(api "https://api.github.com/users/$OWNER/packages/container/$PKG" | jq -r '.id // empty')" || PID=""
if [ -z "$PID" ]; then echo "CLEANUP_SKIP（package $PKG 不存在或无权限）"; exit 0; fi
VERSIONS_JSON="$(api "https://api.github.com/users/$OWNER/packages/container/$PKG/versions?per_page=100")"
# 版本 tag 形如 <类型>-YYYYMMDDHHmm；按时间戳倒序，第 4 个起为待删
DELETABLE="$(printf '%s' "$VERSIONS_JSON" | python3 -c "
import sys, json, re
typ = '$TYPE'
rows = []
for v in json.load(sys.stdin):
    for t in (v.get('metadata', {}).get('container', {}).get('tags') or []):
        m = re.fullmatch(re.escape(typ) + r'-(\d{12})', t)
        if m: rows.append((m.group(1), t, v['id']))
rows.sort(reverse=True)
seen = set(); out = []
for ts, t, vid in rows:
    if t in seen: continue
    seen.add(t)
    out.append((t, vid))
for t, vid in out[$KEEP:]:
    print(t, vid)
")"
if [ -z "$DELETABLE" ]; then echo "CLEANUP_OK $TYPE：保留 $KEEP 个，无更旧版本"; exit 0; fi
echo "$DELETABLE" | awk '{print "将删除 tag:", $1, "(dry-run)"}'
if [ "$YES" -ne 1 ]; then echo "CLEANUP_DRYRUN $TYPE（--yes 才真删）"; exit 0; fi
echo "$DELETABLE" | while read -r t vid; do
  code="$(curl -s -o /dev/null -w '%{http_code}' -X DELETE -H "Authorization: token $TOKEN" "https://api.github.com/users/$OWNER/packages/container/$PKG/versions/$vid")"
  echo "DELETED $t [$code]"
done
echo "CLEANUP_DONE $TYPE"
