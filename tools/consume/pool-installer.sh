#!/usr/bin/env bash
# pool-installer.sh — 镜像池独立安装器启动器（零仓库克隆；TSK-20261129-022 / B4）
# 依赖：bash + curl + python3（落位另需 git）；kit 解包统一走 kit_pull.py（registry HTTP API）。
# B4：本脚本降为启动器（bootstrap + 参数透传）；业务逻辑 plan→apply→verify 在 pool_orchestrator.py。
# 完整用法见 -h / --help（与 docs/GUIDE-restore-oneclick 命令示例一致）。
# B7-5：installer 与底层 pool_restore/pool_mirror 均已删除 --repo/--repos/--flat；
# 整组还原，落位固定 <mirror-root>/<owner>/<repo>.git（PLN-20261210-001 顶层布局）。
set -euo pipefail
# unbound 兜底（M25-01：外部可选变量统一默认值，禁裸引用）
JWE_KEY="${JWE_KEY:-}"
POOL_KEY_DIR="${POOL_KEY_DIR:-}"
KEY_DIR_ARG="${KEY_DIR_ARG:-}"
KEY_FILE_ARG="${KEY_FILE_ARG:-}"

# O2/C-2：镜像名与代理候选唯一来源 = pool_config（config.yaml 权威，env 覆写只在此处）。
# kit 脱离仓库运行时 pool_config.py 与脚本同目录（扁平），仓库内运行时在 tools/；两种布局都注入。
_SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
MIRROR_CANDIDATES=()
IMAGE=""
VERSION=""   # B4：必须在循环外初始化；旧版误置于循环内导致每行重置、version 读配置失效
while IFS=$'\t' read -r _k _v; do
  case "$_k" in
    IMAGE) IMAGE="$_v" ;;
    VERSION) VERSION="$_v" ;;
    PROXY) MIRROR_CANDIDATES+=("$_v") ;;
  esac
done < <(python3 - "$_SELF_DIR" 2>/dev/null <<'PY' || true
import sys
sys.path.insert(0, sys.argv[1])       # kit 扁平布局：pool_config.py 与 installer 同目录
sys.path.insert(0, "tools")           # 仓库内布局：tools/common/pool_config.py
try:
    from pool_config import IMAGE_REPO, proxy_candidates, installer_version
    print("IMAGE\t%s" % IMAGE_REPO)
    print("VERSION\t%s" % installer_version())
    for host, desc in proxy_candidates():
        print("PROXY\t%s:%s" % (host, desc))
except Exception:
    sys.exit(1)
PY
)
# pool_config 内置默认（无 config.yaml 亦返回），此处仅兜底 python 完全不可用的极端情形。
[ -n "$IMAGE" ] || IMAGE="ghcr.io/${POOL_OWNER:-zeek-zhao}/manifests"
[ -n "$VERSION" ] || VERSION="v1.3"
# M32：POOL_PROXIES 环境变量追加自定义代理（逗号分隔 host:描述 或仅 host）
if [ -n "${POOL_PROXIES:-}" ]; then
  while IFS= read -r _px; do
    [ -n "$_px" ] || continue
    case "$_px" in *:*) ;; *) _px="$_px:自定义代理" ;; esac
    MIRROR_CANDIDATES+=("$_px")
  done < <(echo "${POOL_PROXIES}" | tr ',' '\n')
fi
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 GROUP_ARG="" TOOLS_DIR="./pool-tools" CONFIG_ONLY=0
# PLN-20261210-001 后续：TOOLS_DIR 绝对化——REPO_URL=file://$TOOLS_DIR/repo-mirror.git 会写进
# repo-env.sh/checkout.sh 供新 shell 使用，相对路径换 cwd 即断（用户实测 file://./pool-tools 失败）
TOOLS_DIR="$(cd "$TOOLS_DIR" 2>/dev/null && pwd)" || TOOLS_DIR="$PWD/pool-tools"
PKG="kit"; CTD="ctd-decoder"; KIT_REF=""
JOBS=4   # B10-1/P0：pool_mirror 落位并发度（每仓独立工作子目录后默认 4 安全；--jobs 可调）
# B4：dry-run / plan-only 相关状态（计划阶段零下载）
DRY_RUN=0 PLAN_ONLY=0 SNAPSHOT_ARG=""
# B10/D-L1：落位根与 registry 代理彻底分离——LANDING_ROOT 默认 ./.repo-mirror（当前工作目录/项目根，
# 不是 kit 解包目录；--force/重拉 kit 不碰它）。MIRROR 仅为 registry 代理前缀（--registry-base 正名，--mirror 别名）。
LANDING_ROOT="./.repo-mirror"
LANDING_ROOT_EXPLICIT=0
# B10/D-L1：落位根标记文件（绝对路径+创建时间），后续运行校验一致，防止半套 mirror。
LANDING_MARK=".landing-root"

# B12/P0-1：统一失败出口——任何阻断都走这里，保证"原因 + 原始日志 + 固定退出码"。
# 退出码语义：0 成功 / 2 参数错 / 5 依赖镜像缺失 / 6 缺私钥 / 7 落位校验失败 / 8 清单仓提交失败 / 1 其它。
# 用法：fail <rc> <一句话原因> [补充行...]
fail() {
  local rc="$1"; shift
  printf '\n' >&2
  printf '✗ 失败（rc=%s）：%s\n' "$rc" "$1" >&2; shift
  local _l
  for _l in "$@"; do printf '  %s\n' "$_l" >&2; done
  printf '  原始日志目录：%s（.precheck.err / .pubtags.err）+%s/.orch.err\n' "$TOOLS_DIR" "$MIRROR_ROOT_ABS" >&2
  exit "$rc"
}

# B4.6：-h/--help 用法——与 docs/GUIDE-restore-oneclick 命令示例逐字一致。
usage() {
  cat <<EOF
pool-installer $VERSION — 镜像池一键还原启动器（零仓库克隆）

用法:
  bash pool-installer.sh [选项]

选项:
  -h, --help              显示本帮助并退出
  --version               显示版本号并退出（版本来自 config.yaml）
  --list-only             仅列出可还原的组，不做下载/还原
  --dry-run               计划阶段：输出组数/仓数/所需镜像与体积/是否需私钥/落位目录（零下载）
  --plan-only             同 --dry-run，输出 JSON 计划
  --group <g[,g...]>      选择组（多组逗号分隔或空格；非交互模式必填）
  --snapshot <file>       指定本地快照 JSON（默认用 kit 内 manifests-excel-snapshot.json）
  --key <file>            JWE 私钥文件完整路径（jwe.key / key.txt / 任意 PEM 私钥；推荐）
  --key-dir <dir>         （兼容旧参数）JWE 私钥所在目录（含 jwe.key 或 key.txt）
  --jobs <n>              落位并发度（默认 4；每仓独立临时子目录，并发安全）
  --landing-root <dir>    裸仓落位根目录（默认 ./.repo-mirror，落在项目根；须在 kit 解包目录之外）
  --registry-base <prefix> 镜像代理前缀（registry API 前缀；--mirror 为其兼容别名）
  --mirror <prefix>       --registry-base 的兼容别名（registry 代理前缀，非落位目录）
  --date <YYYYMMDD>       池镜像日期 tag
  --kit-ref <ref>         指定 kit 镜像引用（默认 :kit）
  --yes                   非交互模式（需配合 --group）
  --configure-only        仅生成 pool-restore.env 配置（选组+落位参数，零下载退出）；随后 restore-run.sh 执行
  --force                 强制重取工具包

示例:
  bash pool-installer.sh --configure-only --group tools   # 阶段一：只写配置不还原
  bash pool-tools/restore-run.sh .repo-mirror/pool-restore.env  # 阶段二：按配置批量还原
  bash pool-installer.sh --dry-run --group tools,vue
  bash pool-installer.sh --group tools --yes
  bash pool-installer.sh --list-only
  bash pool-installer.sh --key ~/.secrets/jwe.key --force

stdin EOF 友好：无交互输入（如管道/CI 未给 --group）时打印本用法并退出 0。
EOF
}

while [ $# -gt 0 ]; do case "$1" in
  -h|--help) usage; exit 0;;
  --list-only) LIST_ONLY=1;;
  --dry-run) DRY_RUN=1; PLAN_ONLY=1;;
  --plan-only) PLAN_ONLY=1;;
  --snapshot) SNAPSHOT_ARG="$2"; shift;;
  --group) GROUP_ARG="$2"; shift;;
  --registry-base|--mirror) MIRROR="$2"; shift;; --date) DATE_TAG="$2"; shift;; --yes) ASSUME_YES=1;;
  --jobs) JOBS="$2"; shift;;
  --landing-root) LANDING_ROOT="$2"; LANDING_ROOT_EXPLICIT=1; shift;;
  --force) FORCE=1;; --key-dir) KEY_DIR_ARG="$2"; shift;; --key) KEY_FILE_ARG="$2"; shift;; --kit-ref) KIT_REF="$2"; shift;; --version) echo "pool-installer $VERSION"; exit 0;;
  --configure-only) CONFIG_ONLY=1;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done

# B4.3：stdin EOF 友好——非 TTY 且未进入任何非交互模式（--yes/--group/--list-only/dry-run）时，
# 打印用法并 exit 0；绝不再落到逐组 key 弹窗制造“密钥路径无效”假提示。
if [ ! -t 0 ] && [ "$ASSUME_YES" = 0 ] && [ "$LIST_ONLY" = 0 ] && [ "$PLAN_ONLY" = 0 ] && [ -z "$GROUP_ARG" ] && [ "$CONFIG_ONLY" = 0 ]; then
  usage
  exit 0
fi

# ---- TSK-20261210-010：两阶段「先配置、后执行」——write_restore_env 复用（配置期+落位成功后同源）----
write_restore_env() {  # $1=env 输出绝对路径；依赖 GROUP_CSV/MIRROR_ROOT_ABS/DATE_TAG/JOBS/GHCR_BASE/_KEYF
  cat > "$1" <<ENVEOF
# pool-restore.env — 由 pool-installer.sh 自动生成（$(date -u +%Y-%m-%dT%H:%M:%SZ)）
# 用法: bash pool-tools/restore-run.sh $1
# 批量还原：把 POOL_GROUPS 改成逗号分隔的桶名（留空=快照全部活跃桶语义不支持，须显式列出）
POOL_GROUPS="$GROUP_CSV"
POOL_TAG="${DATE_TAG:-}"            # 留空=稳定 tag（=最新）；可填分钟 tag（<桶>-<YYYYMMDD-HHMM>）做时间点还原
POOL_LANDING="$MIRROR_ROOT_ABS"
POOL_KEY_DIR="${_KEYF%/*}"          # JWE 私钥所在目录（jwe.key）；全公开仓可留空
POOL_GHCR_BASE="${GHCR_BASE:-}"     # 留空=自动探测直连/代理；镜像站代理填 https://<host>（须代理 ghcr 包 API）
POOL_JOBS="$JOBS"
ENVEOF
}

