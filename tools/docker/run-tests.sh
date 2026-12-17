#!/bin/bash
# run-tests.sh — F-105 v3 E2E（CI 与本地同一入口）。
# 用法: bash tools/docker/run-tests.sh [阶段...]    # 无参=全链；阶段: build-base build pull unpack checkout
#       encrypt-negative update-ask cleanup-assert skip-assert cleanup v35-static demo-entry
# 环境: OWNER、GH_PAT/GHCR_TOKEN（pack clone 私有仓 + push ghcr）、AGE_PUB（CI 覆盖测试公钥）
# F-105 定案：组 public-test / private-test；manifest 唯一（包内 manifests 仓本体）；单一落位顶层
# mirror/（repos + manifests + tools + README），跨组增量只增不减。
# 测试私钥内嵌测试镜像（tools/docker/Dockerfile.test），PUB/KEY 自动取出，无需自备。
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

# F-106 P1：容器进程身份=宿主 uid:gid 直通（不 root、不 chown）；HOME 指到可写 /tmp；
# docker.sock 组由调用处按需 --group-add 追加。路径字面一致：-v "$X:$X" -w "$X"。
RUN_AS_ME=(--user "$(id -u):$(id -g)" -e HOME=/tmp)
SOCK_GID="$(stat -c %g /var/run/docker.sock 2>/dev/null || true)"
SOCK_ARGS=(); [ -n "$SOCK_GID" ] && SOCK_ARGS=(--group-add "$SOCK_GID")

