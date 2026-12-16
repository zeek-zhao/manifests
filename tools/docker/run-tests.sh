#!/bin/bash
# run-tests.sh — F-100 v3 E2E（CI 与本地同一入口）。
# 用法: bash tools/docker/run-tests.sh [阶段...]    # 无参=全链；阶段: build-base build pull unpack checkout
#       encrypt-negative update-ask cleanup-assert skip-assert cleanup
# 环境: OWNER、GH_PAT/GHCR_TOKEN（push/pull ghcr）、POOL_MIRROR_AGE_PUB（CI 覆盖 demo 公钥）
# F-100b：demo 私钥内嵌测试镜像（tools/docker/Dockerfile.test，仅测试），PUB/KEY 自动取出，无需自备
set -uo pipefail
DOCKER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$DOCKER_DIR/../.." rev-parse --show-toplevel 2>/dev/null || echo "$DOCKER_DIR/../..")"
OWNER="${OWNER:-zeek-zhao}"; IMAGE="ghcr.io/${OWNER}/manifests"
WS="${POOL_TEST_WS:-/tmp/pool-docker-tests}"
PASS=0; FAIL=0
say() { echo "[$(date +%T)] $*"; }
phase() { # phase <名> <命令...>
  local name="$1"; shift
  say "▶ $name"
  local log; log="$WS/log-$name.txt"
  if "$@" >"$log" 2>&1; then
    PASS=$((PASS+1)); echo "PASS $name"
    grep -E "SKIP|BUILD_OK|PACK_OK|UNPACK_DONE|落位统计|【检出统计】|BRANCH|CLEANUP|UNPACK_FAIL|PUSH_OK" "$log" | head -12 | sed 's/^/    /'
  else
    FAIL=$((FAIL+1)); echo "FAIL $name（log: $log）"; tail -15 "$log" | sed 's/^/    ! /'
  fi
}
assert() { # assert <名> <文件> <grep -E 模式> — 在阶段日志内断言证据行
  local name="$1" file="$2" pat="$3"
  if grep -qE "$pat" "$file" 2>/dev/null; then PASS=$((PASS+1)); echo "PASS assert:$name"
  else FAIL=$((FAIL+1)); echo "FAIL assert:$name（缺 '$pat'，log: $file）"; tail -8 "$file" | sed 's/^/    ! /'; fi
}