# B14/P0-1（决定性根因）：执行代码来源反转——仓库内 tools/consume/* 优先，kit 仅 bootstrap 兜底。
# 旧版 installer 用 $TOOLS_DIR（kit 解包目录）里的旧副本执行 plan/ManifestRepo，导致"仓库代码改对了、
# 实际跑的还是旧的没 commit 的清单仓"。判定口径：installer 自身目录 _SELF_DIR 若是仓库 tools/consume
# （含编排器+清单仓脚本）即用仓库代码；否则向上找仓库根；都不命中才用 kit 目录（离线消费者场景）。
# 启动时打印来源 + git sha，一眼可见本次到底执行了谁的代码。
_pick_code_dir() {
  if [ -f "$_SELF_DIR/pool_orchestrator.py" ] && [ -f "$_SELF_DIR/pool_manifest_repo.py" ]; then
    printf '%s' "$_SELF_DIR"; return 0
  fi
  local _d="$_SELF_DIR" _i=0
  while [ "$_i" -lt 5 ]; do
    if [ -d "$_d/.git" ] && [ -f "$_d/tools/consume/pool_orchestrator.py" ]; then
      printf '%s' "$_d/tools/consume"; return 0
    fi
    _d="$(cd "$_d/.." 2>/dev/null && pwd)" || break
    [ "$_d" = "/" ] && break
    _i=$((_i+1))
  done
  printf '%s' "$TOOLS_DIR"   # 离线消费者：只有 kit 解包目录，无仓库
}
CODE_DIR="$(_pick_code_dir)"
_CODE_SHA="$(git -C "$CODE_DIR" rev-parse --short HEAD 2>/dev/null || printf 'no-git(kit)')"
echo "执行代码来源: $CODE_DIR（git $_CODE_SHA）"
# B14/P0-1：python -c 裸名 import 的搜索路径——仓库代码链在前，kit 扁平目录兜底（离线消费者）。
_PYPATH="$CODE_DIR"
for _pd in "$CODE_DIR/../common" "$CODE_DIR/../consume" "$CODE_DIR/../generate" \
           "$CODE_DIR/../build" "$CODE_DIR/../sync" "$TOOLS_DIR"; do
  [ -d "$_pd" ] && _PYPATH="$_PYPATH:$_pd"
done

# B4.2：计划阶段零下载——--dry-run/--plan-only 直接调 pool_orchestrator plan 后退出。
# 不拉 kit、不联网、不下载；同时输出组数/仓数/所需镜像与体积/是否需私钥/落位目录。
# --list-only/--dry-run 不受“非交互必须 --group”校验拦截（B4.4）。
if [ "$PLAN_ONLY" = 1 ]; then
  _orch=""; _snap=""
  # B14/P0-1：仓库代码优先（CODE_DIR），kit 目录兜底；不再让陈旧 kit 副本抢先命中。
  for _candidate in "$CODE_DIR/pool_orchestrator.py" "$_SELF_DIR/pool_orchestrator.py" "$TOOLS_DIR/pool_orchestrator.py" "tools/consume/pool_orchestrator.py"; do
    [ -f "$_candidate" ] && { _orch="$_candidate"; break; }
  done
  [ -n "$SNAPSHOT_ARG" ] && [ -f "$SNAPSHOT_ARG" ] && _snap="$SNAPSHOT_ARG"
  [ -z "$_snap" ] && [ -f "$TOOLS_DIR/manifests-excel-snapshot.json" ] && _snap="$TOOLS_DIR/manifests-excel-snapshot.json"
  [ -z "$_snap" ] && [ -f "$_SELF_DIR/../../config/data/manifests-excel-snapshot.json" ] && _snap="$_SELF_DIR/../../config/data/manifests-excel-snapshot.json"
  if [ -z "$_orch" ] || [ -z "$_snap" ]; then
    echo "错误：--dry-run 需要 pool_orchestrator.py 与快照 JSON（可用 --snapshot 指定）" >&2
    exit 1
  fi
  _groups="$GROUP_ARG"   # orchestrator 按逗号拆分组名，保持原样
  if [ "$DRY_RUN" = 1 ]; then
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$LANDING_ROOT" --text
  else
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$LANDING_ROOT"
  fi
  exit 0
fi

# B4.3：所有交互 read 统一走本 helper——stdin EOF（pty/CI 未输入）时打印用法并 exit 0。
ask() {  # $1=提示语  $2=变量名 → 成功回填变量；EOF → usage + exit 0
  # TSK-20261210-010（用户实测反馈①）：stdin 被包装（管道/重定向）时 read 不等待，直接
  # EOF 或读到残留数据 → “没按回车就继续了”。不再一刀切 rc=2：
  # F-93（用户实测反馈②「还是没能和我交互」）：stdin 非终端但进程仍有控制终端（IDE 内嵌
  # 终端里 echo x | bash installer 这类包装）时回退 /dev/tty 继续真实交互；
  # 完全无控制终端（CI/无人值守）才显式报错退出（rc=2），绝不静默继续。
  if [ -t 0 ]; then
    if ! read -rp "$1" "$2"; then
      echo >&2
      usage
      exit 0
    fi
  elif exec 3<>/dev/tty 2>/dev/null; then
    # F-93：控制终端兜底。注意不能用 [ -r /dev/tty ] 探测——无控制终端时权限检查
    # 仍通过但 open 返回 ENXIO，read 直接 EOF 误入「友好退出」分支；必须真打开验证。
    # bash 在 stdin 非终端时会抑制 read -p 的提示输出，故提示语手动写 stderr 保证可见。
    printf '%s' "$1" >&2
    local _ask_ok=1
    if ! read -r "$2" <&3; then _ask_ok=0; fi
    exec 3<&- 3>&-
    if [ "$_ask_ok" = 0 ]; then
      echo >&2
      usage
      exit 0
    fi
  else
    echo "错误: 本步骤需要交互终端输入（检测到 stdin 不是终端且无控制终端 /dev/tty——请在真实终端中直接运行脚本；" >&2
    echo "      非交互批量请用: pool-installer.sh --group <桶[,桶...]> --yes --key <file>（或 --key-dir <目录>）或 restore-run.sh）" >&2
    exit 2
  fi
}

echo "== [1/5] 环境自检 =="
# kit 解包统一走 kit_pull.py（registry HTTP API），curl/python3 必需。
# git 仅落位裸仓需要，缺时提示但不阻断早期流程。
for c in curl python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（必需）"; exit 1; }
done
command -v git >/dev/null || echo "警告: 未找到 git（仅本地 mirror 落位需要，可稍后安装）"
echo "OK: curl/python3（kit 解包走 registry API）"
# N3（用户裁定）：私有仓拉取/更新/回推统一 gh token（env 注入，不落盘、不碰全局 gitconfig、无 ssh key）。
# repo sync 的子进程 git 读 GIT_CONFIG_* 环境即可完成 github.com 的凭据替换；
# ghcr 拉取链另有 GH_PAT 兜底（pool_restore），此处一并打通：GH_TOKEN 未设时提示。
if [ -n "${GH_TOKEN:-}" ]; then
  export GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 GIT_CONFIG_KEY_1 GIT_CONFIG_VALUE_1
  GIT_CONFIG_COUNT=2
  GIT_CONFIG_KEY_0="url.https://x-access-token:${GH_TOKEN}@github.com/.insteadOf"
  GIT_CONFIG_VALUE_0="https://github.com/"
  GIT_CONFIG_KEY_1="url.https://x-access-token:${GH_TOKEN}@github.com/.insteadOf"
  GIT_CONFIG_VALUE_1="git@github.com:"
  echo "OK: gh token 已注入（env GIT_CONFIG，私有仓 github.com 拉取/回推免 ssh）"
elif [ "${NEED_KEY:-0}" != "1" ]; then
  echo "提示: 未设 GH_TOKEN——私有仓 repo sync 将失败；export GH_TOKEN=<PAT> 后重跑"
fi
# N1（用户裁定）：kit 内置 git-repo bundle → 本地 mirror → REPO_URL 指本地，
# repo init 的 "Downloading Repo source from 清华镜像" 变为本地拉取（零外网）。
REPO_LAUNCH_MIRROR="$TOOLS_DIR/repo-mirror.git"
if [ -f "$TOOLS_DIR/git-repo.bundle" ]; then
  if [ ! -d "$REPO_LAUNCH_MIRROR" ]; then
    if git clone -q --mirror "$TOOLS_DIR/git-repo.bundle" "$REPO_LAUNCH_MIRROR" 2>/dev/null; then
      echo "OK: repo 启动器本地 mirror 就绪（file://$REPO_LAUNCH_MIRROR，来自 kit 内 git-repo.bundle）"
    else
      echo "警告: git-repo.bundle 展开失败，repo init 将回落外网源" >&2
    fi
  else
    echo "OK: repo 启动器本地 mirror 已存在（复用）"
  fi
  [ -d "$REPO_LAUNCH_MIRROR" ] && export REPO_URL="file://$REPO_LAUNCH_MIRROR"
fi
# B13/P0-4：repo 前置墙——repo init 第一步要拉 git-repo 源码，墙外环境报
# "double check your --repo-rev setting"，用户常误以为是 manifest 问题。这里提前自检并给可直接复制的两行命令。
if command -v repo >/dev/null 2>&1; then
  echo "OK: repo（$(repo --version 2>/dev/null | head -1)）${REPO_URL:+（源=本地 mirror）}"
elif [ -n "${REPO_URL:-}" ]; then
  echo "提示: 未找到 repo 命令。本地 mirror 已就绪，安装启动器一行即可（零外网）：" >&2
  echo "  REPO_URL=$REPO_URL bash -c 'mkdir -p ~/bin && curl -sL https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo && chmod +x ~/bin/repo && export PATH=\$HOME/bin:\$PATH'" >&2
  echo "  （repo 脚本本体仍取自 googleapis；其引用的 git-repo 源码将走上面本地 mirror。）" >&2
else
  echo "提示: 未找到 repo（② 检出需要）。国内请按以下两行安装/配置，再重跑本安装器：" >&2
  echo '  1) curl -sL https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo && chmod +x ~/bin/repo' >&2
  echo '  2) export PATH=$HOME/bin:$PATH REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo' >&2
  echo "  （repo 源码源实测 502 时用清华镜像；gitee 镜像需鉴权不可用。不影响 ① 之前的落位流程。）" >&2
fi