# ---- 环境准备 ----
mkdir -p "$WS"
# 容器内 root 写过的文件宿主普通用户删不掉：统一用容器 root 清理（镜像缺失时回退宿主 rm）
clean_ws() {
  docker run --rm -v "$WS:$WS" -e W="$WS" "$IMAGE:base" sh -c 'rm -rf "$W"/* "$W"/.[!.]*' >/dev/null 2>&1 || rm -rf "$WS"/* "$WS"/.[!.]* 2>/dev/null || true
}
clean_ws
# 测试镜像内置测试私钥——PUB/KEY 从镜像取出，用户不再自备密钥
# （AGE_PUB 仍可覆盖 PUB；密钥固定化：build 需 --age-key 注入私钥文件）
AGE_KEY_FILE="${POOL_MIRROR_AGE_KEY_FILE:-}"
[ -n "$AGE_KEY_FILE" ] || for c in "$REPO_ROOT/../.secrets/pool-mirror.key" "$REPO_ROOT/.secrets/pool-mirror.key" "$REPO_ROOT/../.secrets/pool-mirror-demo.key" "$REPO_ROOT/.secrets/pool-mirror-demo.key"; do
  [ -f "$c" ] && AGE_KEY_FILE="$c" && break
done
docker rmi -f "$IMAGE:test" >/dev/null 2>&1 || true   # 无条件重建：本地 :test 可能被上一轮 demo pull 覆盖为远端旧镜像（build-stamp 对比不可靠）
if ! docker image inspect "$IMAGE:test" >/dev/null 2>&1; then
  if [ -z "$AGE_KEY_FILE" ] || [ ! -f "$AGE_KEY_FILE" ]; then
    FAIL=$((FAIL+1)); echo "FAIL build-test（镜像不存在且未找到 age 私钥文件：设 POOL_MIRROR_AGE_KEY_FILE 或放置 .secrets/pool-mirror.key）"
  else
    phase build-test bash "$DOCKER_DIR/build-test.sh" --age-key "$AGE_KEY_FILE" --push   # 推 :test/:test-<stamp>，后续 demo pull 才不会被远端旧镜像覆盖
  fi
else
  PASS=$((PASS+1)); echo "PASS build-test（复用现有 $IMAGE:test）"
fi
PUB="$WS/age.pub"
if [ -n "${AGE_PUB:-}" ]; then printf '%s\n' "${AGE_PUB}" > "$PUB"
else docker run --rm "$IMAGE:test" cat /opt/keys/pool-mirror.pub > "$PUB"; fi
KEY="$WS/demo.key"
CID="pool-key-extract-setup-$$"; docker create --name "$CID" "$IMAGE:test" >/dev/null
docker cp "$CID:/opt/keys/pool-mirror.key" "$KEY" >/dev/null && docker rm -f "$CID" >/dev/null
chmod 600 "$KEY"
say "测试私钥/公钥已从测试镜像取出（仅测试）"
BADKEY="$WS/bad-key"
if command -v age-keygen >/dev/null 2>&1; then age-keygen -o "$BADKEY" >/dev/null 2>&1
else docker run --rm "${RUN_AS_ME[@]}" -v "$WS:$WS" "$IMAGE:base" age-keygen -o "$WS/bad-key" >/dev/null 2>&1; fi
chmod 600 "$BADKEY" 2>/dev/null || true
# ensure-dec <组> — 密钥一致性校验：ghcr 测试整包必须可用当前 test 镜像内置私钥解开；
# 解不开（陈旧 float / 旧公钥加密）= FAIL（不再静默自愈）。--allow-repack（已解析到 ALLOW_REPACK）才启用旧行为
# （本地重 pack --pub 当前内置公钥并 push 覆盖，仅供本地调试/修复用）。
ensure-dec() {
  local grp="$1" chk
  chk="$WS/chk-$grp.age"
  CID="pool-dec-chk-$$-$grp"
  docker pull -q "$IMAGE:$grp" >/dev/null 2>&1 || true   # 强制刷新远端浮标（本地旧镜像会掩盖密钥不一致）
  docker create --name "$CID" "$IMAGE:$grp" >/dev/null
  docker cp "$CID:/opt/pool.tar.gz.age" "$chk" >/dev/null && docker rm -f "$CID" >/dev/null
  if docker run --rm "${RUN_AS_ME[@]}" -v "$WS:$WS" "$IMAGE:test" age -d -i /opt/keys/pool-mirror.key -o "$WS/chk-$grp.tar.gz" "$WS/chk-$grp.age" >/dev/null 2>&1; then
    PASS=$((PASS+1)); echo "PASS package-key-consistent:$grp（ghcr 整包可用当前内置私钥解开=密钥一致）"
  elif [ "$ALLOW_REPACK" -eq 1 ]; then
    say "$grp ghcr 整包与当前 test 镜像密钥不一致 → --allow-repack：本地重 pack 并 push 覆盖 $IMAGE:$grp"
    phase "repack-$grp" bash "$DOCKER_DIR/pool-pack.sh" "$grp" --pub "$PUB" --push
  else
    FAIL=$((FAIL+1)); echo "FAIL package-key-consistent:$grp（ghcr 整包无法用当前内置私钥解开=密钥不一致；先 pool-pack.sh $grp --pub <当前公钥> --push 覆盖，或本地调试加 --allow-repack）"
  fi
  rm -f "$chk" "$WS/chk-$grp.tar.gz"
}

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
    phase pack-public-test bash "$DOCKER_DIR/pool-pack.sh" public-test --pub "$PUB" --push
    phase pack-private-test bash "$DOCKER_DIR/pool-pack.sh" private-test --pub "$PUB" --push
    ;;
  pull)
    phase pull-public-test  docker pull -q "$IMAGE:public-test"
    phase pull-private-test docker pull -q "$IMAGE:private-test"
    ;;
  unpack)
    # 密钥-包一致性校验；单一顶层 $WS/mirror 跨组增量落位（public 先、private 后，只增不减）
    ensure-dec public-test
    ensure-dec private-test
    docker run --rm -v "$WS:$WS" -e W="$WS" "$IMAGE:base" rm -rf "$WS/mirror" "$WS/ws-public-test" "$WS/ws-private-test"
    phase unpack-public-test bash "$REPO_ROOT/tools/consume/pool-unpack.sh" public-test "$WS/mirror" --yes
    assert unpack-public-new "$WS/log-unpack-public-test.txt" '新增 3，复用 0'      # 2 裸仓 + manifests 清单仓
    assert unpack-public-demakey "$WS/log-unpack-public-test.txt" '使用测试镜像内置 demo 私钥'
    # 「形态一致」三连固化：落位后逐裸仓 git fsck --full / rev-parse HEAD / log -1 --oneline
    phase repo-fsck-public bash -c '
      set -e; RC=0
      for r in "$1"/mirror/repos/*/*.git; do
        [ -d "$r" ] || continue
        git -C "$r" fsck --full >/dev/null 2>&1 || { echo "fsck FAIL: $r"; exit 1; }
        git -C "$r" rev-parse HEAD >/dev/null 2>&1 || { echo "rev-parse FAIL: $r"; exit 1; }
        git -C "$r" log -1 --oneline >/dev/null 2>&1 || { echo "log FAIL: $r"; exit 1; }
        echo "OK $(basename "$r") HEAD=$(git -C "$r" rev-parse --short HEAD)"; RC=$((RC+1))
      done
      [ "$RC" -ge 1 ] || { echo "无裸仓"; exit 1; }
      echo "repo-fsck-public: $RC 仓 OK"' -- "$WS"
    assert repo-fsck-public-ok "$WS/log-repo-fsck-public.txt" 'repo-fsck-public: [1-9][0-9]* 仓 OK'
    phase unpack-private-test bash "$REPO_ROOT/tools/consume/pool-unpack.sh" private-test "$WS/mirror" --yes
    assert unpack-private-incr "$WS/log-unpack-private-test.txt" '新增 2，复用 1'   # 2 新裸仓 + manifests 复用（ff 增量）
    phase repo-fsck-all bash -c '
      set -e; RC=0
      for r in "$1"/mirror/repos/*/*.git; do
        [ -d "$r" ] || continue
        git -C "$r" fsck --full >/dev/null 2>&1 || { echo "fsck FAIL: $r"; exit 1; }
        git -C "$r" rev-parse HEAD >/dev/null 2>&1 || { echo "rev-parse FAIL: $r"; exit 1; }
        RC=$((RC+1))
      done
      [ "$RC" -ge 4 ] || { echo "跨组增量后应 ≥4 仓（public 2 + private 2）"; exit 1; }
      echo "repo-fsck-all: $RC 仓 OK（跨组增量只增不减）"' -- "$WS"
    assert repo-fsck-all-ok "$WS/log-repo-fsck-all.txt" 'repo-fsck-all: [4-9][0-9]* 仓 OK'
    phase unpack-again bash "$REPO_ROOT/tools/consume/pool-unpack.sh" public-test "$WS/mirror" -k "$KEY" --yes
    assert unpack-reuse-only "$WS/log-unpack-again.txt" '新增 0，复用 3'
    ;;
  checkout)
    for grp in public-test private-test; do
      docker run --rm -v "$WS":/w "$IMAGE:base" rm -rf "/w/ws-$grp"; mkdir -p "$WS/ws-$grp"
      # 包内自带 checkout.sh（manifest 唯一源=包内 manifests 仓，-g 过滤别名组）
      docker run --rm "${RUN_AS_ME[@]}" -v "$WS:$WS" -w "$WS/ws-$grp" -e GROUP="$grp" "$IMAGE:base" \
        bash "$WS/mirror/tools/checkout.sh" > "$WS/log-checkout-$grp.txt" 2>&1 \
        && PASS=$((PASS+1)) && echo "PASS checkout:$grp" || { FAIL=$((FAIL+1)); echo "FAIL checkout:$grp"; tail -10 "$WS/log-checkout-$grp.txt"; }
      assert "checkout-branch:$grp" "$WS/log-checkout-$grp.txt" 'BRANCH .* -> main'
      case "$grp" in public-test) CHKREPO="public/tabharbor";; private-test) CHKREPO="private/standard-version";; esac   # 检出路径=manifest path 属性
      docker run --rm "${RUN_AS_ME[@]}" -v "$WS:$WS" "$IMAGE:base" bash -c "git -C '$WS/ws-$grp/$CHKREPO' symbolic-ref -q HEAD" | grep -qx 'refs/heads/main' \
        && PASS=$((PASS+1)) && echo "PASS checkout-attached:$grp" || { FAIL=$((FAIL+1)); echo "FAIL checkout-attached:$grp（HEAD 未落在 main）"; }
      assert "checkout-local-obj:$grp" "$WS/log-checkout-$grp.txt" '【检出统计】仓数 2（本地对象命中 2 / 网络回退 0）'
    done
    docker run --rm "${RUN_AS_ME[@]}" -v "$WS:$WS" -w "$WS/ws-public-test" -e GROUP=public-test "$IMAGE:base" \
      bash "$WS/mirror/tools/checkout.sh" > "$WS/log-checkout-again.txt" 2>&1 \
      && PASS=$((PASS+1)) && echo "PASS checkout-idempotent" || { FAIL=$((FAIL+1)); echo "FAIL checkout-idempotent"; tail -5 "$WS/log-checkout-again.txt"; }
    ;;
  encrypt-negative)
    set +e
    bash "$REPO_ROOT/tools/consume/pool-unpack.sh" private-test "$WS/mirror-neg" -k "$BADKEY" --yes > "$WS/log-enc-neg.txt" 2>&1
    rc=$?; set +e   # 恢复脚本头部初始语义（无 -e）：误写 set -e 会污染后续 phase 断言（pipefail rc=1 触发 errexit 静默退出）
    if [ $rc -ne 0 ] && grep -q "UNPACK_FAIL age 解密失败" "$WS/log-enc-neg.txt"; then PASS=$((PASS+1)); echo "PASS encrypt-negative"
    else FAIL=$((FAIL+1)); echo "FAIL encrypt-negative（rc=$rc）"; tail -5 "$WS/log-enc-neg.txt"; fi
    ;;
  update-ask)
    phase update-ask bash "$REPO_ROOT/tools/consume/pool-unpack.sh" public-test "$WS/mirror" -k "$KEY" --tag public-test --yes
    assert update-digest-nochange "$WS/log-update-ask.txt" 'PULL '
    ;;
  cleanup-assert)
    phase cleanup-dryrun bash "$DOCKER_DIR/pool-tag-cleanup.sh" public-test
    ;;
  skip-assert)
    phase base-skip bash "$REPO_ROOT/tools/ci/build-base.sh"
    assert base-skip-line "$WS/log-base-skip.txt" 'SKIP base 重建'
    ;;
  cleanup)
    say "清理 $WS（保留日志目录 $WS/logs 归档可改）"
    ;;
  v35-static)
    # 交付物静态断言（不改 workflow/入口脚本本身）
    WF="$REPO_ROOT/.github/workflows/docker-v3.yml"
    if grep -q -- '--push' "$WF" && grep -q '回拉自检' "$WF"; then
      PASS=$((PASS+1)); echo "PASS assert:workflow-push-pullback"
    else FAIL=$((FAIL+1)); echo "FAIL assert:workflow-push-pullback（docker-v3.yml 缺 --push 或 回拉自检）"; fi
    N6="$(grep -cE '^step [0-9] ' "$DOCKER_DIR/demo-entry.sh")"
    BADTOKEN='UID_'"GID"   # 字面量拆写：BDD 静态检视禁止本文件出现完整机制名
    if [ "$N6" -eq 6 ] && grep -q 'HOSTDIR' "$DOCKER_DIR/demo-entry.sh" && ! grep -q "$BADTOKEN" "$DOCKER_DIR/demo-entry.sh" && grep -q 'DEMO_FROM_STEP' "$DOCKER_DIR/demo-entry.sh"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-entry-markers（6 步调用=$N6 + HOSTDIR + 无退役机制 + DEMO_FROM_STEP）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-entry-markers（6步标记数=$N6 或缺 HOSTDIR/DEMO_FROM_STEP 或残留退役机制）"; fi
    if grep -q '/opt/keys/pool-mirror.key' "$DOCKER_DIR/Dockerfile.test"; then
      PASS=$((PASS+1)); echo "PASS assert:test-image-builtin-key"
    else FAIL=$((FAIL+1)); echo "FAIL assert:test-image-builtin-key（Dockerfile.test 缺内置密钥段）"; fi
    if grep -q 'tags/list?n=1000' "$DOCKER_DIR/demo-entry.sh" && grep -q '选中: 浮标' "$DOCKER_DIR/demo-entry.sh" && grep -q '时间戳包密钥不一致，回退浮标' "$DOCKER_DIR/demo-entry.sh"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-tag-discovery（n=1000 分页 + 浮标优先 + 解密回退浮标防御）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-tag-discovery（缺 n=1000 分页 / 浮标优先 / 解密回退防御）"; fi
    if grep -q '/opt/build-stamp' "$DOCKER_DIR/demo-entry.sh" && grep -q 'DEMO_SKIP_VERSION_CHECK' "$DOCKER_DIR/demo-entry.sh" && grep -q 'build-stamp' "$DOCKER_DIR/Dockerfile.test"; then
      PASS=$((PASS+1)); echo "PASS assert:demo-version-check（build-stamp 版本自检 + DEMO_SKIP_VERSION_CHECK）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check（缺 build-stamp / DEMO_SKIP_VERSION_CHECK）"; fi
    if grep -q 'default-test.xml' "$DOCKER_DIR/Dockerfile.test" || ls "$DOCKER_DIR/fixtures" >/dev/null 2>&1; then
      FAIL=$((FAIL+1)); echo "FAIL assert:no-fixture-manifest（F-105 定案：不得再有 fixture manifest）"
    else
      PASS=$((PASS+1)); echo "PASS assert:no-fixture-manifest（manifest 唯一=包内 manifests 仓本体）"
    fi
    ;;
  demo-entry)
    # 本地真跑一键流程（6 步）+ 产物属主断言（--user 直通=当前用户）
    DEMO_DIR="$WS/pool-demo"; mkdir -p "$DEMO_DIR"
    # 版本自检两分支验证（stamp 一律 UTC）：先取 ghcr 最新 test-<stamp>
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
      if docker run --rm "${RUN_AS_ME[@]}" "${SOCK_ARGS[@]}" -v "$DEMO_DIR:$DEMO_DIR" -w "$DEMO_DIR" -v /var/run/docker.sock:/var/run/docker.sock -v "$WS/fake-old-stamp":/opt/build-stamp:ro -e HOSTDIR="$DEMO_DIR" "$IMAGE:test" demo >"$WS/log-demo-vc-old.txt" 2>&1; then
        FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check-old（伪旧 stamp $OLD_STAMP 未被拦截）"
      elif grep -q 'FATAL] 本地 test 镜像过旧' "$WS/log-demo-vc-old.txt" && grep -q 'docker pull' "$WS/log-demo-vc-old.txt"; then
        PASS=$((PASS+1)); echo "PASS assert:demo-version-check-old（伪旧 stamp $OLD_STAMP 被拦截 exit10+提示 pull）"
      else
        FAIL=$((FAIL+1)); echo "FAIL assert:demo-version-check-old（拦截但文案缺 FATAL/pull 提示）"; fi
    fi
    docker pull -q "$IMAGE:test" >/dev/null 2>&1 || true   # 同步 ghcr 最新 test 供 demo 版本门禁比对
    if [ -n "$AGE_KEY_FILE" ] && [ -f "$AGE_KEY_FILE" ]; then
      phase build-test-refresh bash "$DOCKER_DIR/build-test.sh" --age-key "$AGE_KEY_FILE"   # 本地重建：确保 demo 跑当前代码（stamp 晚于 ghcr 浮标）
    fi
    phase demo-onekey docker run --rm "${RUN_AS_ME[@]}" "${SOCK_ARGS[@]}" -v "$DEMO_DIR:$DEMO_DIR" -w "$DEMO_DIR" -v /var/run/docker.sock:/var/run/docker.sock -e HOSTDIR="$DEMO_DIR" "$IMAGE:test" demo
    assert demo-from-step-or-pass "$WS/log-demo-onekey.txt" 'DEMO PASS|DEMO_FROM_STEP'
    assert demo-six-steps "$WS/log-demo-onekey.txt" '\[步骤 6/6\]'
    assert demo-repos-nonzero "$WS/log-demo-onekey.txt" '检出工作区.*仓 [1-9][0-9]*'
    if [ -n "${LATEST_TEST_TAG:-}" ]; then assert demo-version-check-pass "$WS/log-demo-onekey.txt" '镜像为最新，继续'; fi
    assert demo-alt-relpath "$WS/log-demo-onekey.txt" '改写文件 [1-9][0-9]* 个'
    ALTBAD="$(grep -lE '^/(pd|ws|out)/' "$DEMO_DIR"/work/.repo/projects/*/objects/info/alternates "$DEMO_DIR"/work/.repo/project-objects/*/*/objects/info/alternates 2>/dev/null | wc -l)"
    if [ "$ALTBAD" -eq 0 ]; then
      PASS=$((PASS+1)); echo "PASS assert:demo-alt-no-abs（alternates 无退役容器路径前缀）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-alt-no-abs（$ALTBAD 个 alternates 仍含退役路径）"; fi
    FOWNER="$(stat -c '%u' "$DEMO_DIR/mirror" 2>/dev/null || echo none)"
    if [ "$FOWNER" = "$(id -u)" ]; then
      PASS=$((PASS+1)); echo "PASS assert:demo-owner（mirror 属主 uid=$FOWNER=当前用户）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-owner（mirror 属主 uid=$FOWNER ≠ $(id -u)）"; fi
    # F-106 P2：LEDGER 断言
    if [ -f "$DEMO_DIR/mirror/pool-landing.json" ] && grep -q '"tag"' "$DEMO_DIR/mirror/pool-landing.json" && python3 -c "import json,sys;d=json.load(open('$DEMO_DIR/mirror/pool-landing.json'));sys.exit(0 if d else 1)" 2>/dev/null; then
      PASS=$((PASS+1)); echo "PASS assert:demo-ledger（pool-landing.json 存在且含组条目）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-ledger（LEDGER 缺失或为空）"; fi
    if grep -q '已落位组' "$WS/log-demo-onekey.txt" 2>/dev/null; then
      PASS=$((PASS+1)); echo "PASS assert:demo-ledger-shown（checkout 输出落位组展示）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:demo-ledger-shown（checkout 未展示已落位组）"; fi
    # F-106 P2：检出守护——他组检出冲突
    CONFLICT_LOG="$WS/log-demo-conflict.txt"
    ( cd "$DEMO_DIR/work" && docker run --rm "${RUN_AS_ME[@]}" "${SOCK_ARGS[@]}" -v "$DEMO_DIR:$DEMO_DIR" -w "$DEMO_DIR/work" -v /var/run/docker.sock:/var/run/docker.sock -e HOSTDIR="$DEMO_DIR" -e DEMO_GROUP=private-test -e DEMO_FROM_STEP=5 "$IMAGE:test" demo ) > "$CONFLICT_LOG" 2>&1 || true
    if grep -q 'CONFLICT' "$CONFLICT_LOG" && grep -q 'CHECKOUT_FRESH=1' "$CONFLICT_LOG"; then
      PASS=$((PASS+1)); echo "PASS assert:checkout-guard-conflict（他组检出被拒绝并提示 --fresh）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:checkout-guard-conflict（log: $CONFLICT_LOG）"; tail -5 "$CONFLICT_LOG" | sed 's/^/    ! /'; fi
    # F-106 P2：fresh 例外放行
    ( cd "$DEMO_DIR/work" && docker run --rm "${RUN_AS_ME[@]}" "${SOCK_ARGS[@]}" -v "$DEMO_DIR:$DEMO_DIR" -w "$DEMO_DIR/work" -v /var/run/docker.sock:/var/run/docker.sock -e HOSTDIR="$DEMO_DIR" -e DEMO_GROUP=private-test -e DEMO_FROM_STEP=5 -e CHECKOUT_FRESH=1 "$IMAGE:test" demo ) > "$WS/log-demo-fresh.txt" 2>&1 || true
    if grep -q 'FRESH_OVERRIDE' "$WS/log-demo-fresh.txt" && grep -q '【本地对象】' "$WS/log-demo-fresh.txt"; then
      PASS=$((PASS+1)); echo "PASS assert:checkout-guard-fresh（CHECKOUT_FRESH=1 例外放行）"
    else FAIL=$((FAIL+1)); echo "FAIL assert:checkout-guard-fresh（log: $WS/log-demo-fresh.txt）"; tail -5 "$WS/log-demo-fresh.txt" | sed 's/^/    ! /'; fi
    ;;
  *) echo "未知阶段 $p" >&2; FAIL=$((FAIL+1));;
esac
done
echo "== run-tests 汇总: PASS=$PASS FAIL=$FAIL =="
[ "$FAIL" -eq 0 ]