# ---- 环境准备 ----
mkdir -p "$WS"
# 容器内 root 写过的文件宿主普通用户删不掉：统一用容器 root 清理（镜像缺失时回退宿主 rm）
clean_ws() {
  docker run --rm -v "$WS":/w "$IMAGE:base" sh -c 'rm -rf /w/* /w/.[!.]*' >/dev/null 2>&1 || rm -rf "$WS"/* "$WS"/.[!.]* 2>/dev/null || true
}
clean_ws
# F-100b：测试镜像内置 demo 私钥——PUB/KEY 从镜像取出，用户不再自备密钥
# （POOL_MIRROR_AGE_PUB 仍可覆盖 PUB；v3.6 密钥固定化：build 需 --age-key 注入私钥文件）
AGE_KEY_FILE="${POOL_MIRROR_AGE_KEY_FILE:-}"
[ -n "$AGE_KEY_FILE" ] || for c in "$REPO_ROOT/../.secrets/pool-mirror-demo.key" "$REPO_ROOT/.secrets/pool-mirror-demo.key"; do
  [ -f "$c" ] && AGE_KEY_FILE="$c" && break
done
if ! docker image inspect "$IMAGE:test" >/dev/null 2>&1; then
  if [ -z "$AGE_KEY_FILE" ] || [ ! -f "$AGE_KEY_FILE" ]; then
    FAIL=$((FAIL+1)); echo "FAIL build-test（镜像不存在且未找到 age 私钥文件：设 POOL_MIRROR_AGE_KEY_FILE 或放置 .secrets/pool-mirror-demo.key）"
  else
    phase build-test bash "$DOCKER_DIR/build-test.sh" --age-key "$AGE_KEY_FILE"
  fi
else
  PASS=$((PASS+1)); echo "PASS build-test（复用现有 $IMAGE:test）"
fi
PUB="$WS/age.pub"
if [ -n "${POOL_MIRROR_AGE_PUB:-}" ]; then printf '%s\n' "$POOL_MIRROR_AGE_PUB" > "$PUB"
else docker run --rm "$IMAGE:test" cat /opt/keys/pool-mirror.pub > "$PUB"; fi
KEY="$WS/demo.key"
CID="pool-key-extract-setup-$$"; docker create --name "$CID" "$IMAGE:test" >/dev/null
docker cp "$CID:/opt/keys/pool-mirror.key" "$KEY" >/dev/null && docker rm -f "$CID" >/dev/null
chmod 600 "$KEY"
say "demo 私钥/公钥已从测试镜像取出（仅测试）"
BADKEY="$WS/bad-key"
if command -v age-keygen >/dev/null 2>&1; then age-keygen -o "$BADKEY" >/dev/null 2>&1
else docker run --rm --user "$(id -u):$(id -g)" -v "$WS:/k" "$IMAGE:base" age-keygen -o /k/bad-key >/dev/null 2>&1; fi
chmod 600 "$BADKEY" 2>/dev/null || true
# ensure-dec <组> — v3.6 语义：拉前校验，ghcr demo 整包必须可用当前 test 镜像内置私钥解开；
# 解不开（陈旧 float / 旧公钥加密）= FAIL（不再静默自愈）。--allow-repack（已解析到 ALLOW_REPACK）才启用旧行为
# （本地重 pack --pub 当前内置公钥并 push 覆盖，仅供本地调试/修复用）。
ensure-dec() {
  local grp="$1" chk
  chk="$WS/chk-$grp.age"
  CID="pool-dec-chk-$$-$grp"
  docker create --name "$CID" "$IMAGE:$grp" >/dev/null 2>&1 || { docker pull -q "$IMAGE:$grp" >/dev/null; docker create --name "$CID" "$IMAGE:$grp" >/dev/null; }
  docker cp "$CID:/opt/pool.tar.gz.age" "$chk" >/dev/null && docker rm -f "$CID" >/dev/null
  if docker run --rm -v "$WS":/w "$IMAGE:test" age -d -i /opt/keys/pool-mirror.key -o "/w/chk-$grp.tar.gz" "/w/chk-$grp.age" >/dev/null 2>&1; then
    PASS=$((PASS+1)); echo "PASS package-key-consistent:$grp（ghcr 整包可用当前内置私钥解开=密钥一致）"
  elif [ "$ALLOW_REPACK" -eq 1 ]; then
    say "$grp ghcr 整包与当前 test 镜像密钥不一致 → --allow-repack：本地重 pack 并 push 覆盖 $IMAGE:$grp"
    phase "repack-$grp" bash "$DOCKER_DIR/pool-pack.sh" "$grp" --pub "$PUB" --push
  else
    FAIL=$((FAIL+1)); echo "FAIL package-key-consistent:$grp（ghcr 整包无法用当前内置私钥解开=密钥不一致；先 pool-pack.sh $grp --pub <当前公钥> --push 覆盖，或本地调试加 --allow-repack）"
  fi
  rm -f "$chk" "$WS/chk-$grp.tar.gz"
}

# fixture manifest git（repo init -u file:// 用）
FIX_GIT="$WS/fixture-manifests.git"
rm -rf "$FIX_GIT"; git init -q --bare -b main "$FIX_GIT"
FGIT="$WS/fixture-manifests-work"; rm -rf "$FGIT"; git init -q -b main "$FGIT"
cp "$DOCKER_DIR/fixtures/default-test.xml" "$FGIT/default-test.xml"
git -C "$FGIT" add -A && git -C "$FGIT" -c user.name=test -c user.email=test@local commit -qm "fixture"
git -C "$FGIT" push -q "$FIX_GIT" main
export MANIFESTS_FIXTURE="file://$FIX_GIT"

ALLOW_REPACK=0
PHASES=()
for a in "$@"; do
  if [ "$a" = "--allow-repack" ]; then ALLOW_REPACK=1; else PHASES+=("$a"); fi
done
if [ "${#PHASES[@]}" -eq 0 ] || [ "${PHASES[0]}" = "all" ]; then
  PHASES=(build-base build pull unpack checkout encrypt-negative update-ask cleanup-assert skip-assert cleanup v35-static demo-entry)
fi
for p in "${PHASES[@]}"; do
case "$p" in
  build-base)
    phase build-base bash "$REPO_ROOT/tools/ci/build-base.sh"
    docker run --rm "$IMAGE:base" pool-base-info > "$WS/log-base-info.txt" 2>&1 \
      && assert base-manifests-git "$WS/log-base-info.txt" 'manifests\.git: bare OK' || { FAIL=$((FAIL+1)); echo "FAIL base-info"; }
    ;;
  build)
    phase pack-demo-plain bash "$DOCKER_DIR/pool-pack.sh" demo-plain --pub "$PUB" --push
    phase pack-demo-enc   bash "$DOCKER_DIR/pool-pack.sh" demo-enc   --pub "$PUB" --push
    ;;
  pull)
    phase pull-demo-plain docker pull -q "$IMAGE:demo-plain"
    phase pull-demo-enc   docker pull -q "$IMAGE:demo-enc"
    ;;
  unpack)
    # F-100 v3.5 T4：密钥-包一致性自愈——ghcr demo 整包若不可用当前 test 内置私钥解开（陈旧 float/旧公钥加密），本地重 pack 并 push 覆盖
    ensure-dec demo-plain
    ensure-dec demo-enc
    docker run --rm -v "$WS":/w "$IMAGE:base" rm -rf /w/plain-mirror /w/enc-mirror
    phase unpack-demo-plain bash "$REPO_ROOT/tools/consume/pool-unpack.sh" demo-plain "$WS/plain-mirror" --yes
    assert unpack-plain-new "$WS/log-unpack-demo-plain.txt" '新增 2，复用 0'
    assert unpack-plain-demakey "$WS/log-unpack-demo-plain.txt" '使用测试镜像内置 demo 私钥'
    # F-100 T10「形态一致」三连固化：落位后逐裸仓 git fsck --full / rev-parse HEAD / log -1 --oneline
    phase repo-fsck-plain bash -c '
      set -e; RC=0
      for r in "$1"/plain-mirror/*/*.git; do
        [ -d "$r" ] || continue
        git -C "$r" fsck --full >/dev/null 2>&1 || { echo "fsck FAIL: $r"; exit 1; }
        git -C "$r" rev-parse HEAD >/dev/null 2>&1 || { echo "rev-parse FAIL: $r"; exit 1; }
        git -C "$r" log -1 --oneline >/dev/null 2>&1 || { echo "log FAIL: $r"; exit 1; }
        echo "OK $(basename "$r") HEAD=$(git -C "$r" rev-parse --short HEAD)"; RC=$((RC+1))
      done
      [ "$RC" -ge 1 ] || { echo "无裸仓"; exit 1; }
      echo "repo-fsck-plain: $RC 仓 OK"' -- "$WS"
    assert repo-fsck-plain-ok "$WS/log-repo-fsck-plain.txt" 'repo-fsck-plain: [1-9][0-9]* 仓 OK'
    phase unpack-demo-enc   bash "$REPO_ROOT/tools/consume/pool-unpack.sh" demo-enc "$WS/enc-mirror" --yes
    assert unpack-enc-new "$WS/log-unpack-demo-enc.txt" '新增 2，复用 0'
    phase repo-fsck-enc bash -c '
      set -e; RC=0
      for r in "$1"/enc-mirror/*/*.git; do
        [ -d "$r" ] || continue
        git -C "$r" fsck --full >/dev/null 2>&1 || { echo "fsck FAIL: $r"; exit 1; }
        git -C "$r" rev-parse HEAD >/dev/null 2>&1 || { echo "rev-parse FAIL: $r"; exit 1; }
        git -C "$r" log -1 --oneline >/dev/null 2>&1 || { echo "log FAIL: $r"; exit 1; }
        echo "OK $(basename "$r") HEAD=$(git -C "$r" rev-parse --short HEAD)"; RC=$((RC+1))
      done
      [ "$RC" -ge 1 ] || { echo "无裸仓"; exit 1; }
      echo "repo-fsck-enc: $RC 仓 OK"' -- "$WS"
    assert repo-fsck-enc-ok "$WS/log-repo-fsck-enc.txt" 'repo-fsck-enc: [1-9][0-9]* 仓 OK'
    phase unpack-again bash "$REPO_ROOT/tools/consume/pool-unpack.sh" demo-plain "$WS/plain-mirror" -k "$KEY" --yes
    assert unpack-reuse-only "$WS/log-unpack-again.txt" '新增 0，复用 2'
    ;;
  checkout)
    for grp in demo-plain demo-enc; do
      FXML="$WS/manifest-$grp"; rm -rf "$FXML" "$WS/fixture-$grp.git"
      git init -q --bare -b main "$WS/fixture-$grp.git"
      git init -q -b main "$FXML"
      python3 - "$DOCKER_DIR/fixtures/default-test.xml" "$grp" > "$FXML/default-test.xml" <<'PY'
import sys, xml.etree.ElementTree as ET
t = ET.parse(sys.argv[1]); g = sys.argv[2]
for p in list(t.getroot().findall('project')):
    if g not in (p.get('groups') or '').split(','): t.getroot().remove(p)
t.write(sys.stdout, encoding='unicode')
PY
      git -C "$FXML" add -A && git -C "$FXML" -c user.name=test -c user.email=test@local commit -qm "fixture $grp"
      git -C "$FXML" push -q "$WS/fixture-$grp.git" main
      bash "$DOCKER_DIR/gen-checkout.sh" -m "file:///ws/fixture-$grp.git" -g "$grp" --reference "/ws/$([ "$grp" = demo-plain ] && echo plain-mirror || echo enc-mirror)" -o "$WS/work-$grp" > "$WS/log-gen-checkout-$grp.txt" 2>&1 \
        && PASS=$((PASS+1)) && echo "PASS gen-checkout:$grp" || { FAIL=$((FAIL+1)); echo "FAIL gen-checkout:$grp"; cat "$WS/log-gen-checkout-$grp.txt"; }
      docker run --rm -v "$WS":/w "$IMAGE:base" rm -rf "/w/ws-$grp"; mkdir -p "$WS/ws-$grp"
      docker run --rm -v "$WS":/ws -w "/ws/ws-$grp" -e CHECKOUT_WS=/ws/ws-$grp "$IMAGE:base" bash "/ws/work-$grp/checkout.sh" > "$WS/log-checkout-$grp.txt" 2>&1 \
        && PASS=$((PASS+1)) && echo "PASS checkout:$grp" || { FAIL=$((FAIL+1)); echo "FAIL checkout:$grp"; tail -10 "$WS/log-checkout-$grp.txt"; }
      assert "checkout-branch:$grp" "$WS/log-checkout-$grp.txt" 'BRANCH .* -> main'
      CHKB="[ $grp = demo-plain ] && echo product-sample || echo yp-distro"; CHKREPO=$(bash -c "$CHKB")
      docker run --rm -v "$WS":/ws "$IMAGE:base" bash -c "git -C /ws/ws-$grp/$CHKREPO symbolic-ref -q HEAD" | grep -qx 'refs/heads/main' \
        && PASS=$((PASS+1)) && echo "PASS checkout-attached:$grp" || { FAIL=$((FAIL+1)); echo "FAIL checkout-attached:$grp（HEAD 未落在 main）"; }
      assert "checkout-local-obj:$grp" "$WS/log-checkout-$grp.txt" '【检出统计】仓数 2（本地对象命中 2 / 网络回退 0）'
    done
    docker run --rm -v "$WS":/ws -w "/ws/ws-demo-plain" -e CHECKOUT_WS=/ws/ws-demo-plain "$IMAGE:base" bash "/ws/work-demo-plain/checkout.sh" > "$WS/log-checkout-again.txt" 2>&1 \
      && PASS=$((PASS+1)) && echo "PASS checkout-idempotent" || { FAIL=$((FAIL+1)); echo "FAIL checkout-idempotent"; tail -5 "$WS/log-checkout-again.txt"; }
    ;;
  encrypt-negative)
    set +e
    bash "$REPO_ROOT/tools/consume/pool-unpack.sh" demo-enc "$WS/enc-mirror-neg" -k "$BADKEY" --yes > "$WS/log-enc-neg.txt" 2>&1
    rc=$?; set +e   # 恢复脚本头部初始语义（无 -e）：此前误写 set -e 会污染后续 phase 断言（无匹配证据行时 pipefail rc=1 触发 errexit 静默退出）
    if [ $rc -ne 0 ] && grep -q "UNPACK_FAIL age 解密失败" "$WS/log-enc-neg.txt"; then PASS=$((PASS+1)); echo "PASS encrypt-negative"
    else FAIL=$((FAIL+1)); echo "FAIL encrypt-negative（rc=$rc）"; tail -5 "$WS/log-enc-neg.txt"; fi
    ;;
  update-ask)
    phase update-ask bash "$REPO_ROOT/tools/consume/pool-unpack.sh" demo-plain "$WS/plain-mirror" -k "$KEY" --tag demo-plain --yes
    assert update-digest-nochange "$WS/log-update-ask.txt" 'PULL '
    ;;
  cleanup-assert)
    phase cleanup-dryrun bash "$DOCKER_DIR/pool-tag-cleanup.sh" demo-plain
    ;;
  skip-assert)
    phase base-skip bash "$REPO_ROOT/tools/ci/build-base.sh"
    assert base-skip-line "$WS/log-base-skip.txt" 'SKIP base 重建'
    ;;
  cleanup)
    say "清理 $WS（保留日志目录 $WS/logs 归档可改）"
    ;;
  v35-static)
    # F-100 v3.5 T3：v3.5 交付物静态断言（不改 workflow/入口脚本本身）
    WF="$REPO_ROOT/.github/workflows/docker-v3.yml"
    if grep -q -- '--push' "$WF" && grep -q '回拉自检' "$WF"; then
      PASS=$((PASS+1)); echo "PASS assert:workflow-push-pullback"
    else FAIL=$((FAIL+1)); echo "FAIL assert:workflow-push-pullback（docker-v3.yml 缺 --push 或 回拉自检）"; fi
    N6="$(grep -cE '^step [0-9] ' "$DOCKER_DIR/demo-entry.sh")"
    if [ "$N6" -eq 6 ] && grep -q 'UID_GID' "$DOCKER_DIR/demo-entry.sh" && grep -q 'DEMO_FROM_STEP' "$DOCKER_DIR/demo-entry.sh"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-entry-markers（6 步调用=$N6 + UID_GID + DEMO_FROM_STEP）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-entry-markers（6步标记数=$N6 或缺 UID_GID/DEMO_FROM_STEP）"; fi
    if grep -q '/opt/keys/pool-mirror.key' "$DOCKER_DIR/Dockerfile.test"; then
      PASS=$((PASS+1)); echo "PASS assert:test-image-builtin-key"
    else FAIL=$((FAIL+1)); echo "FAIL assert:test-image-builtin-key（Dockerfile.test 缺内置密钥段）"; fi
    if grep -q 'tags/list?n=1000' "$DOCKER_DIR/demo-entry.sh" && grep -q '选中: 浮标' "$DOCKER_DIR/demo-entry.sh" && grep -q '时间戳包密钥不一致，回退浮标' "$DOCKER_DIR/demo-entry.sh"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-tag-discovery（n=1000 分页 + 浮标优先 + 解密回退浮标防御）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-tag-discovery（缺 n=1000 分页 / 浮标优先 / 解密回退防御）"; fi
    if grep -q '/opt/build-stamp' "$DOCKER_DIR/demo-entry.sh" && grep -q 'DEMO_SKIP_VERSION_CHECK' "$DOCKER_DIR/demo-entry.sh" && grep -q 'build-stamp' "$DOCKER_DIR/Dockerfile.test"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-version-check（build-stamp 版本自检 + DEMO_SKIP_VERSION_CHECK）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check（缺 build-stamp / DEMO_SKIP_VERSION_CHECK）"; fi
    ;;
  demo-entry)
    # F-100 v3.5 T3：本地真跑 demo 一键流程（6 步）+ 产物属主断言（UID_GID=当前用户）
    DEMO_DIR="$WS/pool-demo"; mkdir -p "$DEMO_DIR"
    # v3.6.1 版本自检两分支验证（stamp 一律 UTC）：先取 ghcr 最新 test-<stamp>
    GHCR_REPO="$(echo "$IMAGE" | sed 's|^https\?://||')"
    RT="$(curl -fsS --max-time 20 "https://ghcr.io/token?service=ghcr.io&scope=repository:${GHCR_REPO#ghcr.io/}:pull" 2>/dev/null | jq -r .token 2>/dev/null || true)"
    LATEST_TEST_TAG=""
    for _try in 1 2 3; do
      LATEST_TEST_TAG="$(curl -sS --max-time 30 -H "Authorization: Bearer $RT" "https://ghcr.io/v2/${GHCR_REPO#ghcr.io/}/tags/list?n=1000" 2>/dev/null | jq -r '[.tags[]? | select(test("^test-[0-9]{12}$"))] | max // ""' 2>/dev/null || true)"
      [ -n "$LATEST_TEST_TAG" ] && break
      sleep 2
    done
    say "ghcr 最新 test tag: ${LATEST_TEST_TAG:-<无，跳过两分支验证>}"
    if [ -n "${LATEST_TEST_TAG:-}" ]; then
      # 分支A 拦截：伪 stamp（UTC 口径略旧）→ 步骤0 必须 FATAL exit 10
      OLD_STAMP="$(python3 -c "print(str(int('${LATEST_TEST_TAG#test-}')-1).zfill(12))")"
      printf '%s\n' "$OLD_STAMP" > "$WS/fake-old-stamp"
      if docker run --rm -v "$DEMO_DIR":/pd -v /var/run/docker.sock:/var/run/docker.sock -v "$WS/fake-old-stamp":/opt/build-stamp:ro -e UID_GID="$(id -u):$(id -g)" "$IMAGE:test" demo >"$WS/log-demo-vc-old.txt" 2>&1; then
        FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check-old（伪旧 stamp $OLD_STAMP 未被拦截）"
      elif grep -q 'FATAL] 本地 test 镜像过旧' "$WS/log-demo-vc-old.txt" && grep -q 'docker pull' "$WS/log-demo-vc-old.txt"; then
        PASS=$((PASS+1)); echo "PASS assert:demo-version-check-old（伪旧 stamp $OLD_STAMP 被拦截 exit10+提示 pull）"
      else
        FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check-old（拦截但文案缺 FATAL/pull 提示）"; fi
      # 分支B 放行：伪 stamp（略新）→ 步骤0 放行
      # 放行分支：正式 demo-onekey（本地镜像 stamp 为 UTC 口径，应 >= ghcr 最新）→ 在日志断言「镜像为最新，继续」
    fi
    phase demo-onekey docker run --rm -v "$DEMO_DIR":/pd -v /var/run/docker.sock:/var/run/docker.sock -e UID_GID="$(id -u):$(id -g)" "$IMAGE:test" demo
    assert demo-from-step-or-pass "$WS/log-demo-onekey.txt" 'DEMO PASS|DEMO_FROM_STEP'
    assert demo-six-steps "$WS/log-demo-onekey.txt" '\[步骤 6/6\]'
    assert demo-repos-nonzero "$WS/log-demo-onekey.txt" '检出工作区.*仓 [1-9][0-9]*'
    if [ -n "${LATEST_TEST_TAG:-}" ]; then assert demo-version-check-pass "$WS/log-demo-onekey.txt" '镜像为最新，继续'; fi
    assert demo-alt-relpath "$WS/log-demo-onekey.txt" '改写文件 [1-9][0-9]* 个'
    ALTBAD="$(grep -l '^/pd/' "$DEMO_DIR"/work/.repo/projects/*/objects/info/alternates "$DEMO_DIR"/work/.repo/project-objects/*/*/objects/info/alternates 2>/dev/null | wc -l)"
    if [ "$ALTBAD" -eq 0 ]; then
      PASS=$((PASS+1)); echo "PASS assert:demo-alt-no-abs（alternates 无 /pd 绝对前缀）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-alt-no-abs（$ALTBAD 个 alternates 仍含绝对路径）"; fi
    FOWNER="$(stat -c '%u' "$DEMO_DIR/plain-mirror" 2>/dev/null || echo none)"
    if [ "$FOWNER" = "$(id -u)" ]; then
      PASS=$((PASS+1)); echo "PASS assert:demo-owner（plain-mirror 属主 uid=$FOWNER=当前用户）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-owner（plain-mirror 属主 uid=$FOWNER ≠ $(id -u)）"; fi
    ;;
  *) echo "未知阶段 $p" >&2; FAIL=$((FAIL+1));;
esac
done
echo "== run-tests 汇总: PASS=$PASS FAIL=$FAIL =="
[ "$FAIL" -eq 0 ]