# 密钥环节（M27 目录化：只读引用用户给的目录，不复制不移动）
# K-3：探测函数保留在此，但“是否询问 JWE 私钥”后移到选组之后——仅当还原范围含加密仓时才问。
key_dir_probe() {  # $1=目录或密钥文件路径（Windows 反斜杠自动归一）→ 命中则 echo 密钥所在目录
  local p="${1//\\//}"
  [ -n "$p" ] || return 1
  if [ -f "$p" ]; then
    case "$(basename "$p")" in jwe.key|key.txt) dirname "$p"; return 0;; *) echo "$p"; return 0;; esac  # --key FILE：任意 PEM 私钥文件全路径
  fi
  { [ -f "$p/jwe.key" ] || [ -f "$p/key.txt" ]; } && { echo "$p"; return 0; }
  return 1
}

# N6（用户裁定，可选功能）：私钥↔公钥匹配前置校验。
# jwe.pub 不进 kit——它内置于加密桶的 -meta 镜像层（管理员亦可离线分发）。
# 本地已有 jwe.pub（如从 meta 导出）则比对指纹；没有则打印导出方法后跳过（可选语义）。
# 依赖 openssl；私钥为 PKCS8。
check_key_pair() {  # $1=私钥所在目录 → 0 匹配/跳过，非 0 不匹配
  local keydir="$1"
  local pub="$keydir/jwe.pub"
  local priv=""
  [ -f "$keydir/jwe.key" ] && priv="$keydir/jwe.key"
  [ -z "$priv" ] && [ -f "$keydir/key.txt" ] && priv="$keydir/key.txt"
  [ -z "$priv" ] && [ -f "$keydir" ] && priv="$keydir"   # --key FILE：直接给私钥文件
  [ -n "$priv" ] || { echo "KEYPAIR_SKIP: 未找到私钥文件"; return 0; }
  if [ ! -f "$pub" ]; then
    echo "KEYPAIR_SKIP: 本地无 jwe.pub（公钥在加密桶 <桶>-meta 镜像层内，文件名 jwe.pub）"
    echo "  导出方法: python3 $TOOLS_DIR/pool_restore.py --list --meta <桶>-meta（人工从 meta 层取 jwe.pub）或向管理员索取后放入 $keydir/jwe.pub；跳过前置校验，还原时试解兜底"
    return 0
  fi
  command -v openssl >/dev/null || { echo "KEYPAIR_SKIP: 无 openssl，跳过校验"; return 0; }
  local a b
  a=$(openssl pkey -in "$priv" -pubout -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)
  b=$(openssl pkey -pubin -in "$pub" -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)
  [ -n "$b" ] || { echo "KEYPAIR_SKIP: jwe.pub 无法解析（格式异常），跳过前置校验"; return 0; }
  if [ -z "$a" ]; then echo "KEYPAIR_FAIL: 私钥无法解析（非 PKCS8？）" >&2; return 2; fi
  if [ "$a" = "$b" ]; then echo "KEYPAIR_OK: 私钥/公钥指纹匹配（${a:0:12}…），继续拉取 image"; return 0; fi
  echo "KEYPAIR_FAIL: 私钥与 jwe.pub 不匹配（priv ${a:0:12}… vs pub ${b:0:12}…）——中止，不拉取 image" >&2
  return 2
}
KEY_FOUND=""
# K-3/K-5：key 询问后移到选组之后——仅还原范围含加密仓时才问，交互模式必问完整路径（空输入重问）。
# JWE 私钥（还原 ghcr 加密层）与 GitHub PAT（拉取私有包/克隆 manifest/回推）是两类不同凭证，分层处理。
# --key/--key-dir 给了就先探测（不询问）；交互询问推迟到 [5/5] 选组完成且确有加密仓时。
if [ -n "$KEY_FILE_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_FILE_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key 指定的私钥文件不存在: $KEY_FILE_ARG"; exit 1; }
  if ! check_key_pair "$KEY_FOUND"; then
    exit 2
  fi
elif [ -n "$KEY_DIR_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_DIR_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key-dir 指定路径未找到 jwe.key / key.txt"; exit 1; }
  # N6：可选前置校验——本地有 jwe.pub 即比对，不匹配直接中止（在拉 image 之前）
  if ! check_key_pair "$KEY_FOUND"; then
    exit 2
  fi
fi

echo "== [2/5] 镜像源（自动探测直连，失败才列代理；无需输入任何 URL）=="
probe() { local c; c=$(curl -sm 8 -o /dev/null -w "%{http_code}" "${1:-https://ghcr.io}/v2/" 2>/dev/null); [ "$c" = 200 ] || [ "$c" = 401 ]; }
# K-3：非交互模式必须给 --group；--key-dir 可选（全 public 组无需 JWE 私钥，缺 key 只跳过加密仓）。
# B4.4：--list-only 不被组校验拦截——它只需列组，无需 --group。
if [ "$ASSUME_YES" = 1 ] && [ "$LIST_ONLY" = 0 ] && [ -z "$GROUP_ARG" ]; then
  echo "非交互模式需要 --group（--key-dir 可选，全公开仓无需密钥）" >&2; exit 1
fi

pick=""
if [ -n "$MIRROR" ]; then
  # v2-D：显式指定的镜像源必须先探测可用（真实 token/manifest 链路），不可用即明确报错
  # ——曾实证 docker.1ms.run 等站不代理 ghcr 包 API，盲用会以 rc=5「镜像缺失」误导排查。
  if probe "$MIRROR"; then
    echo "已用 --registry-base/--mirror 指定镜像源: $MIRROR（探测可用）"
  else
    echo "错误: 指定的镜像源 $MIRROR 探测不可用（/v2/ 无 200/401）——该站可能不代理 ghcr 包 API" >&2
    echo "处置: 改用 POOL_GHCR_BASE 留空（自动探测直连/代理），或换 ghcr 可用代理（如 ghcr.nju.edu.cn）" >&2
    exit 5
  fi
elif probe ""; then
  echo "探测: ghcr.io 直连可用 —— 自动选择直连（无需输入任何 URL）"
  pick=0
else
  echo "探测: ghcr.io 直连不可用"
  echo "提示: 国内镜像代理的 token 端点常返回 502（如 ghcr.nju.edu.cn），不要据此判定 ghcr 故障；优先直连 ghcr.io（实测 200/0.5s）"
  if [ "${#MIRROR_CANDIDATES[@]}" -eq 0 ]; then
    echo "未配置任何代理（POOL_PROXIES 为空）——继续尝试直连，失败会在工具包阶段报错"
    pick=0
  elif [ "$ASSUME_YES" = 1 ] || [ "$LIST_ONLY" = 1 ]; then
    echo "非交互模式：直连 ghcr.io 失败且无可选代理，仍尝试直连"
    pick=0
  else
    echo "自动探测失败，可选代理（输入编号；回车=仍尝试直连）："
    i=1; for c in "${MIRROR_CANDIDATES[@]}"; do echo "  $i) 镜像代理 ${c%%:*}  ${c#*:}（registry API 前缀）"; i=$((i+1)); done
    while :; do
      ask "选择代理编号（回车=直连）: " pick
      case "$pick" in "") pick=0; break ;; *[!0-9]*) echo "无效编号「$pick」，请重新输入"; continue ;; esac
      [ "$pick" -le "${#MIRROR_CANDIDATES[@]}" ] || { echo "编号超范围，请重新输入"; continue; }
      break
    done
  fi
fi
if [ "$pick" = 0 ]; then
  # v2-D：直连模式下清掉残留 MIRROR（此前 --mirror ghcr.io 会被误当代理前缀续传）
  MIRROR=""
  echo "当前模式: 直连 ghcr.io"
else
  MIRROR="${MIRROR_CANDIDATES[$((pick-1))]%%:*}"
  echo "当前镜像源: $MIRROR（registry API 经 GHCR_BASE 走代理）"
fi
# kit 与还原链统一走 registry API；GHCR_BASE 为唯一代理注入点。
# 选择代理时设 GHCR_BASE=https://<mirror>（直连为默认，可选代理走镜像站）。
export GHCR_BASE="${GHCR_BASE:-https://ghcr.io}"
if [ -n "$MIRROR" ] && [ "${GHCR_BASE}" = "https://ghcr.io" ]; then
  export GHCR_BASE="https://$MIRROR"
fi
# kit 镜像短名（O2：从 pool_config.IMAGE_REPO 派生，不再写死 owner/host）
PULL_REF="$IMAGE"

echo "== [3/5] 工具包（比对远程 :kit digest，旧则自动重取）=="
# kit 默认拉固定 tag :kit（CI sync 最新稳定版）；--date 仅作用于池镜像 tag（M31：默认最新功能）
IMG_REF="${KIT_REF:-${PULL_REF}:kit}"
# 完整性校验（M26-01：关键文件缺失自动降级强制重取；M26-02：复用时 checksums 仅警告）
# C-1/B9-4：kit 打包清单唯一权威源 = config.yaml(kit.files)。
# B9-4/P1：删除此处硬编码 KIT_FILES 回退枚举（与 config.yaml 双源）。kit 脱离仓库且无 config 时，
# 用 kit 自带 README.txt 为最小依据（README 为构建期生成，列有全部文件），不再手写枚举。
_kit_from_yaml=$(python3 - 2>/dev/null <<'PY' || true
import sys
sys.path.insert(0, "tools")
try:
    from pool_config import kit_files
    print(" ".join(kit_files()))
except Exception:
    sys.exit(1)
PY
)
if [ -n "$_kit_from_yaml" ]; then
  KIT_FILES="$_kit_from_yaml"
else
  KIT_FILES="README.txt checksums.txt"   # kit 内无 config：只用构建期 README + checksums 自描述
