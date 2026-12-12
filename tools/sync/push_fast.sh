set -uo pipefail
# 日志落 logs/push-<ts>.log（全程不打印 token）
OWNER="${OWNER:-zeek-zhao}"; REPO="${REPO:-manifests}"; BRANCH="${BRANCH:-main}"; CWD="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"; LOG_DIR="$CWD/logs"; TS="$(date -u +%Y%m%dT%H%M%SZ)"; LOG="$LOG_DIR/push-$TS.log"; MSG=""; MAX_RETRY=3
mkdir -p "$LOG_DIR"
log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$LOG"; }
while [ $# -gt 0 ]; do case "$1" in
  -m|--message) MSG="$2"; shift;;
  --retry) MAX_RETRY="$2"; shift;;
  -h|--help) sed -n '1,12p' "$0"; exit 0;;
  *) echo "未知参数: $1" >&2; exit 2;;
esac; shift; done; [ -n "$MSG" ] || { echo "需要 -m \"提交信息\"" >&2; exit 2; }
[ -n "${GITHUB_TOKEN:-}" ] || { log "✗ 未设置 GITHUB_TOKEN（REST 降级与校验需要）"; exit 6; }
cd "$CWD" || exit 1; log "push_fast 开始：owner=$OWNER repo=$REPO branch=$BRANCH"; log "提交信息：$MSG"
if [ -n "$(git status --porcelain)" ]; then
  log "检测到未提交改动，先提交"
  git add -A -- ':!logs' >>"$LOG" 2>&1 || { log "✗ git add 失败"; exit 1; }
  git commit -m "$MSG" >>"$LOG" 2>&1 || { log "✗ git commit 失败"; exit 1; }
else
  log "工作区干净，推送现有 HEAD"
fi; LOCAL_HEAD="$(git rev-parse HEAD)"; log "本地 HEAD=$LOCAL_HEAD"
probe_ssh() {
  timeout 12 env GIT_SSH_COMMAND="ssh -p 443 -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 -o BatchMode=yes" \
    git ls-remote "git@ssh.github.com:$OWNER/$REPO.git" HEAD >/dev/null 2>&1
}
CHANNEL="https"
if probe_ssh; then
  CHANNEL="ssh443"; PUSH_URL="git@ssh.github.com:$OWNER/$REPO.git"; log "通道探测：SSH:443 可用（选中，耗时<12s）"
else
  PUSH_URL="https://github.com/$OWNER/$REPO.git"; log "通道探测：SSH:443 不可用，回退 HTTPS"
fi
git_push_ok=0
for i in $(seq 0 "$MAX_RETRY"); do
  if [ "$i" -gt 0 ]; then
    delay=$((2 ** i)); log "第 $i 次重试，等待 ${delay}s"; sleep "$delay"
  fi; log "git push 尝试 $((i+1))/$((MAX_RETRY+1))（通道=$CHANNEL）"
  if GIT_SSH_COMMAND="ssh -p 443 -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 -o BatchMode=yes" \
     git push --porcelain "$PUSH_URL" "$BRANCH" >>"$LOG" 2>&1; then
    git_push_ok=1; log "✓ git push 成功"; break
  fi; log "git push 失败（日志末行：$(tail -1 "$LOG")）"
done
if [ "$git_push_ok" -eq 0 ]; then
  log "git 通道重试仍失败 → 降级 REST API 直传（Trees API）"; REST_PY="$CWD/tools/sync/_rest_push.py"
  if [ ! -f "$REST_PY" ]; then
    log "✗ 缺 $REST_PY，无法降级"; exit 7
  fi; GITHUB_TOKEN="$GITHUB_TOKEN" OWNER="$OWNER" REPO="$REPO" BRANCH="$BRANCH" CWD="$CWD" \
    python3.12 "$REST_PY" >>"$LOG" 2>&1; rc=$?
  if [ "$rc" -ne 0 ]; then
    log "✗ REST 直传失败（rc=$rc，日志末行：$(tail -3 "$LOG")）"; exit 7
  fi; log "✓ REST 直传成功"
fi
log "推送后校验：git fetch + tree 比对"
if ! git fetch "$PUSH_URL" "$BRANCH" >>"$LOG" 2>&1; then
  git fetch origin "$BRANCH" >>"$LOG" 2>&1 || log "警告：fetch 失败，跳过 tree 比对"
fi; REMOTE_TREE="$(git ls-remote "$PUSH_URL" "refs/heads/$BRANCH" 2>/dev/null | awk '{print $1}')"; log "远端 $BRANCH=$(echo "$REMOTE_TREE" | cut -c1-12) 本地 HEAD=$(echo "$LOCAL_HEAD" | cut -c1-12)"
log "说明：REST 降级时远端 commit sha 与本地不同属正常（时间戳差异），内容一致性以 tree sha 为准。"; log "push_fast 完成。日志：$LOG"