fi
kit_ok() { for f in $KIT_FILES; do [ -f "$TOOLS_DIR/$f" ] || return 1; done; return 0; }
if [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then
  if ! kit_ok; then
    echo "检测到 $TOOLS_DIR 不完整（缺关键文件，可能为密钥放置目录或旧版布局）——自动降级为强制重取"
    FORCE=1
  else
    # B9-4/P0-8：复用前比对远程 :kit digest 与本地 .kit-digest，不一致自动重取。
    # 远程取不到（离线/代理故障）时仅告警不强制，保证离线仍可用；缺 .kit-digest 的旧缓存保守重取。
    _remote_kit_digest=""
    if [ -f "$TOOLS_DIR/kit_pull.py" ]; then
      _remote_kit_digest=$(timeout 12 python3 "$TOOLS_DIR/kit_pull.py" --digest "$IMG_REF" 2>/dev/null || true)
    fi
    _local_kit_digest=""
    [ -f "$TOOLS_DIR/.kit-digest" ] && _local_kit_digest="$(cat "$TOOLS_DIR/.kit-digest" 2>/dev/null || true)"
    if [ -n "$_remote_kit_digest" ]; then
      if [ "$_local_kit_digest" != "$_remote_kit_digest" ]; then
        # B14/P1-5：${_local_kit_digest:0:12:-无} 是非法 bash（子串与 :- 默认值不可叠加），每次运行刷红字。
        _local_short="无"; [ -n "$_local_kit_digest" ] && _local_short="${_local_kit_digest:0:12}"
        echo "缓存版本过旧，已更新到 ${_remote_kit_digest:0:12}（本地 $_local_short / 远程 ${_remote_kit_digest:0:12}）"
        FORCE=1
      fi
    elif [ -z "$_local_kit_digest" ]; then
      echo "警告: 无法获取远程 kit digest 且本地无 .kit-digest，缓存版本未知（可 --force 重取）"
    fi
  fi
  if [ "$FORCE" = 0 ] && ! (cd "$TOOLS_DIR" && sha256sum -c checksums.txt >/dev/null 2>&1); then
    echo "警告: 复用目录 checksums 校验未通过（跨机拷贝差异请忽略）；如异常可用 --force 重取"
  fi
fi
# D1/T1：消费侧唯一 kit 解包实现 = kit_pull.py（registry API 流式解包，config.yaml kit.files 收录）。
# 首次 bootstrap 鸡生蛋：kit_pull.py 尚未解出，需先经 registry API 抽出「启动闭包」；
# P0：kit_pull 顶层 import pool_config + pool_restore（pool_restore 再 import pool_config）。
# 故启动闭包 = kit_pull.py + pool_config.py + pool_restore.py（三者缺一仍 ModuleNotFoundError）。
# 引导函数 kit_bootstrap() 只抽这 3 个最小依赖文件，不含任何全量解包/遍历逻辑——全量解包统一由 kit_pull.py 承担。
# kit 镜像 = FROM scratch + COPY ... /kit/（单层，层内路径 kit/<file>）。
kit_bootstrap() {  # $1=image_ref  $2=dest → 0 成功（仅取启动闭包 3 文件）
  python3 - "$1" "$2" <<'PY' || return 1
import io, json, os, sys, tarfile, time, urllib.request, urllib.error
ref, dest = sys.argv[1], sys.argv[2]
base = os.environ.get("GHCR_BASE", "https://ghcr.io")
BOOT = {"kit_pull.py", "pool_config.py", "pool_restore.py"}  # P0：kit_pull 顶层 import 闭包
# repo_path 去掉 registry host 前缀（与 kit_pull.py / pool_restore 同口径）
repo = ref.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[-1]
tag = ref.rsplit(":", 1)[1]
accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
def fetch(url, tok=None, retries=10, timeout=15):
    # B12：国内链路 502/超时抖动——短超时 + 多次快速重试（退避上限 4s），
    # 更适合"偶发窗口"型抖动：长超时会把一次尝试拖死，快速失败重试反而能撞上可用窗口。
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"Accept": accept})
            if tok: req.add_header("Authorization", "Bearer " + tok)
            with urllib.request.urlopen(req, timeout=timeout) as r: return json.load(r)
        except Exception as e:
            last = e
            if i < retries - 1:
                time.sleep(min(2 ** i, 4))
    raise RuntimeError("bootstrap fetch 失败（重试 %d 次）：%s %s" % (retries, url, last))
tok = fetch(base + "/token?service=ghcr.io&scope=repository:%s:pull" % repo)["token"]
man = fetch(base + "/v2/%s/manifests/%s" % (repo, tag), tok)
if "manifests" in man:
    cand = [m for m in man["manifests"] if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
    if len(cand) != 1: raise SystemExit("kit index 无法唯一定位平台层")
    man = fetch(base + "/v2/%s/manifests/%s" % (repo, cand[0]["digest"]), tok)
def fetch_blob(url, retries=10, timeout=40):
    """B12：blob 下载同样带短超时+快速重试——国内链路对大 blob 的 502 更频繁。
    B13/P0：实测 ghcr 对「不带 Accept 头」的 GET 会走 CDN 慢路径稳定读超时（带 Accept 200/0.5s），
    故 blob 下载也带 Accept（application/octet-stream），与 token/manifest 请求口径一致。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + tok,
                "Accept": "application/octet-stream",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            if i < retries - 1:
                time.sleep(min(2 ** i, 4))
    raise RuntimeError("bootstrap blob 下载失败（重试 %d 次）：%s %s" % (retries, url, last))

got = set()
for layer in man.get("layers", []):
    raw = fetch_blob(base + "/v2/%s/blobs/%s" % (repo, layer["digest"]))
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for m in tf.getmembers():
            name = m.name.rstrip("/").rsplit("/", 1)[-1]
            if name not in BOOT or name in got: continue
            f = tf.extractfile(m)
            if f is None: continue
            os.makedirs(dest, exist_ok=True)
            with open(os.path.join(dest, name), "wb") as out: out.write(f.read())
            got.add(name)
    if got == BOOT: break
missing = BOOT - got
if missing:
    raise SystemExit("bootstrap 启动闭包不全，缺: %s" % ", ".join(sorted(missing)))
print("bootstrap: 启动闭包已就位(%s)" % ", ".join(sorted(got)))
PY
}

# B9-1/P0-3：--force 重拉 kit 会清理/覆盖 $TOOLS_DIR；若其中残留 mirror/（历史落位数据），
# 且用户未显式给出 --landing-root，则禁止静默删除——要求把落位根指向 kit 目录之外。
if [ "$FORCE" = 1 ] && [ -d "$TOOLS_DIR/mirror" ]; then
  if [ "$LANDING_ROOT_EXPLICIT" = 0 ]; then
    echo "错误：$TOOLS_DIR/mirror 中存在已落位的 mirror 数据，--force 重拉 kit 会将其删除。" >&2
    echo "请用 --landing-root <dir> 指定一个位于 kit 解包目录（$TOOLS_DIR）之外的落位目录后重试。" >&2
    exit 1
  fi
fi
# 落位根不得位于 kit 解包目录内（B9-1/P0-3：解包/重拉不得触碰已落位裸仓）。
case "$(cd "$TOOLS_DIR" 2>/dev/null && pwd || echo "$TOOLS_DIR")" in
  "$LANDING_ROOT"|"$LANDING_ROOT"/*)
    echo "错误：--landing-root 不得位于 kit 解包目录内（$TOOLS_DIR）。" >&2
    exit 1 ;;
esac
# B10-5/P1：落位根内已有仓时，--force 严禁暴力清空——提示数据保留/迁移，绝不 rm -rf。
if [ "$FORCE" = 1 ] && [ -d "$LANDING_ROOT/" ]; then
  _landed_cnt=$(find "$LANDING_ROOT/" -name HEAD -type f 2>/dev/null | wc -l)
  if [ "${_landed_cnt:-0}" -gt 0 ]; then
    echo "提示：落位根 $LANDING_ROOT 已存在 $_landed_cnt 个裸仓；--force 仅重拉工具包，不会删除已落位数据。"
    echo "       如需迁移到新目录请用 --landing-root <dir>（PoolState 命中会跳过未变仓）。"
  fi
fi

if [ "$FORCE" = 1 ] || [ ! -d "$TOOLS_DIR" ]; then
  mkdir -p "$TOOLS_DIR"
  # B12：bootstrap 成功一次后单独重试 kit_pull——国内链路抖动下，token 窗口稍纵即逝，
  # 重做 bootstrap 浪费已成功的窗口；--yes 模式也重试 N 次而非首次失败即退出。
  _boot_ok=0
  while :; do
    # T1：bootstrap 只取 kit_pull.py（最小引导），全量解包统一走 kit_pull.py（流式 + 单一实现）
    if kit_bootstrap "$IMG_REF" "$TOOLS_DIR"; then _boot_ok=1; break; fi
    [ "$ASSUME_YES" = 1 ] && { echo "--yes: 工具包 bootstrap 失败即退出"; exit 1; }
    ask "工具包 bootstrap 失败，重试(r) 或 退出(q): " _a
    case "$_a" in r|R) continue ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
  done
  [ "$_boot_ok" = 1 ] || fail 1 "工具包 bootstrap 未成功"
  _pull_ok=0
  for _pull_try in 1 2 3 4 5; do
    if python3 "$TOOLS_DIR/kit_pull.py" "$IMG_REF" "$TOOLS_DIR"; then _pull_ok=1; break; fi
    echo "工具包解包失败（第 $_pull_try 次），${_pull_try}/5 ..."
    [ "$_pull_try" -lt 5 ] && sleep $((_pull_try * 2))
  done
  if [ "$_pull_ok" -ne 1 ]; then
    [ "$ASSUME_YES" = 1 ] && fail 1 "工具包解包失败（重试 5 次），--yes 模式退出"
    while :; do
      ask "工具包解包失败，重试(r) 或 退出(q): " _a
      case "$_a" in r|R) python3 "$TOOLS_DIR/kit_pull.py" "$IMG_REF" "$TOOLS_DIR" && break ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
    done
  fi
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt) || echo "警告: checksums 校验未通过（跨机差异请忽略）"
  [ -f "$TOOLS_DIR/ctd-decoder" ] && chmod +x "$TOOLS_DIR/ctd-decoder" 2>/dev/null || true
  [ -f "$TOOLS_DIR/pool-installer.sh" ] && chmod +x "$TOOLS_DIR/pool-installer.sh" 2>/dev/null || true
  # B9-4/P0-8：解包成功后写 .kit-digest（远程 kit 层 digest 的 sha256）与 .kit-version，供下次复用比对。
  _new_kit_digest=$(python3 "$TOOLS_DIR/kit_pull.py" --digest "$IMG_REF" 2>/dev/null || true)
  if [ -n "$_new_kit_digest" ]; then
    printf '%s\n' "$_new_kit_digest" > "$TOOLS_DIR/.kit-digest"
    printf 'version=%s ref=%s\n' "$VERSION" "$IMG_REF" > "$TOOLS_DIR/.kit-version"
  fi
  echo "更新 $TOOLS_DIR（:kit digest 变了或首次拉取，已重取）"
  # 密钥保留提示（M26-03：解包为合并拷贝，用户放置的 key 不受影响）
  if [ -f "$TOOLS_DIR/key.txt" ] || [ -f "$TOOLS_DIR/jwe.key" ]; then
    echo "密钥保留: $TOOLS_DIR 中的 key.txt / jwe.key 未被覆盖——加密仓可还原"
  fi
else
  # B13/P1-3：两态文案——复用时明确「digest 一致」，不再自相矛盾说「--force 重取」。
  echo "复用 $TOOLS_DIR（digest 与 :kit 一致）"
fi

echo "== [4/5] 选组（唯一需要人工的一步；快照派生，--group 非交互直选）=="
# O5：复用目录可能残留上次运行的陈旧缓存清单——每次启动先清理，杜绝 stale 读取
rm -f "$TOOLS_DIR"/.groups.txt "$TOOLS_DIR"/.groups.err "$TOOLS_DIR"/.list-*.txt \
      "$TOOLS_DIR"/.list-owner-*.txt 2>/dev/null || true
# B7-2：菜单组来源 = 快照组全集（Excel/快照唯一人工源），不再以 registry tag 当组清单。
# registry --list-groups 仅作「哪些镜像已发布」的校验（写 .published.txt），不决定可选组。
# B18/P0-1：仓库内运行优先用仓库内快照（config/data/），避免 kit 快照陈旧致菜单失真。
_REPO_ROOT=""
case "$CODE_DIR" in
  */tools/consume) _REPO_ROOT="${CODE_DIR%/tools/consume}" ;;
esac
SNAPSHOT_JSON="$TOOLS_DIR/manifests-excel-snapshot.json"
if [ -n "$_REPO_ROOT" ] && [ -f "$_REPO_ROOT/config/data/manifests-excel-snapshot.json" ]; then
  SNAPSHOT_JSON="$_REPO_ROOT/config/data/manifests-excel-snapshot.json"
  echo "快照来源: 仓库内 config/data/manifests-excel-snapshot.json"
fi
# B18/P0-1：选组=选可还原桶（image 列维度）——菜单/编号映射/合法性校验/并集清单同源。
# 唯一口径：活跃桶集合 = 快照 image 桶 − retired − 桶维 0 仓（snapshot_group_menu 派生）。
MENU_TSV="$TOOLS_DIR/.menu.tsv"; : > "$MENU_TSV"
if [ -f "$SNAPSHOT_JSON" ] && PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import snapshot_group_menu
# v2-B：体积来源 pool-stats.json（kit 内优先，仓库内兜底；缺失→0.0→菜单显示未知）
STATS=""
for cand in (sys.argv[3], sys.argv[1].replace(
        "manifests-excel-snapshot.json", "pool-stats.json")):
    import os
    if cand and os.path.isfile(cand):
        STATS = cand
        break
menu = snapshot_group_menu(sys.argv[1], STATS)
with open(sys.argv[2], "w", encoding="utf-8") as f:
    for g in sorted(menu):
        m = menu[g]
        f.write("%s\t%d\t%.1f\t%d\t%s\t%s\n" % (g, m["repos"], m["size_mb"], m["private"], m.get("image_ref", ""), m.get("visibility", "unknown")))
' "$SNAPSHOT_JSON" "$MENU_TSV" "$TOOLS_DIR/pool-stats.json" 2>/dev/null && [ -s "$MENU_TSV" ]; then
  :  # B18：菜单即清单，POOL_GROUPS 从 TSV 首列派生（下方统一取）
else
  # 快照不可读回退 config.yaml lists.groups（B18/P1-3 起已与 retired_images 对齐）
  PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_config import groups
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(groups()) + "\n")
' "$TOOLS_DIR/.groups.txt" 2>/dev/null || { echo "组清单获取失败（快照与配置均不可读）"; exit 1; }
fi
# B18/P0-1：退役名单（领域错误提示用）——快照优先，异常回退内置名单。
RETIRED_LIST="$(PYTHONPATH="$_PYPATH" python3 -c '
import sys
try:
    from pool_installer import _snapshot_retired
    print(" ".join(sorted(_snapshot_retired(sys.argv[1]))))
except Exception:
    print("smoke ai app blog devops")
' "$SNAPSHOT_JSON" 2>/dev/null || echo "smoke ai app blog devops")"
# B18/P0-1：AVAILABLE_GROUPS=活跃桶全集（校验对照基准）；POOL_GROUPS=本次处理组
# （GROUP_ARG 直选或缺省=全部活跃桶）。校验若对照 POOL_GROUPS 则恒真（直选即定义）。
if [ -s "$MENU_TSV" ]; then
  mapfile -t AVAILABLE_GROUPS < <(cut -f1 "$MENU_TSV")
else
  mapfile -t AVAILABLE_GROUPS < "$TOOLS_DIR/.groups.txt"
fi
if [ -n "$GROUP_ARG" ]; then IFS=, read -ra POOL_GROUPS <<< "$GROUP_ARG"; else
  POOL_GROUPS=("${AVAILABLE_GROUPS[@]}")
fi
# --list-only 纯列桶，零网络：直接退出，不触发任何 registry 探测（B10-3）。
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 可选桶（活跃桶=快照 image−retired）:"; printf '%s\n' "${POOL_GROUPS[@]}"; exit 0; }
# B10/D-L2：owner 特项已彻底删除；zeek 即普通组，菜单只有 17 组、编号连续。
# 输入语法：1 5 9 / 1,5,9 / all（仅公开组）/ 回车=退出。
if [ -n "$GROUP_ARG" ]; then
  # 非交互：逗号/空格均可；all=全部公开组。
  _ga="$(printf '%s' "$GROUP_ARG" | tr ',' ' ')"
  if [ "$_ga" = "all" ]; then
    _ga="$(awk -F'\t' '$4==0{print $1}' "$MENU_TSV" | paste -sd' ' -)"
  fi
  SELECTED=(); for _gn in $_ga; do
    _gn="$(echo "$_gn" | tr -d '[:space:]')"; [ -n "$_gn" ] || continue
    # B18/P0-1：退役桶领域错误先行（不走到 precheck 才炸）
    case " $RETIRED_LIST " in
      *" $_gn "*) echo "组/桶 '$_gn' 已退役，可选: ${AVAILABLE_GROUPS[*]}" >&2; exit 2 ;;
    esac
    # 组名合法性：必须在 POOL_GROUPS（活跃桶）中
    _valid=0; for _pg in "${AVAILABLE_GROUPS[@]}"; do [ "$_pg" = "$_gn" ] && _valid=1 && break; done
    if [ "$_valid" = 1 ]; then SELECTED+=("$_gn"); else
      echo "非交互模式未知组: $_gn（可选: ${AVAILABLE_GROUPS[*]}）" >&2; exit 2
    fi
  done
  [ "${#SELECTED[@]}" -gt 0 ] || { echo "非交互模式未选中任何组" >&2; exit 2; }
declare -A GROUP_COUNTS=()
IDX=0
for g in "${POOL_GROUPS[@]}"; do
  IDX=$((IDX+1))
  # T7：优先快照派生清单；快照缺该组时回退 registry --list（离线 kit 无 API 亦可展示）。
  if [ -f "$SNAPSHOT_JSON" ] && PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import snapshot_group_listing
rows = snapshot_group_listing(sys.argv[1], sys.argv[2])
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(rows) + ("\n" if rows else ""))
' "$SNAPSHOT_JSON" "$g" "$TOOLS_DIR/.list-$g.txt" 2>/dev/null && [ -s "$TOOLS_DIR/.list-$g.txt" ]; then
    :  # 快照命中，.list-$g.txt 已写
  else
    GHCR_BASE="$GHCR_BASE" python3 "$CODE_DIR/pool_restore.py" --image "manifests:$g" --list > "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true
  fi
  GROUP_COUNTS[$g]=$(grep -c "^  - " "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true)
  # 菜单行：编号) 组名  仓数  估算体积  是否含私有仓
  _mline=$(grep -F "$g"$'\t' "$MENU_TSV" 2>/dev/null | head -1) || true
  if [ -n "$_mline" ]; then
    IFS=$'\t' read -r _mg _mc _ms _mp _mref _mvis <<< "$_mline"
    _priv="公开组"; [ "${_mp:-0}" != "0" ] && _priv="含 ${_mp} 私有仓"
    # v2-B：体积 0.0=无构建期实测数据 → 显示「未知」而非编造的 0.0 MB
    _mdisp="未知"; [ "${_ms:-0}" != "0" ] && _mdisp="$_ms"
    _vdis="未知"; [ "$_mvis" = "public" ] && _vdis="public"; [ "$_mvis" = "private" ] && _vdis="private"
    printf '%d) %-16s %4s 仓  %8s    %-7s %-46s %s\n' "$IDX" "$g" "$_mc" "$_mdisp" "$_vdis" "${_mref:-}" "$_priv"
  elif [ "${GROUP_COUNTS[$g]}" = 0 ]; then
    echo "$IDX) $g（0 仓，清单获取失败）"
  else
    echo "$IDX) $g（${GROUP_COUNTS[$g]} 仓）"
  fi
done
else
  echo "输入：1 5 9 / 1,5,9 / all（仅公开组）/ 回车=退出"
  echo "格式: 编号) 组名  仓数  体积MB  可见性  镜像  私有仓说明"
  # N7/F4（用户裁定）：菜单按镜像桶（还原单元）展示——私有仓 groups 已收敛为 private，
  # 但加密还原按桶拉取，故桶行仍显示私有计数；此处加图例消除「未归组」误读。
  echo "说明: 下列为镜像桶（还原单元）；「含 N 私有仓」= groups 已归 private 的仓按所在桶加密还原，非未归组"
  # B23/P0：交互分支必须先渲染编号菜单——此前菜单循环只在非交互分支执行，交互用户面对裸提示词。
  # 菜单序 = MENU_TSV（sorted）= AVAILABLE_GROUPS（cut -f1）= 解析源序，四者同源、编号不漂移；
  # 菜单纯本地渲染（MENU_TSV 已有行数据），零网络。
  _IDX=0
  if [ -s "$MENU_TSV" ]; then
    while IFS=$'\t' read -r _mg _mc _ms _mp _mref _mvis; do
      _IDX=$((_IDX+1))
      _priv="公开组"; [ "${_mp:-0}" != "0" ] && _priv="含 ${_mp} 私有仓"
      _mdisp="未知"; [ "${_ms:-0}" != "0" ] && _mdisp="$_ms MB"
      _vdis="未知"; [ "$_mvis" = "public" ] && _vdis="public"; [ "$_mvis" = "private" ] && _vdis="private"
      printf '%d) %-16s %4s 仓  %8s    %-7s %-46s %s\n' "$_IDX" "$_mg" "$_mc" "$_mdisp" "$_vdis" "${_mref:-}" "$_priv"
    done < "$MENU_TSV"
  elif [ -s "$TOOLS_DIR/.groups.txt" ]; then
    while read -r _mg; do
      _IDX=$((_IDX+1)); printf '%d) %s\n' "$_IDX" "$_mg"
    done < "$TOOLS_DIR/.groups.txt"
  fi
  while :; do
    ask "选择组编号: " picks
    # 回车=退出（EOF 由 ask 处理 usage+exit 0）
    [ -z "$picks" ] && { echo "退出。"; exit 0; }
    # all：仅公开组（menu.tsv 第4列私有仓数=0）。交互解析器契约是数字编号，故展开为
    # 菜单行号（NR=展示序=解析序），名称仅用于展示——B23/P0：此前展开组名喂给数字解析器必报「无效编号」。
    if [ "$picks" = "all" ] || [ "$picks" = "ALL" ]; then
      picks="$(awk -F'\t' '$4==0{print NR}' "$MENU_TSV" | paste -sd' ' -)"
      [ -n "$picks" ] || { echo "没有可选公开组"; continue; }
      echo "all → 仅公开组：$(awk -F'\t' '$4==0{printf "%s,", $1}' "$MENU_TSV" | sed 's/,$//')"
    fi
    _pn="$(printf '%s' "$picks" | tr ',' ' ')"
    # B23/P0：交互解析与菜单单一数据源——优先 MENU_TSV 首列（展示序=解析序），快照不可读
    # 的回退分支才用 .groups.txt；TSV 行取首列、纯文本行取整行，两态兼容。
    _GROUPS_SRC="$MENU_TSV"; [ -s "$MENU_TSV" ] || _GROUPS_SRC="$TOOLS_DIR/.groups.txt"
    # B23/P0：命令替换容错——任何解析异常都给人类可读错误+非交互指引+exit 2，禁止裸 traceback
    #（此前 .groups.txt 缺失时 FileNotFoundError 直穿 set -euo pipefail 整体终止）。
    if ! SEL_JSON=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$_PYPATH" python3 -c 'import sys
from pool_installer import parse_group_selection
groups = [l.split("\t")[0].strip() for l in open(sys.argv[2], encoding="utf-8") if l.strip()]
r, e = parse_group_selection(sys.argv[1], groups)
print("\n".join(r) if r else "ERR:" + (e or "未知错误"))' "$_pn" "$_GROUPS_SRC" 2>"$TOOLS_DIR/.sel.err"); then
      echo "组选择解析失败（清单源 $_GROUPS_SRC 不可读或解析异常），请重试，或改用 --group <组名> --yes 非交互执行" >&2
      tail -1 "$TOOLS_DIR/.sel.err" 2>/dev/null >&2 || true
      exit 2
    fi
    case "$SEL_JSON" in ERR:*) echo "${SEL_JSON#ERR:}"; continue ;; *) break ;; esac
  done
  mapfile -t SELECTED <<< "$SEL_JSON"
fi
MULTI=0; [ "${#SELECTED[@]}" -gt 1 ] && MULTI=1
[ "$MULTI" = 1 ] && echo "已选 ${#SELECTED[@]} 组：${SELECTED[*]}（整组还原，重复编号已去重）" || echo "当前组: ${SELECTED[0]}"

echo "== [5/5] 计划 → 一次确认 → 执行 =="
# B14/P0-1：编排器取仓库代码优先——这是"修好的代码没被执行"的决定性修复点。
_ORCH="$CODE_DIR/pool_orchestrator.py"
[ -f "$_ORCH" ] || _ORCH="$TOOLS_DIR/pool_orchestrator.py"
[ -f "$_ORCH" ] || _ORCH="tools/consume/pool_orchestrator.py"
GROUP_CSV=$(IFS=,; echo "${SELECTED[*]}")

# ---- 落位根解析 + D-L1 标记校验（首次写 .landing-root：绝对路径 + 创建时间）----
mkdir -p "$LANDING_ROOT"
MIRROR_ROOT_ABS="$(cd "$LANDING_ROOT" && pwd)"
MARK_FILE="$MIRROR_ROOT_ABS/$LANDING_MARK"
if [ -f "$MARK_FILE" ]; then
  _mark_root="$(head -1 "$MARK_FILE" 2>/dev/null)"
  if [ "$_mark_root" != "$MIRROR_ROOT_ABS" ]; then
    echo "错误：落位根标记不一致（标记=$_mark_root / 本次=$MIRROR_ROOT_ABS），拒绝混用两个落位目录造成半套 mirror。" >&2
    echo "请用 --landing-root $_mark_root 复用原落位，或删除 $MARK_FILE 重新初始化。" >&2
    exit 1
  fi
else
  printf '%s\n%s\n' "$MIRROR_ROOT_ABS" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$MARK_FILE"
  echo "落位根标记已写入: $MARK_FILE"
fi

# ---- TSK-20261210-010：--configure-only——先配置后执行之阶段一（零下载，只写 pool-restore.env）----
# 用户工作流（v2 两步）：① 本模式生成配置（不还原任何内容）→ ② restore-run.sh <env> 执行。
# v2-C：所选桶含加密仓时在配置期即询问 JWE 私钥（交互终端；空输入=留空并警告执行期 rc=6 阻断）。
if [ "$CONFIG_ONLY" = 1 ]; then
  _KEYF=""
  for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }; done
  [ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"
  # 加密仓检测：所选桶清单（.list-<g>.txt）含「/ 加密」行即需私钥；清单缺失时从快照派生
  _need_key=0
  for _g in "${SELECTED[@]}"; do
    if [ -f "$TOOLS_DIR/.list-$_g.txt" ] && grep -q "/ 加密" "$TOOLS_DIR/.list-$_g.txt"; then _need_key=1; break; fi
  done
  if [ "$_need_key" = 0 ] && [ -f "$SNAPSHOT_JSON" ]; then
    _encgroups=$(PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import snapshot_group_listing
sel = set((sys.argv[2] or "").split(","))
enc = [g for g in sorted(sel) if any("/ 加密" in r for r in snapshot_group_listing(sys.argv[1], g))]
print(",".join(enc))
' "$SNAPSHOT_JSON" "$(IFS=,; echo "${SELECTED[*]}")" 2>/dev/null || true)
    [ -n "$_encgroups" ] && _need_key=1
  fi
  if [ "$_need_key" = 1 ] && [ -z "$_KEYF" ]; then
    if [ -t 0 ]; then
      echo "所选桶含加密仓（private）——还原需 JWE 私钥（jwe.key/key.txt 所在目录）"
      while :; do
        ask "私钥目录（回车跳过=执行期将以 rc=6 阻断）: " _keyin
        [ -n "$_keyin" ] || break
        _kf=$(key_dir_probe "$_keyin" || true)
        if [ -n "$_kf" ]; then
          if check_key_pair "$_kf"; then _KEYF="$_kf/jwe.key"; [ -f "$_kf/key.txt" ] && _KEYF="$_kf/key.txt"; break; fi
          echo "私钥与公钥不匹配或无法解析，请重新输入"; continue
        fi
        echo "该目录未找到 jwe.key / key.txt，请重新输入"
      done
    else
      echo "警告: 非交互配置且所选桶含加密仓、未提供 --key-dir——POOL_KEY_DIR 留空，执行期将以 rc=6 阻断（用 --key-dir <目录> 预置）" >&2
    fi
  fi
  write_restore_env "$MIRROR_ROOT_ABS/pool-restore.env"
  echo "== 配置已生成（configure-only，零下载未还原）: $MIRROR_ROOT_ABS/pool-restore.env =="
  echo "下一步（两步工作流）: bash pool-tools/restore-run.sh $MIRROR_ROOT_ABS/pool-restore.env"
  exit 0
fi

# ---- plan（零下载）：组/仓/镜像列表/总体积/是否需私钥/落位目录 ----
echo "-- 计划（plan，零下载）--"
if [ "$ASSUME_YES" = 0 ]; then
  python3 "$_ORCH" plan --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" --landing-root "$MIRROR_ROOT_ABS" --text
fi

# ---- B10-3/P0：预检链路 组→仓→image 集合，逐桶查 <image>/<image>-meta，缺失即阻断 ----
# 不再拿组名比对（private 是桶不是组，查不出）；改用 ghcr 原始 tag 全集精确校验。
# 禁止"将跳过继续跑"——链路不完整一律阻断，报领域可读错误，禁止 traceback。
PUBLISHED_TAGS="$TOOLS_DIR/.published-tags.txt"
GHCR_BASE="$GHCR_BASE" timeout 30 python3 "$CODE_DIR/pool_restore.py" --list-tags > "$PUBLISHED_TAGS" 2>"$TOOLS_DIR/.pubtags.err" || true
if [ ! -s "$PUBLISHED_TAGS" ]; then
  fail 5 "无法从 registry 获取已发布镜像 tag 全集（链路不可达），阻断还原" \
    "下一步：检查网络/ghcr.io 可达性，或重新执行 CI 发布（release-pool.yml）"
fi
# B12/P0-1：预期非零调用一律显式捕获，禁止 set -e 吃掉退出码导致「打印完计划就静默退出」。
_PRECHECK_OK=0
GHCR_BASE="$GHCR_BASE" python3 "$_ORCH" precheck \
  --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" --published-file "$PUBLISHED_TAGS" \
  --tag "$DATE_TAG" \
  > "$TOOLS_DIR/.precheck.json" 2>"$TOOLS_DIR/.precheck.err" || _PRECHECK_OK=$?
if [ "$_PRECHECK_OK" -ne 0 ]; then
  # 打印三件事：① 缺哪个桶 ② 影响哪些仓（≤10 + 省略号）③ 下一步该做什么。
  _precheck_msg=$(python3 - "$TOOLS_DIR/.precheck.json" "$TOOLS_DIR/.precheck.err" <<'PY' 2>/dev/null
import json, sys
j = {}
try:
    j = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    pass
miss = j.get("missing") or []
imp = j.get("impact") or {}
L = []
if miss:
    L.append("缺失镜像桶: %s" % ", ".join(miss))
    origins = []
    for m in miss:
        for o in imp.get(m, []):
            if o not in origins:
                origins.append(o)
    L.append("影响 %d 仓：%s%s" % (
        len(origins), ", ".join(origins[:10]),
        " ...（省略 %d 条）" % (len(origins) - 10) if len(origins) > 10 else ""))
else:
    try:
        raw = open(sys.argv[2], encoding="utf-8").read().strip()
    except Exception:
        raw = ""
    L.append(raw or "预检失败（无结构化输出）")
print(" | ".join(L))
PY
)
  fail 5 "依赖镜像预检未通过（组→仓→image 链路不完整）" \
    "${_precheck_msg:-见 .precheck.err}" \
    "这些桶从未发布过，属首次发布场景（O6 bootstrap 放行 PENDING，见 release-pool.yml 编排）" \
    "下一步：重新执行 CI 发布缺失的桶（release-pool.yml，build_images 留空=全部桶）"
fi
echo "依赖镜像预检通过（组→仓→image 集合，按桶 has_encrypted 决定是否需要 meta）"

# ---- 私钥：跨所有选中组一次判定；整段只问一次；回车=跳过加密仓并列出 N 仓 ----
_NEED_KEY=0
for g in "${SELECTED[@]}"; do
  if [ -f "$TOOLS_DIR/.list-$g.txt" ] && grep -q "/ 加密" "$TOOLS_DIR/.list-$g.txt"; then _NEED_KEY=1; break; fi
done
# F-93（用户实测反馈「plan 显示『需要私钥: 是』却始终不询问」）：.list 缺失或未命中时
# 用快照派生兜底（与 plan 的 need_key / configure-only 判定同源），杜绝静默不问。
if [ "$_NEED_KEY" = 0 ] && [ -f "$SNAPSHOT_JSON" ]; then
  _encgroups=$(PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import snapshot_group_listing
sel = set((sys.argv[2] or "").split(","))
enc = [g for g in sorted(sel) if any("/ 加密" in r for r in snapshot_group_listing(sys.argv[1], g))]
print(",".join(enc))
' "$SNAPSHOT_JSON" "$(IFS=,; echo "${SELECTED[*]}")" 2>/dev/null || true)
  [ -n "$_encgroups" ] && _NEED_KEY=1
fi
SKIP_PRIVATE=0
if [ "$_NEED_KEY" = 1 ]; then
  echo "-- 所选组含加密仓，需要 JWE 私钥（≠ GitHub PAT）——只询问一次--"
  echo "凭证分层：JWE 私钥(jwe.key/key.txt)=解 ghcr 加密镜像层；GitHub PAT=回推代码用，二者互不可替代（本脚本不询问 PAT）。"
  if [ "$ASSUME_YES" = 1 ]; then
    # B12/P0-1：rc=6 缺私钥——非交互（--yes）含加密仓却无 key 必须显式阻断，
    # 不允许"部分跳过继续跑"（红线5）。交互模式仍保留回车跳过的降级路径。
    [ -z "$KEY_FOUND" ] && fail 6 "所选组含加密仓但未提供可用的 JWE 私钥（rc=6）" \
      "请加 --key <file>（私钥文件完整路径）或 --key-dir <dir> 后重试" \
      "JWE 私钥用于解 ghcr 加密层，≠ GitHub PAT"
  elif [ -z "$KEY_FOUND" ]; then
    while :; do
      ask "请输入 key 文件完整路径（回车=回退 pool-restore.env KEY_PATH，仍无则中止）: " _kd
      if [ -z "$_kd" ]; then
        # F-92（TSK-20261211 用户裁定）：空输入回退 pool-restore.env 的 KEY_PATH；
        # 仍无可用私钥则报错中止（加密仓如 zeek-zhao/nas-server.git 无 key 必然失败，不允许半还原）。
        _env_key=""
        for _envf in "$PWD/pool-restore.env" "$TOOLS_DIR/pool-restore.env"; do
          if [ -f "$_envf" ]; then
            _env_key=$(grep -E '^KEY_PATH=' "$_envf" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"')
            [ -n "$_env_key" ] && break
          fi
        done
        if [ -n "$_env_key" ] && [ -f "${_env_key//\\//}" ]; then
          KEY_FOUND=$(key_dir_probe "$_env_key" || true)
          [ -n "$KEY_FOUND" ] || KEY_FOUND="$_env_key"
          echo "回退 pool-restore.env KEY_PATH: $KEY_FOUND"
          if ! check_key_pair "$KEY_FOUND"; then exit 2; fi
          echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）"; break
        fi
        fail 6 "所选组含加密仓但未提供 JWE 私钥（rc=6；回退 pool-restore.env KEY_PATH 也未命中）" \
          "请输入私钥文件完整路径（jwe.key / key.txt / 任意 PEM 私钥），或加 --key <file> 重试" \
          "样例：加密仓 zeek-zhao/nas-server.git 无私钥必然解密失败，不允许跳过继续"
      fi
      KEY_FOUND=$(key_dir_probe "$_kd" || true)
      if [ -n "$KEY_FOUND" ]; then
        # N6（用户裁定）：交互模式同样做私钥↔公钥指纹前置校验（FAIL 即中止，语义与 --key-dir 一致）。
        if ! check_key_pair "$KEY_FOUND"; then exit 2; fi
        echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）"; break
      fi
      echo "该路径未找到有效私钥文件，无效，请重新输入（或回车回退 KEY_PATH）"
    done
  fi
  # F-92：交互模式亦不允许“缺 key 跳过加密仓”——走到这里 KEY_FOUND 必非空。
  if [ -z "$KEY_FOUND" ]; then
    fail 6 "所选组含加密仓但未获得可用 JWE 私钥（rc=6）" \
      "请用 --key <file> / --key-dir <dir> 或按提示输入私钥文件完整路径后重试"
  fi
fi
_KEYF=""
for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }; done
[ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"
# B14/P0-1：executor 的 cwd 会切到 CODE_DIR，key/decoder 必须是绝对路径才不会失效。
[ -n "$_KEYF" ] && _KEYF="$(cd "$(dirname "$_KEYF")" 2>/dev/null && pwd)/$(basename "$_KEYF")"
_DECODER_ABS="$(cd "$TOOLS_DIR" 2>/dev/null && pwd)/$CTD"

# ---- 一次确认 ----
if [ "$ASSUME_YES" = 0 ]; then
  ask "确认按以上计划执行？[Y/n]: " _confirm
  case "$_confirm" in n|N|no|NO) echo "已取消。"; exit 0 ;; esac
fi

# ---- 确认后：先落位（plan→apply→verify）；全部成功才写清单（B13/P0-2 顺序修正）----
# 旧顺序先写清单后落位，落位失败（rc=7）会残留"清单声明了但磁盘没有"的脏清单，比直接失败更难查。
# B14/P0-1：清单仓脚本取仓库代码优先（kit 副本没有 commit 逻辑，这正是 commit=? 的根因）。
_MREPO="$CODE_DIR/pool_manifest_repo.py"; [ -f "$_MREPO" ] || _MREPO="$TOOLS_DIR/pool_manifest_repo.py"
[ -f "$_MREPO" ] || _MREPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/pool_manifest_repo.py"
_MANIFEST_RESULT="$TOOLS_DIR/.manifest-result.json"
_MANIFEST_DIR="$MIRROR_ROOT_ABS/manifest"

set +e
# B14/P0-1：--tools-dir 传仓库代码目录（pool_mirror.py 走仓库最新版，含 8 处 Accept 头）；
# decoder/ctd-decoder 是编译产物，仅 kit 有，仍从 TOOLS_DIR 取。
# B17/P1-2：stderr 双写（tee 终端+文件）——还原进度（RESTORE_START/PROGRESS/DL n%/OK）
# 实时可见；stdout 保持纯净（只承载最终 JSON，重定向 .orch-result.json）。
GHCR_BASE="$GHCR_BASE" python3 "$_ORCH" run \
  --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" \
  --tools-dir "$CODE_DIR" --landing-root "$MIRROR_ROOT_ABS" \
  --key "$_KEYF" --decoder "$_DECODER_ABS" --jobs "$JOBS" --tag "$DATE_TAG" \
  >"$MIRROR_ROOT_ABS/.orch-result.json" 2> >(tee "$MIRROR_ROOT_ABS/.orch.err" >&2)
_orch_rc=$?
sleep 1  # B17/P1-2：等 tee 进程替换的异步写盘完成，防 fail 读 .orch.err 时截断
set -e
if [ "$_orch_rc" -ne 0 ]; then
  if [ "$_orch_rc" -eq 9 ] || grep -q "ENOSPC" "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null; then
    fail 7 "落位失败：磁盘空间不足（rc=9，非网络/密钥问题）——已落位仓会自动续做" \
      "当前磁盘（df -h）：$(df -h "$MIRROR_ROOT_ABS" 2>/dev/null | tail -1)" \
      "处置：换大盘目录重跑（安装器选自定义落位目录），或清理空间后重跑；" \
      "原始错误（.orch.err 末 8 行）：$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
  fi
  if [ "$_orch_rc" -eq 10 ]; then
    # B20/R08：单仓超上限 / big-* 桶多仓——尺寸约束，人工处置（不重试、不自动拆桶）。
    fail 7 "构建/落位尺寸约束违规（rc=10）：单仓实测超过上限或 big-* 桶含多仓" \
      "处置：在 Excel image 列把超限仓写成 big-<仓名>（唯一例外桶，仅 1 仓）后重新生成快照；" \
      "或把该仓从池中移出。阈值见 config/config.yaml thresholds.repo_max_gb（默认 8GB）。" \
      "原始错误（.orch.err 末 8 行）：$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
  fi
  fail 7 "orchestrator plan→apply→verify 未通过（落位/校验失败，rc=$_orch_rc；未写清单，磁盘无脏清单）" \
    "原始错误（.orch.err 末 8 行）：" \
    "$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
fi
echo "== 落位完成：${#SELECTED[@]} 组 plan→apply→verify 通过（verify 已 stat 磁盘）=="
# B14/P0-3/F-80d：编排证据已直接落 $MIRROR_ROOT_ABS（重定向目标），不再事后 cp——
# 相对 TOOLS_DIR 在调用方 cwd 下解析漂移，e2e 实锤 .orch-result.json 缺失。

# ---- 落位成功后才写清单（B13/P0-2）：先快照执行前状态，生成失败即回滚，绝不残留脏清单 ----
if [ -f "$_MREPO" ]; then
  _MSNAP="$TOOLS_DIR/.manifest-snap"
  rm -rf "$_MSNAP"; mkdir -p "$_MSNAP"
  for _f in default.xml .gitignore; do
    [ -f "$_MANIFEST_DIR/$_f" ] && cp -a "$_MANIFEST_DIR/$_f" "$_MSNAP/$_f"
  done
  for _d in include remotes; do
    [ -d "$_MANIFEST_DIR/$_d" ] && cp -a "$_MANIFEST_DIR/$_d" "$_MSNAP/$_d"
  done
  _manifest_rc=0
  python3 "$_MREPO" --landing-root "$MIRROR_ROOT_ABS" --groups "$GROUP_CSV" \
    --kit-dir "$TOOLS_DIR" --snapshot "$SNAPSHOT_JSON" > "$_MANIFEST_RESULT" 2>"$TOOLS_DIR/.manifest.err" || _manifest_rc=$?
  if [ "$_manifest_rc" -ne 0 ]; then
    # 回滚：还原执行前的清单文件（不动 .git 与已落位数据；pool_manifest_repo 内部已用原子写防半写）
    for _f in default.xml .gitignore; do
      if [ -f "$_MSNAP/$_f" ]; then cp -a "$_MSNAP/$_f" "$_MANIFEST_DIR/$_f"; else rm -f "$_MANIFEST_DIR/$_f"; fi
    done
    for _d in include remotes; do
      rm -rf "$_MANIFEST_DIR/$_d"
      [ -d "$_MSNAP/$_d" ] && cp -a "$_MSNAP/$_d" "$_MANIFEST_DIR/$_d"
    done
    fail 8 "清单仓生成失败（已回滚到执行前状态，落位数据保留）" \
      "原始错误（.manifest.err）：" "$(tail -6 "$TOOLS_DIR/.manifest.err" 2>/dev/null)"
  fi
  _msha=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('commit','?')[:12])" "$_MANIFEST_RESULT" 2>/dev/null || echo '?')
  echo "清单仓已生成/追加: $_MANIFEST_DIR/（commit=$_msha，default.xml + include/ + remotes/，repo init -u file:// 可用）"
  rm -rf "$_MSNAP"
else
  echo "警告: 未找到 pool_manifest_repo.py，跳过清单仓生成（用 kit 内 manifests/）"
fi
echo "== 完成：${#SELECTED[@]} 组 plan→apply→verify + 清单仓 commit 全部通过 =="

# ---- B10/P1-1 + P1-9：两条可复制命令 + 被跳过仓汇总（按实际产物，路径只拼一层）----
echo ""
echo "落位目录: $MIRROR_ROOT_ABS/（裸仓真身 <owner>/<repo>.git，origin 唯一键）"
echo "本地清单仓: $MIRROR_ROOT_ABS/manifest/（default.xml + include/ + remotes/remotes-local.xml）"
# B13/P1-6：回读清单仓真实分支名填 -b（git 版本不同默认分支可能是 master/main，不写死）。
_MBRANCH=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('branch','master') or 'master')" "$_MANIFEST_RESULT" 2>/dev/null || echo master)

# ---- F-95（用户确认方案）：组选择累积文件——只增不减，checkout.sh -g 用 ----
# 每次安装把本次选中组并入 pool-groups.txt（排序去重；历史组绝不覆盖删除）。
pool_groups_merge() {  # $1=文件路径  $2=逗号分隔组列表
  local _f="$1" _csv="$2" _all=""
  # 逐行读（不能 tr -d 空白——会把行分隔符也吃掉，"1"/"2" 两行粘成 "12"）
  [ -f "$_f" ] && _all="$(sed 's/^[[:space:]]*//;s/[[:space:]]*$//' "$_f" | grep -v '^$' | paste -sd, -)"
  local _union="$(
    printf '%s,%s' "$_all" "$_csv" | tr ',' '\n' \
      | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | grep -v '^$' | sort -u | paste -sd, -)"
  printf '%s\n' "$_union" | tr ',' '\n' > "$_f"
}
pool_groups_merge "$MIRROR_ROOT_ABS/pool-groups.txt" "$GROUP_CSV"
echo "组清单（累积并集，只增不减）: $(tr '\n' ',' < "$MIRROR_ROOT_ABS/pool-groups.txt" | sed 's/,$//') → $MIRROR_ROOT_ABS/pool-groups.txt"
echo "① 初次检出（-g 分组同步；对象本地优先，缺仓回退 https）：bash $MIRROR_ROOT_ABS/checkout.sh <目标目录>"
echo "   repo init -u file://$MIRROR_ROOT_ABS/manifest -b $_MBRANCH -m default.xml --reference=$MIRROR_ROOT_ABS/ --no-clone-bundle && repo sync -j4"
echo "② 更新（已有工作区）："
echo "   cd <工作区> && repo sync -j4    # 先重新运行本安装器落位新 tag，清单仓自动追加并集"
if [ "${SKIP_PRIVATE:-0}" -gt 0 ]; then
  echo "未还原（$SKIP_PRIVATE 仓缺私钥，已跳过加密仓）"
fi
echo "提示: repo 在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录使用 file://"
if [ -n "${REPO_URL:-}" ]; then
  echo "提示: repo 源码走本地 mirror（REPO_URL=$REPO_URL）；检出建议加 --reference=$MIRROR_ROOT_ABS/ 加速"
else
  echo "提示: 首次 repo init 需下载 repo 源码；国内请 export REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo（storage.googleapis.com 墙外时用清华镜像）"
fi
echo "提示: 清单 remote 默认 https 源；离线加速: repo init -u file://$MIRROR_ROOT_ABS/manifest -b main --reference=$MIRROR_ROOT_ABS/ --no-clone-bundle"
echo "提示: 私有仓拉取/回推统一走 gh token（export GH_TOKEN=<PAT> 后运行本安装器与 repo sync；本机无需 ssh key）"
echo "单仓也可直接: git clone file://$MIRROR_ROOT_ABS/<owner>/<仓>.git"
echo "回推远端: cd <仓> && git remote set-url origin https://github.com/<owner>/<仓>.git && git push"
echo "完成。落位产物: $MIRROR_ROOT_ABS/<owner>/<仓>.git + $MIRROR_ROOT_ABS/manifest/；编排结果: $TOOLS_DIR/.orch-result.json"

# ---- TSK-20261210-009 D2：两阶段化——写 pool-restore.env（阶段二配置参数）----
# 用户工作流：先用交互跑 1-2 个小桶验证流程 → 编辑本 env 把 POOL_GROUPS 扩到全部桶 →
# restore-run.sh <env> 批量非交互落位（六步流水，失败默认继续提示不自动重试）。
write_restore_env "$MIRROR_ROOT_ABS/pool-restore.env"
echo "已生成: $MIRROR_ROOT_ABS/pool-restore.env（两阶段配置：编辑 POOL_GROUPS 后用 restore-run.sh 批量落位）"

# ---- N 系列（F2/F6）：repo 环境持久化 + 一键检出脚本 ----
# F2：REPO_URL 只在安装器进程内 export 不够——用户在新 shell 里 repo init 仍会从
# googleapis/清华拉 git-repo 源码。生成 env 文件，source 一次即永久本地源。
# F-82/F-84（用户裁定：本地 mirror 存在即无条件本地源）：
# 此前 N1 检查在 kit 下载之前执行——全新目录下 bundle 尚未到达，展开被跳过，
# repo-env.sh 落盘空 REPO_URL（用户实证）。这里在生成 env 前补一次展开，
# 且成功后无条件覆盖 REPO_URL（含用户 shell 里残留的清华等外网值）。
if [ ! -d "$REPO_LAUNCH_MIRROR" ] && [ -f "$TOOLS_DIR/git-repo.bundle" ]; then
  if git clone -q --mirror "$TOOLS_DIR/git-repo.bundle" "$REPO_LAUNCH_MIRROR" 2>/dev/null; then
    echo "OK: repo 启动器本地 mirror 就绪（补展开，file://$REPO_LAUNCH_MIRROR）"
  else
    echo "警告: git-repo.bundle 补展开失败，repo-env 将保留现有 REPO_URL" >&2
  fi
fi
if [ -d "$REPO_LAUNCH_MIRROR" ]; then
  case "${REPO_URL:-}" in
    "file://$REPO_LAUNCH_MIRROR") : ;;  # 已是本地源，不动
    "") echo "OK: REPO_URL 设为本地源（file://$REPO_LAUNCH_MIRROR）";;
    *)  echo "OK: 已覆盖外网 REPO_URL=$REPO_URL → 本地源 file://$REPO_LAUNCH_MIRROR";;
  esac
  export REPO_URL="file://$REPO_LAUNCH_MIRROR"
elif [ -z "${REPO_URL:-}" ]; then
  echo "警告: 本地 repo 启动器 mirror 不可用，repo-env 将保留空 REPO_URL（repo init 会走外网源）" >&2
fi
cat > "$MIRROR_ROOT_ABS/repo-env.sh" <<ENVEOF
# 由 pool-installer.sh 自动生成（$(date +%F)）：source 本文件后 repo init/sync 使用本地源
export REPO_URL="${REPO_URL:-}"
# 私有仓拉取/回推免交互（先 export GH_TOKEN=<你的PAT> 再 source，token 不落盘）：
if [ -n "\${GH_TOKEN:-}" ]; then
  export GIT_CONFIG_COUNT=2
  export GIT_CONFIG_KEY_0="url.https://x-access-token:\${GH_TOKEN}@github.com/.insteadOf"
  export GIT_CONFIG_VALUE_0="https://github.com/"
  export GIT_CONFIG_KEY_1="url.https://x-access-token:\${GH_TOKEN}@github.com/.insteadOf"
  export GIT_CONFIG_VALUE_1="git@github.com:"
fi
ENVEOF
# F6/F-95：一键检出（default.xml + -g 分组 + --reference 本地对象优先）
cat > "$MIRROR_ROOT_ABS/checkout.sh" <<CKEOF
#!/usr/bin/env bash
# 由 pool-installer.sh 自动生成（F-95，用户确认方案）：
#   repo init -u file://<manifest> -b <branch> -g <组列表> --reference=<mirror>
# 组策略：-g 只同步选中组；组列表来自 pool-groups.txt（多次安装累积并集，只增不减）。
# 本地优先：fetch 保持 https://github.com/，--reference（git alternates）让对象先查
# 本地 mirror；镜像缺失的仓自动回退网络拉取——无需任何本地/远程切换处理。
set -euo pipefail
MIRROR_ROOT="$MIRROR_ROOT_ABS"
BRANCH="$_MBRANCH"
GROUP_CSV="$GROUP_CSV"
DEST="\${1:-./workspace}"
source "\$MIRROR_ROOT/repo-env.sh"
mkdir -p "\$DEST" && cd "\$DEST"
GROUPS=()
GF="\$MIRROR_ROOT/pool-groups.txt"
if [ -f "\$GF" ]; then
  while IFS= read -r _g; do
    _g="\$(printf '%s' "\$_g" | tr -d '[:space:]')"
    [ -n "\$_g" ] && GROUPS+=("\$_g")
  done < "\$GF"
fi
[ \${#GROUPS[@]} -eq 0 ] && IFS=',' read -ra GROUPS <<< "\$GROUP_CSV"
GROUP_ARG="\$(IFS=,; echo "\${GROUPS[*]}")"
echo "同步分组: \$GROUP_ARG（组清单: \$GF，累积并集只增不减）"
repo init -u "file://\$MIRROR_ROOT/manifest" -b "\$BRANCH" \\
  -g "\$GROUP_ARG" --reference="\$MIRROR_ROOT/" --no-clone-bundle
repo sync -j4
echo "检出完成: \$DEST（-g 分组同步；对象本地 mirror 优先，镜像缺仓自动回退 https）"
CKEOF
chmod +x "$MIRROR_ROOT_ABS/checkout.sh"
echo "已生成: $MIRROR_ROOT_ABS/repo-env.sh（新 shell 先 source 它，repo 即用本地源）"
echo "已生成: $MIRROR_ROOT_ABS/checkout.sh（一键检出: $MIRROR_ROOT_ABS/checkout.sh <目标目录>）"
echo "提示: repo 在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录使用 file://"
if [ -n "${REPO_URL:-}" ]; then
  echo "提示: repo 源码走本地 mirror（REPO_URL=$REPO_URL，已写入 repo-env.sh）；检出建议加 --reference=$MIRROR_ROOT_ABS/ 加速"
else
  echo "提示: 首次 repo init 需下载 repo 源码；国内请 export REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo（storage.googleapis.com 墙外时用清华镜像）"
fi
echo "提示: 清单 remote 默认 https 源；checkout.sh 已用 --local-only 全离线优先，失败自动回落在线"
