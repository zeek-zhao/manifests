set -euo pipefail; JWE_KEY="${JWE_KEY:-}"; POOL_KEY_DIR="${POOL_KEY_DIR:-}"; KEY_DIR_ARG="${KEY_DIR_ARG:-}"; KEY_FILE_ARG="${KEY_FILE_ARG:-}"; _SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"; MIRROR_CANDIDATES=()
IMAGE=""; VERSION=""   # B4：必须在循环外初始化；旧版误置于循环内导致每行重置、version 读配置失效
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
[ -n "$IMAGE" ] || IMAGE="ghcr.io/${POOL_OWNER:-zeek-zhao}/manifests"; [ -n "$VERSION" ] || VERSION="v1.3"
if [ -n "${POOL_PROXIES:-}" ]; then
  while IFS= read -r _px; do
    [ -n "$_px" ] || continue
    case "$_px" in *:*) ;; *) _px="$_px:自定义代理" ;; esac
    MIRROR_CANDIDATES+=("$_px")
  done < <(echo "${POOL_PROXIES}" | tr ',' '\n')
fi
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 OFFLINE=0 GROUP_ARG="" TOOLS_DIR="./pool-tools" CONFIG_ONLY=0; TOOLS_DIR="$(cd "$TOOLS_DIR" 2>/dev/null && pwd)" || TOOLS_DIR="$PWD/pool-tools"; PKG="kit"; CTD="ctd-decoder"; KIT_REF=""; JOBS=4   # B10-1/P0：pool_mirror 落位并发度（每仓独立工作子目录后默认 4 安全；--jobs 可调）
DRY_RUN=0 PLAN_ONLY=0 SNAPSHOT_ARG=""; LANDING_ROOT="./.repo-mirror"; LANDING_ROOT_EXPLICIT=0; LANDING_MARK=".landing-root"
fail() {
  local rc="$1"; shift; printf '\n' >&2; printf '✗ 失败（rc=%s）：%s\n' "$rc" "$1" >&2; shift; local _l
  for _l in "$@"; do printf '  %s\n' "$_l" >&2; done
  printf '  原始日志目录：%s（.precheck.err / .pubtags.err）+%s/.orch.err\n' "$TOOLS_DIR" "$MIRROR_ROOT_ABS" >&2; exit "$rc"
}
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
  --force                 强制重取工具包（无条件重拉 :kit，绕过 digest 比对；探测失败静默复用时用）
  --offline               离线复用（跳过远端 digest 探测/GHCR 访问与清单镜像 fetch，直接复用本地工具包与已落位镜像/裸仓；与 --force 互斥）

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
INSTALLER_ARGV=("$@")   # F-99j：保存原始参数，kit 更新后 exec 新版安装器时重建（去掉 --force 防死循环）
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
  --force) FORCE=1;; --offline) OFFLINE=1;; --key-dir) KEY_DIR_ARG="$2"; shift;; --key) KEY_FILE_ARG="$2"; shift;; --kit-ref) KIT_REF="$2"; shift;; --version) echo "pool-installer $VERSION"; exit 0;;
  --configure-only) CONFIG_ONLY=1;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done
if [ "$OFFLINE" = 1 ] && [ "$FORCE" = 1 ]; then echo "错误: --offline 与 --force 互斥（离线复用 vs 强制重取）"; exit 2; fi
if [ ! -t 0 ] && [ "$ASSUME_YES" = 0 ] && [ "$LIST_ONLY" = 0 ] && [ "$PLAN_ONLY" = 0 ] && [ -z "$GROUP_ARG" ] && [ "$CONFIG_ONLY" = 0 ]; then
  usage; exit 0
fi
write_restore_env() {  # $1=env 输出绝对路径；依赖 GROUP_CSV/MIRROR_ROOT_ABS/DATE_TAG/JOBS/GHCR_BASE/_KEYF
  cat > "$1" <<ENVEOF
# pool-restore.env — 由 pool-installer.sh 自动生成（$(date -u +%Y-%m-%dT%H:%M:%SZ)）
# 用法: bash pool-tools/restore-run.sh $1
# 批量还原：把 POOL_GROUPS 改成逗号分隔的桶名（留空=快照全部活跃桶语义不支持，须显式列出）
POOL_GROUPS="$GROUP_CSV"
POOL_TAG="${DATE_TAG:-}"            # 留空=稳定 tag（=最新）；可填分钟 tag（<桶>-<YYYYMMDD-HHMM>）做时间点还原
POOL_LANDING="$MIRROR_ROOT_ABS"
POOL_KEY_DIR="${_KEYF%/*}"          # JWE 私钥所在目录（jwe.key）；全公开仓可留空
POOL_GHCR_BASE="${GHCR_BASE:-}"     # installer 菜单选择的 GHCR 镜像源（F-99f；回车=ghcr.io 直连；下次运行菜单默认=本次选择）
POOL_JOBS="$JOBS"
GHCR_BASE="${GHCR_BASE:-ghcr.io}"     # F-99/F-99f registry 主机头：菜单 1=ghcr.io 直连；2~6=国内代理源；本文件即菜单持久化载体
# F-99e：旧版 GIT URL 前缀开关已下线（代理统一走 github-proxy-config.sh 配置全局 insteadOf）；
# 旧 env 文件若残留该前缀字段，本脚本不读取、不报错。
ENVEOF
}
_pick_code_dir() {
  if [ -f "$_SELF_DIR/pool_orchestrator.py" ] && [ -f "$_SELF_DIR/pool_manifest_repo.py" ]; then
    printf '%s' "$_SELF_DIR"; return 0
  fi
  local _d="$_SELF_DIR" _i=0
  while [ "$_i" -lt 5 ]; do
    if [ -d "$_d/.git" ] && [ -f "$_d/tools/consume/pool_orchestrator.py" ]; then
      printf '%s' "$_d/tools/consume"; return 0
    fi
    _d="$(cd "$_d/.." 2>/dev/null && pwd)" || break; [ "$_d" = "/" ] && break; _i=$((_i+1))
  done
  printf '%s' "$TOOLS_DIR"   # 离线消费者：只有 kit 解包目录，无仓库
}
CODE_DIR="$(_pick_code_dir)"; _CODE_SHA="$(git -C "$CODE_DIR" rev-parse --short HEAD 2>/dev/null || printf 'no-git(kit)')"; echo "执行代码来源: $CODE_DIR（git $_CODE_SHA）"; _PYPATH="$CODE_DIR"
for _pd in "$CODE_DIR/../common" "$CODE_DIR/../consume" "$CODE_DIR/../generate" \
           "$CODE_DIR/../build" "$CODE_DIR/../sync" "$TOOLS_DIR"; do
  [ -d "$_pd" ] && _PYPATH="$_PYPATH:$_pd"
done
if [ "$PLAN_ONLY" = 1 ]; then
  _orch=""; _snap=""
  for _candidate in "$CODE_DIR/pool_orchestrator.py" "$_SELF_DIR/pool_orchestrator.py" "$TOOLS_DIR/pool_orchestrator.py" "tools/consume/pool_orchestrator.py"; do
    [ -f "$_candidate" ] && { _orch="$_candidate"; break; }
  done
  [ -n "$SNAPSHOT_ARG" ] && [ -f "$SNAPSHOT_ARG" ] && _snap="$SNAPSHOT_ARG"; [ -z "$_snap" ] && [ -f "$TOOLS_DIR/manifests-excel-snapshot.json" ] && _snap="$TOOLS_DIR/manifests-excel-snapshot.json"; [ -z "$_snap" ] && [ -f "$_SELF_DIR/../../config/data/manifests-excel-snapshot.json" ] && _snap="$_SELF_DIR/../../config/data/manifests-excel-snapshot.json"
  if [ -z "$_orch" ] || [ -z "$_snap" ]; then
    echo "错误：--dry-run 需要 pool_orchestrator.py 与快照 JSON（可用 --snapshot 指定）" >&2; exit 1
  fi
  _groups="$GROUP_ARG"   # orchestrator 按逗号拆分组名，保持原样
  if [ "$DRY_RUN" = 1 ]; then
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$LANDING_ROOT" --text
  else
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$LANDING_ROOT"
  fi
  exit 0
fi
ask() {  # $1=提示语  $2=变量名 → 成功回填变量；EOF → usage + exit 0
  if [ -t 0 ]; then
    if ! read -rp "$1" "$2"; then
      echo >&2
      usage; exit 0
    fi
  elif exec 3<>/dev/tty 2>/dev/null; then
    printf '%s' "$1" >&2; local _ask_ok=1
    if ! read -r "$2" <&3; then _ask_ok=0; fi
    exec 3<&- 3>&-
    if [ "$_ask_ok" = 0 ]; then
      echo >&2
      usage; exit 0
    fi
  else
    echo "错误: 本步骤需要交互终端输入（检测到 stdin 不是终端且无控制终端 /dev/tty——请在真实终端中直接运行脚本；" >&2; echo "      非交互批量请用: pool-installer.sh --group <桶[,桶...]> --yes --key <file>（或 --key-dir <目录>）或 restore-run.sh）" >&2; exit 2
  fi
}
echo "== [1/5] 环境自检 =="
for c in curl python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（必需）"; exit 1; }
done
command -v git >/dev/null || echo "警告: 未找到 git（仅本地 mirror 落位需要，可稍后安装）"; echo "OK: curl/python3（kit 解包走 registry API）"
if [ -n "${GH_TOKEN:-}" ]; then
  export GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 GIT_CONFIG_KEY_1 GIT_CONFIG_VALUE_1; GIT_CONFIG_COUNT=2; GIT_CONFIG_KEY_0="url.https://x-access-token:${GH_TOKEN}@github.com/.insteadOf"; GIT_CONFIG_VALUE_0="https://github.com/"; GIT_CONFIG_KEY_1="url.https://x-access-token:${GH_TOKEN}@github.com/.insteadOf"; GIT_CONFIG_VALUE_1="git@github.com:"
  echo "OK: gh token 已注入（env GIT_CONFIG，私有仓 github.com 拉取/回推免 ssh）"
elif [ "${NEED_KEY:-0}" != "1" ]; then
  echo "提示: 未设 GH_TOKEN——私有仓 repo sync 将失败；export GH_TOKEN=<PAT> 后重跑"
fi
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
if command -v repo >/dev/null 2>&1; then
  echo "OK: repo（$(repo --version 2>/dev/null | head -1)）${REPO_URL:+（源=本地 mirror）}"
elif [ -n "${REPO_URL:-}" ]; then
  echo "提示: 未找到 repo 命令。本地 mirror 已就绪，安装启动器一行即可（零外网）：" >&2; echo "  REPO_URL=$REPO_URL bash -c 'mkdir -p ~/bin && curl -sL https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo && chmod +x ~/bin/repo && export PATH=\$HOME/bin:\$PATH'" >&2; echo "  （repo 脚本本体仍取自 googleapis；其引用的 git-repo 源码将走上面本地 mirror。）" >&2
else
  echo "提示: 未找到 repo（② 检出需要）。国内请按以下两行安装/配置，再重跑本安装器：" >&2; echo '  1) curl -sL https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo && chmod +x ~/bin/repo' >&2; echo '  2) export PATH=$HOME/bin:$PATH REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo' >&2; echo "  （repo 源码源实测 502 时用清华镜像；gitee 镜像需鉴权不可用。不影响 ① 之前的落位流程。）" >&2
fi
key_dir_probe() {  # $1=目录或密钥文件路径（Windows 反斜杠自动归一）→ 命中则 echo 密钥所在目录
  local p="${1//\\//}"; [ -n "$p" ] || return 1
  if [ -f "$p" ]; then
    case "$(basename "$p")" in jwe.key|key.txt) dirname "$p"; return 0;; *) echo "$p"; return 0;; esac  # --key FILE：任意 PEM 私钥文件全路径
  fi
  { [ -f "$p/jwe.key" ] || [ -f "$p/key.txt" ]; } && { echo "$p"; return 0; }
  return 1
}
check_key_pair() {  # $1=私钥所在目录 → 0 匹配/跳过，非 0 不匹配
  local keydir="$1"; local pub="$keydir/jwe.pub"; local priv=""; [ -f "$keydir/jwe.key" ] && priv="$keydir/jwe.key"; [ -z "$priv" ] && [ -f "$keydir/key.txt" ] && priv="$keydir/key.txt"; [ -z "$priv" ] && [ -f "$keydir" ] && priv="$keydir"   # --key FILE：直接给私钥文件
  [ -n "$priv" ] || { echo "KEYPAIR_SKIP: 未找到私钥文件"; return 0; }
  if [ ! -f "$pub" ]; then
    echo "KEYPAIR_SKIP: 本地无 jwe.pub（公钥在加密桶 <桶>-meta 镜像层内，文件名 jwe.pub）"; echo "  导出方法: python3 $TOOLS_DIR/pool_restore.py --list --meta <桶>-meta（人工从 meta 层取 jwe.pub）或向管理员索取后放入 $keydir/jwe.pub；跳过前置校验，还原时试解兜底"; return 0
  fi
  command -v openssl >/dev/null || { echo "KEYPAIR_SKIP: 无 openssl，跳过校验"; return 0; }
  local a b; a=$(openssl pkey -in "$priv" -pubout -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)
  b=$(openssl pkey -pubin -in "$pub" -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)
  [ -n "$b" ] || { echo "KEYPAIR_SKIP: jwe.pub 无法解析（格式异常），跳过前置校验"; return 0; }
  if [ -z "$a" ]; then echo "KEYPAIR_FAIL: 私钥无法解析（非 PKCS8？）" >&2; return 2; fi
  if [ "$a" = "$b" ]; then echo "KEYPAIR_OK: 私钥/公钥指纹匹配（${a:0:12}…），继续拉取 image"; return 0; fi
  echo "KEYPAIR_FAIL: 私钥与 jwe.pub 不匹配（priv ${a:0:12}… vs pub ${b:0:12}…）——中止，不拉取 image" >&2; return 2
}
# JWE 私钥（还原 ghcr 加密层）与 GitHub PAT（拉取私有包/克隆 manifest/回推）是两类不同凭证，分层处理。
KEY_FOUND=""
if [ -n "$KEY_FILE_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_FILE_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key 指定的私钥文件不存在: $KEY_FILE_ARG"; exit 1; }
  if ! check_key_pair "$KEY_FOUND"; then
    exit 2
  fi
elif [ -n "$KEY_DIR_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_DIR_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key-dir 指定路径未找到 jwe.key / key.txt"; exit 1; }
  if ! check_key_pair "$KEY_FOUND"; then
    exit 2
  fi
fi
echo "== [2/5] 镜像源（编号菜单选择；回车=直连；结果写入 pool-restore.env 记忆）=="
# ===F99F-MENU-BEGIN===（F-99f：菜单制选镜像源，不做连通性探测——直连连通但质量差时探测不可靠）
LANDING_ROOT="${LANDING_ROOT:-}"  # BDD 抽块单独运行时兜底（set -u 防 unbound）
# 候选清单在此维护（可自行增删；1=ghcr.io 直连为默认；POOL_PROXIES/代理列表文件条目自动追加其后）
GHCR_MENU_CANDIDATES=(
  "ghcr.io:ghcr.io 直连（官方，默认）"
  "ghcr.nju.edu.cn:ghcr.nju.edu.cn（南大镜像）"
  "ghcr.m.daocloud.io:ghcr.m.daocloud.io（DaoCloud）"
  "docker.1ms.run:docker.1ms.run"
  "hub.rat.dev:hub.rat.dev"
  "ghcrproxy.gotonode.dev:ghcrproxy.gotonode.dev"
)
_norm_base() { local b="${1:-}"; b="${b#https://}"; b="${b#http://}"; b="${b%/}"; printf '%s' "$b"; }
ghcr_menu() {  # $1=已有 pool-restore.env 路径（读 GHCR_BASE 记忆上次选择）；stdin=编号输入；
               # 菜单与提示 → stderr；stdout=所选 base（https://host）；非法输入重问一次后落默认
  local _all=("${GHCR_MENU_CANDIDATES[@]}") _p _mark _def=1 _tries=0 _sel _prev i c
  for c in "${MIRROR_CANDIDATES[@]:-}"; do [ -n "$c" ] && _all+=("$c"); done 2>/dev/null
  _prev="$(_norm_base "$(grep -E '^GHCR_BASE=' "$1" 2>/dev/null | tail -1 | cut -d= -f2- | sed 's/[[:space:]]*#.*//' | tr -d '" ')")"
  if [ -n "$_prev" ]; then i=1; for c in "${_all[@]}"; do [ "$(_norm_base "${c%%:*}")" = "$_prev" ] && _def=$i && break; i=$((i+1)); done; fi
  i=1
  for c in "${_all[@]}"; do
    _mark=""; [ "$i" = "$_def" ] && _mark="（回车=默认）"
    if [ "$i" = "$_def" ] && [ -n "$_prev" ]; then _mark="（上次选择，回车=此项）"; fi
    echo "  $i) ${c#*:}$_mark" >&2
    i=$((i+1))
  done
  while :; do
    printf '选择镜像源编号（回车=默认）: ' >&2
    _p=""; read -r _p || true
    case "$_p" in "") _p="$_def"; break ;; *[!0-9]*) : ;;
      *) [ "$_p" -ge 1 ] && [ "$_p" -le "${#_all[@]}" ] && break ;;
    esac
    _tries=$((_tries+1))
    if [ "$_tries" -ge 2 ]; then _p="$_def"; break; fi
    echo "无效编号「$_p」，请重新输入" >&2
  done
  _sel="${_all[$((_p-1))]%%:*}"
  echo "当前模式: $_sel" >&2
  printf 'https://%s' "$_sel"
}
if [ -n "$MIRROR" ]; then
  GHCR_BASE="https://$(_norm_base "$MIRROR")"; echo "已用 --registry-base/--mirror 指定镜像源: $(_norm_base "$MIRROR")（跳过菜单）"
elif [ "$ASSUME_YES" = 1 ] || [ "$LIST_ONLY" = 1 ]; then
  _prev="$(_norm_base "$(grep -E '^GHCR_BASE=' "${MIRROR_ROOT_ABS:-${LANDING_ROOT:-}}/pool-restore.env" 2>/dev/null | tail -1 | cut -d= -f2- | sed 's/[[:space:]]*#.*//' | tr -d '" ')")"
  GHCR_BASE="${GHCR_BASE:-https://${_prev:-ghcr.io}}"; echo "非交互模式: 使用 $(_norm_base "$GHCR_BASE")（跳过菜单）"
else
  GHCR_BASE="$(ghcr_menu "${MIRROR_ROOT_ABS:-${LANDING_ROOT:-}}/pool-restore.env")"
fi
case "$GHCR_BASE" in https://*|http://*) : ;; *) GHCR_BASE="https://$GHCR_BASE" ;; esac  # F-99 防呆：主机头形式自动补 scheme
export GHCR_BASE
# ===F99F-MENU-END===
if [ "$ASSUME_YES" = 1 ] && [ "$LIST_ONLY" = 0 ] && [ -z "$GROUP_ARG" ]; then
  echo "非交互模式需要 --group（--key-dir 可选，全公开仓无需密钥）" >&2; exit 1
fi
PULL_REF="$IMAGE"; echo "== [3/5] 工具包（比对远程 :kit digest，旧则自动重取）=="; IMG_REF="${KIT_REF:-${PULL_REF}:kit}"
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
if [ "$OFFLINE" = 1 ]; then
  # F-99j 离线复用：跳过远端 digest 探测与 :kit 重取，直接复用本地工具包（缺则报错指引联网跑一次）
  if kit_ok; then echo "离线模式：复用本地工具包 $TOOLS_DIR（跳过远端 digest 探测与重取）"; else
    echo "错误: --offline 需要本地已有完整工具包 $TOOLS_DIR（缺关键文件）——请先联网运行一次安装器（或 --force）" >&2; exit 3
  fi
elif [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then
  if ! kit_ok; then
    echo "检测到 $TOOLS_DIR 不完整（缺关键文件，可能为密钥放置目录或旧版布局）——自动降级为强制重取"; FORCE=1
  else
    _remote_kit_digest=""
    if [ -f "$TOOLS_DIR/kit_pull.py" ]; then
      _remote_kit_digest=$(timeout 12 python3 "$TOOLS_DIR/kit_pull.py" --digest "$IMG_REF" 2>/dev/null || true)
    fi
    _local_kit_digest=""; [ -f "$TOOLS_DIR/.kit-digest" ] && _local_kit_digest="$(cat "$TOOLS_DIR/.kit-digest" 2>/dev/null || true)"
    if [ -n "$_remote_kit_digest" ]; then
      if [ "$_local_kit_digest" != "$_remote_kit_digest" ]; then
        _local_short="无"; [ -n "$_local_kit_digest" ] && _local_short="${_local_kit_digest:0:12}"
        # F-99m 更新交互询问：默认 Y（回车/--yes/非交互都更新，保留原文案供 BDD 钉住）；n=沿用本地并提示 --force
        if [ "$ASSUME_YES" = 1 ] || [ ! -t 0 ]; then
          echo "缓存版本过旧，已更新到 ${_remote_kit_digest:0:12}（本地 $_local_short / 远程 ${_remote_kit_digest:0:12}）"; FORCE=1
        else
          printf '检测到工具包新版本（本地 %s / 远程 %s）。是否更新？[Y/n]（回车=Y；n=沿用本地，之后可 --force 更新）: ' "$_local_short" "${_remote_kit_digest:0:12}"
          read -r _kit_ans || _kit_ans=""
          case "$_kit_ans" in
            n|N|no|NO) echo "沿用本地工具包 ${_local_short}；要更新请加 --force 重跑" ;;
            *) echo "缓存版本过旧，已更新到 ${_remote_kit_digest:0:12}（本地 $_local_short / 远程 ${_remote_kit_digest:0:12}）"; FORCE=1 ;;
          esac
        fi
      fi
    elif [ -n "$_local_kit_digest" ]; then
      # F-99j：探测失败不再静默复用——明确告知沿用本地 kit 及强制更新入口
      echo "无法比对远端 digest（镜像源网络/token 问题），本次沿用本地 kit ${_local_kit_digest:0:12}；要强制更新请 --force 或改 ghcr.io 直连" >&2
    elif [ -z "$_local_kit_digest" ]; then
      echo "警告: 无法获取远程 kit digest 且本地无 .kit-digest，缓存版本未知（可 --force 重取）"
    fi
  fi
  if [ "$FORCE" = 0 ] && ! (cd "$TOOLS_DIR" && sha256sum -c checksums.txt >/dev/null 2>&1); then
    echo "警告: 复用目录 checksums 校验未通过（跨机拷贝差异请忽略）；如异常可用 --force 重取"
  fi
fi
kit_bootstrap() {  # $1=image_ref  $2=dest → 0 成功（仅取启动闭包 3 文件）
  python3 - "$1" "$2" <<'PY' || return 1
import io, json, os, re, sys, tarfile, time, urllib.request, urllib.error
ref, dest = sys.argv[1], sys.argv[2]
base = os.environ.get("GHCR_BASE", "https://ghcr.io")
BOOT = {"kit_pull.py", "pool_config.py", "pool_restore.py"}  # P0：kit_pull 顶层 import 闭包
repo = ref.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[-1]
tag = ref.rsplit(":", 1)[1]
accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
def fetch(url, tok=None, retries=10, timeout=15):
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
def get_manifest(url, tok=None):
    """F-99g：自适应认证。401 时返回 (None, WWW-Authenticate)，由调用方按 realm 兜底。"""
    last = None
    for i in range(10):
        try:
            req = urllib.request.Request(url, headers={"Accept": accept})
            if tok: req.add_header("Authorization", "Bearer " + tok)
            with urllib.request.urlopen(req, timeout=15) as r: return json.load(r), None
        except urllib.error.HTTPError as e:
            if e.code == 401: return None, (e.headers.get("WWW-Authenticate") or "")
            last = e
        except Exception as e:
            last = e
        if i < 9: time.sleep(min(2 ** i, 4))
    raise RuntimeError("bootstrap fetch 失败（重试 10 次）：%s %s" % (url, last))
def token_from_www(www):
    """F-99g：从 WWW-Authenticate: Bearer realm="..." 解析 token 端点（不再硬编码 /token 路径）。
    南大等拉透代理无 token 端点且匿名可拉 → 返回 None 走匿名。"""
    if not www or "Bearer" not in www: return None
    m = re.search(r'realm="([^"]+)"', www)
    if not m: return None
    url = m.group(1)
    ms = re.search(r'scope="([^"]+)"', www)
    if ms: url += ("&" if "?" in url else "?") + "scope=" + ms.group(1)
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            d = json.load(r)
        return d.get("token") or d.get("access_token")
    except Exception:
        return None
tok = None
man, www = get_manifest(base + "/v2/%s/manifests/%s" % (repo, tag))
if man is None:
    tok = token_from_www(www)
    if tok: man, www = get_manifest(base + "/v2/%s/manifests/%s" % (repo, tag), tok)
    if man is None:
        raise SystemExit("manifest 拉取失败（401）：该镜像源不支持 token 端点，匿名拉取失败（WWW-Authenticate: %s）" % www)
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
            _h = {"Accept": "application/octet-stream"}
            if tok: _h["Authorization"] = "Bearer " + tok
            req = urllib.request.Request(url, headers=_h)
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
if [ "$FORCE" = 1 ] && [ -d "$TOOLS_DIR/mirror" ]; then
  if [ "$LANDING_ROOT_EXPLICIT" = 0 ]; then
    echo "错误：$TOOLS_DIR/mirror 中存在已落位的 mirror 数据，--force 重拉 kit 会将其删除。" >&2; echo "请用 --landing-root <dir> 指定一个位于 kit 解包目录（$TOOLS_DIR）之外的落位目录后重试。" >&2; exit 1
  fi
fi
case "$(cd "$TOOLS_DIR" 2>/dev/null && pwd || echo "$TOOLS_DIR")" in
  "$LANDING_ROOT"|"$LANDING_ROOT"/*)
    echo "错误：--landing-root 不得位于 kit 解包目录内（$TOOLS_DIR）。" >&2; exit 1 ;;
esac
if [ "$FORCE" = 1 ] && [ -d "$LANDING_ROOT/" ]; then
  _landed_cnt=$(find "$LANDING_ROOT/" -name HEAD -type f 2>/dev/null | wc -l)
  if [ "${_landed_cnt:-0}" -gt 0 ]; then
    echo "提示：落位根 $LANDING_ROOT 已存在 $_landed_cnt 个裸仓；--force 仅重拉工具包，不会删除已落位数据。"; echo "       如需迁移到新目录请用 --landing-root <dir>（PoolState 命中会跳过未变仓）。"
  fi
fi
if [ "$FORCE" = 1 ] || [ ! -d "$TOOLS_DIR" ]; then
  mkdir -p "$TOOLS_DIR"; _boot_ok=0
  while :; do
    if kit_bootstrap "$IMG_REF" "$TOOLS_DIR"; then _boot_ok=1; break; fi
    [ "$ASSUME_YES" = 1 ] && { echo "--yes: 工具包 bootstrap 失败即退出"; exit 1; }
    ask "工具包 bootstrap 失败，重试(r) 或 退出(q): " _a
    case "$_a" in r|R) continue ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
  done
  [ "$_boot_ok" = 1 ] || fail 1 "工具包 bootstrap 未成功"; _pull_ok=0
  for _pull_try in 1 2 3 4 5; do
    if python3 "$TOOLS_DIR/kit_pull.py" "$IMG_REF" "$TOOLS_DIR"; then _pull_ok=1; break; fi
    echo "工具包解包失败（第 $_pull_try 次），${_pull_try}/5 ..."; [ "$_pull_try" -lt 5 ] && sleep $((_pull_try * 2))
  done
  if [ "$_pull_ok" -ne 1 ]; then
    [ "$ASSUME_YES" = 1 ] && fail 1 "工具包解包失败（重试 5 次），--yes 模式退出"
    while :; do
      ask "工具包解包失败，重试(r) 或 退出(q): " _a
      case "$_a" in r|R) python3 "$TOOLS_DIR/kit_pull.py" "$IMG_REF" "$TOOLS_DIR" && break ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
    done
  fi
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt) || echo "警告: checksums 校验未通过（跨机差异请忽略）"; [ -f "$TOOLS_DIR/ctd-decoder" ] && chmod +x "$TOOLS_DIR/ctd-decoder" 2>/dev/null || true; [ -f "$TOOLS_DIR/pool-installer.sh" ] && chmod +x "$TOOLS_DIR/pool-installer.sh" 2>/dev/null || true; _new_kit_digest=$(python3 "$TOOLS_DIR/kit_pull.py" --digest "$IMG_REF" 2>/dev/null || true)
  if [ -n "$_new_kit_digest" ]; then
    printf '%s\n' "$_new_kit_digest" > "$TOOLS_DIR/.kit-digest"; printf 'version=%s ref=%s\n' "$VERSION" "$IMG_REF" > "$TOOLS_DIR/.kit-version"
  fi
  echo "更新 $TOOLS_DIR（:kit digest 变了或首次拉取，已重取）"
  # F-99j：kit 更新落盘后重启进新版安装器（原参数去掉 --force 防死循环；新版 digest 已与远端一致，不会再触发重取）
  _NEWARGS=(); for _a in "${INSTALLER_ARGV[@]:-}"; do [ "$_a" = "--force" ] && continue; [ -n "$_a" ] || continue; _NEWARGS+=("$_a"); done
  echo "工具包已更新（本次运行仍为旧版脚本），重启安装器以使用新版…"
  if [ -f "$TOOLS_DIR/key.txt" ] || [ -f "$TOOLS_DIR/jwe.key" ]; then echo "密钥保留: $TOOLS_DIR 中的 key.txt / jwe.key 未被覆盖——加密仓可还原"; fi
  # exec 不得带 || 兜底（会退化为 fork+管道，stdout 被劫持卡死交互流程）；兜底改为先验文件存在
  if [ -f "$TOOLS_DIR/pool-installer.sh" ]; then
    exec bash "$TOOLS_DIR/pool-installer.sh" ${_NEWARGS[@]+"${_NEWARGS[@]}"} --registry-base "$GHCR_BASE"
  fi
  echo "工具包已更新，请重跑一次安装器" >&2; exit 0
else
  echo "复用 $TOOLS_DIR（digest 与 :kit 一致）"
fi
echo "== [4/5] 选组（唯一需要人工的一步；快照派生，--group 非交互直选）=="; mkdir -p "$TOOLS_DIR/.trash"; for _t in "$TOOLS_DIR"/.groups.txt "$TOOLS_DIR"/.groups.err "$TOOLS_DIR"/.list-*.txt "$TOOLS_DIR"/.list-owner-*.txt; do [ -e "$_t" ] || continue; mv -f "$_t" "$TOOLS_DIR/.trash/" 2>/dev/null; done; echo "上一轮列表类临时文件未删除，已保留在 $TOOLS_DIR/.trash/（可手动删除）"; _REPO_ROOT=""
case "$CODE_DIR" in
  */tools/consume) _REPO_ROOT="${CODE_DIR%/tools/consume}" ;;
esac; SNAPSHOT_JSON="$TOOLS_DIR/manifests-excel-snapshot.json"
if [ -n "$_REPO_ROOT" ] && [ -f "$_REPO_ROOT/config/data/manifests-excel-snapshot.json" ]; then
  SNAPSHOT_JSON="$_REPO_ROOT/config/data/manifests-excel-snapshot.json"; echo "快照来源: 仓库内 config/data/manifests-excel-snapshot.json"
fi
MENU_TSV="$TOOLS_DIR/.menu.tsv"; : > "$MENU_TSV"
if [ -f "$SNAPSHOT_JSON" ] && PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import snapshot_group_menu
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
  PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_config import groups
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(groups()) + "\n")
' "$TOOLS_DIR/.groups.txt" 2>/dev/null || { echo "组清单获取失败（快照与配置均不可读）"; exit 1; }
fi
RETIRED_LIST="$(PYTHONPATH="$_PYPATH" python3 -c '
import sys
try:
    from pool_installer import _snapshot_retired
    print(" ".join(sorted(_snapshot_retired(sys.argv[1]))))
except Exception:
    print("smoke ai app blog devops")
' "$SNAPSHOT_JSON" 2>/dev/null || echo "smoke ai app blog devops")"
if [ -s "$MENU_TSV" ]; then
  mapfile -t AVAILABLE_GROUPS < <(cut -f1 "$MENU_TSV")
else
  mapfile -t AVAILABLE_GROUPS < "$TOOLS_DIR/.groups.txt"
fi
if [ -n "$GROUP_ARG" ]; then IFS=, read -ra POOL_GROUPS <<< "$GROUP_ARG"; else
  POOL_GROUPS=("${AVAILABLE_GROUPS[@]}")
fi
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 可选桶（活跃桶=快照 image−retired）:"; printf '%s\n' "${POOL_GROUPS[@]}"; exit 0; }
if [ -n "$GROUP_ARG" ]; then
  _ga="$(printf '%s' "$GROUP_ARG" | tr ',' ' ')"
  if [ "$_ga" = "all" ]; then
    _ga="$(awk -F'\t' '$4==0{print $1}' "$MENU_TSV" | paste -sd' ' -)"
  fi
  SELECTED=(); for _gn in $_ga; do
    _gn="$(echo "$_gn" | tr -d '[:space:]')"; [ -n "$_gn" ] || continue
    case " $RETIRED_LIST " in
      *" $_gn "*) echo "组/桶 '$_gn' 已退役，可选: ${AVAILABLE_GROUPS[*]}" >&2; exit 2 ;;
    esac; _valid=0; for _pg in "${AVAILABLE_GROUPS[@]}"; do [ "$_pg" = "$_gn" ] && _valid=1 && break; done
    if [ "$_valid" = 1 ]; then SELECTED+=("$_gn"); else
      echo "非交互模式未知组: $_gn（可选: ${AVAILABLE_GROUPS[*]}）" >&2; exit 2
    fi
  done
  [ "${#SELECTED[@]}" -gt 0 ] || { echo "非交互模式未选中任何组" >&2; exit 2; }
declare -A GROUP_COUNTS=()
IDX=0
for g in "${POOL_GROUPS[@]}"; do
  IDX=$((IDX+1))
  if [ -f "$SNAPSHOT_JSON" ] && PYTHONPATH="$_PYPATH" python3 -c '
import sys
from pool_installer import # # 加密仓检测：所选桶清单（.list-<g>.txt）含「/ 加密」行即需私钥；清单缺失时从快照派生
snapshot_group_listing
rows = snapshot_group_listing(sys.argv[1], sys.argv[2])
# F-93：.list 缺失时用快照派生兜底，plan 显示 need_key 与询问判定同源，杜绝静默不问。
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(rows) + ("\n" if rows else ""))
' "$SNAPSHOT_JSON" "$g" "$TOOLS_DIR/.list-$g.txt" 2>/dev/null && [ -s "$TOOLS_DIR/.list-$g.txt" ]; then
    :  # 快照命中，.list-$g.txt 已写
  else
    GHCR_BASE="$GHCR_BASE" python3 "$CODE_DIR/pool_restore.py" --image "manifests:$g" --list > "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true
  fi
  GROUP_COUNTS[$g]=$(grep -c "^  - " "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true)
  _mline=$(grep -F "$g"$'\t' "$MENU_TSV" 2>/dev/null | head -1) || true
  if [ -n "$_mline" ]; then
    IFS=$'\t' read -r _mg _mc _ms _mp _mref _mvis <<< "$_mline"; _priv="公开组"; [ "${_mp:-0}" != "0" ] && _priv="含 ${_mp} 私有仓"; _mdisp="未知"; [ "${_ms:-0}" != "0" ] && _mdisp="$_ms"; _vdis="未知"; [ "$_mvis" = "public" ] && _vdis="public"; [ "$_mvis" = "private" ] && _vdis="private"; printf '%d) %-16s %4s 仓  %8s    %-7s %-46s %s\n' "$IDX" "$g" "$_mc" "$_mdisp" "$_vdis" "${_mref:-}" "$_priv"
  elif [ "${GROUP_COUNTS[$g]}" = 0 ]; then
    echo "$IDX) $g（0 仓，清单获取失败）"
  else
    echo "$IDX) $g（${GROUP_COUNTS[$g]} 仓）"
  fi
done
else
  echo "输入：1 5 9 / 1,5,9 / all（仅公开组）/ 回车=退出"; echo "格式: 编号) 组名  仓数  体积MB  可见性  镜像  私有仓说明"; echo "说明: 下列为镜像桶（还原单元）；「含 N 私有仓」= groups 已归 private 的仓按所在桶加密还原，非未归组"; _IDX=0
  if [ -s "$MENU_TSV" ]; then
    while IFS=$'\t' read -r _mg _mc _ms _mp _mref _mvis; do
      _IDX=$((_IDX+1))
      _priv="公开组"; [ "${_mp:-0}" != "0" ] && _priv="含 ${_mp} 私有仓"; _mdisp="未知"; [ "${_ms:-0}" != "0" ] && _mdisp="$_ms MB"; _vdis="未知"; [ "$_mvis" = "public" ] && _vdis="public"; [ "$_mvis" = "private" ] && _vdis="private"; printf '%d) %-16s %4s 仓  %8s    %-7s %-46s %s\n' "$_IDX" "$_mg" "$_mc" "$_mdisp" "$_vdis" "${_mref:-}" "$_priv"
    done < "$MENU_TSV"
  elif [ -s "$TOOLS_DIR/.groups.txt" ]; then
    while read -r _mg; do
      _IDX=$((_IDX+1)); printf '%d) %s\n' "$_IDX" "$_mg"
    done < "$TOOLS_DIR/.groups.txt"
  fi
  while :; do
    ask "选择组编号: " picks; [ -z "$picks" ] && { echo "退出。"; exit 0; }
    if [ "$picks" = "all" ] || [ "$picks" = "ALL" ]; then
      picks="$(awk -F'\t' '$4==0{print NR}' "$MENU_TSV" | paste -sd' ' -)"; [ -n "$picks" ] || { echo "没有可选公开组"; continue; }
      echo "all → 仅公开组：$(awk -F'\t' '$4==0{printf "%s,", $1}' "$MENU_TSV" | sed 's/,$//')"
    fi
    _pn="$(printf '%s' "$picks" | tr ',' ' ')"; _GROUPS_SRC="$MENU_TSV"; [ -s "$MENU_TSV" ] || _GROUPS_SRC="$TOOLS_DIR/.groups.txt"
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
_ORCH="$CODE_DIR/pool_orchestrator.py"
[ -f "$_ORCH" ] || _ORCH="$TOOLS_DIR/pool_orchestrator.py"
[ -f "$_ORCH" ] || _ORCH="tools/consume/pool_orchestrator.py"
GROUP_CSV=$(IFS=,; echo "${SELECTED[*]}")
mkdir -p "$LANDING_ROOT"
MIRROR_ROOT_ABS="$(cd "$LANDING_ROOT" && pwd)"
# F-99h 旧版落位检测与增量迁移：manifests.git 种子 default.xml 在仓库根（旧结构）→
# 提示并增量刷新到新结构（fetch 真 manifests.git 更新分支内容；不删除任何既有裸仓/镜像）
_SEED_MREF="$MIRROR_ROOT_ABS/manifests.git"
if [ -d "$_SEED_MREF" ] && ! git -C "$_SEED_MREF" cat-file -e "main:manifests/default.xml" 2>/dev/null; then
  echo "检测到旧版落位（manifests.git 种子结构与当前脚本不一致：default.xml 在仓库根，缺 manifests/ 子目录）"
  echo "将增量更新清单结构（不删除既有镜像仓）…"
  if [ "$OFFLINE" = 1 ]; then :; elif git -C "$_SEED_MREF" fetch -q --prune https://github.com/zeek-zhao/manifests.git '+refs/heads/*:refs/heads/*' 2>/dev/null &&
     git -C "$_SEED_MREF" cat-file -e "main:manifests/default.xml" 2>/dev/null; then
    echo "清单结构已刷新为新结构（既有镜像未动）。"
  else
    echo "警告: 清单结构刷新失败（GitHub 暂不可达），旧种子保留在 $_SEED_MREF（未删除，可稍后重跑安装器或 bash $MIRROR_ROOT_ABS/mirror-sync.sh 更新）"
  fi
fi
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
# F-102 ①7 天未同步提醒（只提醒不代跑；报告不存在=首次落位不提醒）：
# mirror-sync.sh 每轮覆写 <mirror根>/pool-sync-report.txt，mtime 即上次同步时间。
if [ -f "$MIRROR_ROOT_ABS/pool-sync-report.txt" ]; then
  _sync_age=$(( $(date +%s) - $(stat -c %Y "$MIRROR_ROOT_ABS/pool-sync-report.txt" 2>/dev/null || echo 0) ))
  if [ "$_sync_age" -gt 604800 ]; then
    echo "提示: 镜像上次同步为 $(date -d @"$(stat -c %Y "$MIRROR_ROOT_ABS/pool-sync-report.txt")" '+%Y-%m-%d %H:%M')（超过 7 天），建议先执行: bash $MIRROR_ROOT_ABS/mirror-sync.sh --repos-only"
  fi
fi
if [ "$CONFIG_ONLY" = 1 ]; then
  _KEYF=""
  for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }; done
  [ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"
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
        ask "私钥目录（回车跳过=执行期将以 rc=6 阻断）: " _keyin; [ -n "$_keyin" ] || break; _kf=$(key_dir_probe "$_keyin" || true)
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
  write_restore_env "$MIRROR_ROOT_ABS/pool-restore.env"; echo "== 配置已生成（configure-only，零下载未还原）: $MIRROR_ROOT_ABS/pool-restore.env =="; echo "下一步（两步工作流）: bash pool-tools/restore-run.sh $MIRROR_ROOT_ABS/pool-restore.env"; exit 0
fi
# ---- plan（零下载）：组/仓/镜像列表/总体积/是否需私钥/落位目录 ----
echo "-- 计划（plan，零下载）--"
if [ "$ASSUME_YES" = 0 ]; then
  python3 "$_ORCH" plan --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" --landing-root "$MIRROR_ROOT_ABS" --text
fi
PUBLISHED_TAGS="$TOOLS_DIR/.published-tags.txt"; GHCR_BASE="$GHCR_BASE" timeout 30 python3 "$CODE_DIR/pool_restore.py" --list-tags > "$PUBLISHED_TAGS" 2>"$TOOLS_DIR/.pubtags.err" || true
if [ ! -s "$PUBLISHED_TAGS" ]; then
  fail 5 "无法从 registry 获取已发布镜像 tag 全集（链路不可达），阻断还原" \
    "下一步：检查网络/ghcr.io 可达性，或重新执行 CI 发布（release-pool.yml）"
fi
_PRECHECK_OK=0; GHCR_BASE="$GHCR_BASE" python3 "$_ORCH" precheck \
  --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" --published-file "$PUBLISHED_TAGS" \
  --tag "$DATE_TAG" \
  > "$TOOLS_DIR/.precheck.json" 2>"$TOOLS_DIR/.precheck.err" || _PRECHECK_OK=$?
if [ "$_PRECHECK_OK" -ne 0 ]; then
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
echo "依赖镜像预检通过（组→仓→image 集合，按桶 has_encrypted 决定是否需要 meta）"; _NEED_KEY=0
for g in "${SELECTED[@]}"; do
  if [ -f "$TOOLS_DIR/.list-$g.txt" ] && grep -q "/ 加密" "$TOOLS_DIR/.list-$g.txt"; then _NEED_KEY=1; break; fi
done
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
  echo "-- 所选组含加密仓，需要 JWE 私钥（≠ GitHub PAT）——只询问一次--"; echo "凭证分层：JWE 私钥(jwe.key/key.txt)=解 ghcr 加密镜像层；GitHub PAT=回推代码用，二者互不可替代（本脚本不询问 PAT）。"
  if [ "$ASSUME_YES" = 1 ]; then
    [ -z "$KEY_FOUND" ] && fail 6 "所选组含加密仓但未提供可用的 JWE 私钥（rc=6）" \
      "请加 --key <file>（私钥文件完整路径）或 --key-dir <dir> 后重试" \
      "JWE 私钥用于解 ghcr 加密层，≠ GitHub PAT"
  elif [ -z "$KEY_FOUND" ]; then
    while :; do
      ask "请输入 key 文件完整路径（回车=回退 pool-restore.env KEY_PATH，仍无则中止）: " _kd
      if [ -z "$_kd" ]; then
        _env_key=""
        for _envf in "$PWD/pool-restore.env" "$TOOLS_DIR/pool-restore.env"; do
          if [ -f "$_envf" ]; then
            _env_key=$(grep -E '^KEY_PATH=' "$_envf" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"')
            [ -n "$_env_key" ] && break
          fi
        done
        if [ -n "$_env_key" ] && [ -f "${_env_key//\\//}" ]; then
          KEY_FOUND=$(key_dir_probe "$_env_key" || true)
          [ -n "$KEY_FOUND" ] || KEY_FOUND="$_env_key"; echo "回退 pool-restore.env KEY_PATH: $KEY_FOUND"
          if ! check_key_pair "$KEY_FOUND"; then exit 2; fi
          echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）"; break
        fi
        fail 6 "所选组含加密仓但未提供 JWE 私钥（rc=6；回退 pool-restore.env KEY_PATH 也未命中）" \
          "请输入私钥文件完整路径（jwe.key / key.txt / 任意 PEM 私钥），或加 --key <file> 重试" \
          "样例：加密仓 zeek-zhao/nas-server.git 无私钥必然解密失败，不允许跳过继续"
      fi
      KEY_FOUND=$(key_dir_probe "$_kd" || true)
      if [ -n "$KEY_FOUND" ]; then
        if ! check_key_pair "$KEY_FOUND"; then exit 2; fi
        echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）"; break
      fi
      echo "该路径未找到有效私钥文件，无效，请重新输入（或回车回退 KEY_PATH）"
    done
  fi
  if [ -z "$KEY_FOUND" ]; then
    fail 6 "所选组含加密仓但未获得可用 JWE 私钥（rc=6）" \
      "请用 --key <file> / --key-dir <dir> 或按提示输入私钥文件完整路径后重试"
  fi
fi
_KEYF=""
for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }; done
[ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"; [ -n "$_KEYF" ] && _KEYF="$(cd "$(dirname "$_KEYF")" 2>/dev/null && pwd)/$(basename "$_KEYF")"; _DECODER_ABS="$(cd "$TOOLS_DIR" 2>/dev/null && pwd)/$CTD"
if [ "$ASSUME_YES" = 0 ]; then
  ask "确认按以上计划执行？[Y/n]: " _confirm
  case "$_confirm" in n|N|no|NO) echo "已取消。"; exit 0 ;; esac
fi
_YESARG=""; [ "$ASSUME_YES" = 1 ] && _YESARG="--yes"  # F-99m：非交互透传 pool_mirror --yes（桶更新默认更新不提问）
set +e; GHCR_BASE="$GHCR_BASE" python3 "$_ORCH" run \
  --groups "$GROUP_CSV" --snapshot "$SNAPSHOT_JSON" \
  --tools-dir "$CODE_DIR" --landing-root "$MIRROR_ROOT_ABS" \
  --key "$_KEYF" --decoder "$_DECODER_ABS" --jobs "$JOBS" --tag "$DATE_TAG" ${_YESARG:+"$_YESARG"} \
  >"$MIRROR_ROOT_ABS/.orch-result.json" 2> >(tee "$MIRROR_ROOT_ABS/.orch.err" >&2)
_orch_rc=$?; sleep 1  # B17/P1-2：等 tee 进程替换的异步写盘完成，防 fail 读 .orch.err 时截断
set -e
if [ "$_orch_rc" -ne 0 ]; then
  if [ "$_orch_rc" -eq 9 ] || grep -q "ENOSPC" "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null; then
    fail 7 "落位失败：磁盘空间不足（rc=9，非网络/密钥问题）——已落位仓会自动续做" \
      "当前磁盘（df -h）：$(df -h "$MIRROR_ROOT_ABS" 2>/dev/null | tail -1)" \
      "处置：换大盘目录重跑（安装器选自定义落位目录），或清理空间后重跑；" \
      "原始错误（.orch.err 末 8 行）：$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
  fi
  if [ "$_orch_rc" -eq 10 ]; then
    fail 7 "构建/落位尺寸约束违规（rc=10）：单仓实测超过上限或 big-* 桶含多仓" \
      "处置：在 Excel image 列把超限仓写成 big-<仓名>（唯一例外桶，仅 1 仓）后重新生成快照；" \
      "或把该仓从池中移出。阈值见 config/config.yaml thresholds.repo_max_gb（默认 8GB）。" \
      "原始错误（.orch.err 末 8 行）：$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
  fi
  fail 7 "orchestrator plan→apply→verify 未通过（落位/校验失败，rc=$_orch_rc；未写清单，磁盘无脏清单）" \
    "原始错误（.orch.err 末 8 行）：" \
    "$(tail -8 "$MIRROR_ROOT_ABS/.orch.err" 2>/dev/null)"
fi
echo "== 落位完成：${#SELECTED[@]} 组 plan→apply→verify 通过（verify 已 stat 磁盘）=="; echo "== 完成：${#SELECTED[@]} 组 plan→apply→verify 全部通过 =="; echo ""; echo "落位目录: $MIRROR_ROOT_ABS/（裸仓真身 <owner>/<repo>.git，origin 唯一键）"; _MBRANCH="main"
pool_groups_merge() {  # $1=文件路径  $2=逗号分隔组列表
  local _f="$1" _csv="$2" _all=""; [ -f "$_f" ] && _all="$(sed 's/^[[:space:]]*//;s/[[:space:]]*$//' "$_f" | grep -v '^$' | paste -sd, -)"; local _union="$(
    printf '%s,%s' "$_all" "$_csv" | tr ',' '\n' \
      | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | grep -v '^$' | sort -u | paste -sd, -)"; printf '%s\n' "$_union" | tr ',' '\n' > "$_f"
}
pool_groups_merge "$MIRROR_ROOT_ABS/pool-groups.txt" "$GROUP_CSV"; MREF="$MIRROR_ROOT_ABS/manifests.git"; _BUNDLE="$TOOLS_DIR/manifests.bundle"
if [ ! -d "$MREF" ]; then
  if [ -f "$_BUNDLE" ]; then
    git init -q --bare "$MREF" &&
      git -C "$MREF" fetch -q "$_BUNDLE" 'refs/heads/*:refs/heads/*' 2>/dev/null || true
  fi
  [ -d "$MREF" ] ||
    git clone -q --mirror https://github.com/zeek-zhao/manifests.git "$MREF" 2>/dev/null || true
fi
if [ "$OFFLINE" != 1 ] && [ -d "$MREF" ]; then
  # F-99m 下载透明化：manifests.git 增量 fetch 显式 DL_START/DL_DONE 行；失败附镜像前缀排障 hint（不影响沿用本地数据）
  echo "DL_START manifests.git https://github.com/zeek-zhao/manifests.git（fetch --prune 增量）"
  _mf_rc=0; git -C "$MREF" fetch --prune https://github.com/zeek-zhao/manifests.git '+refs/heads/*:refs/heads/*' >"$MIRROR_ROOT_ABS/.mfetch.log" 2>&1 || _mf_rc=$?
  tail -2 "$MIRROR_ROOT_ABS/.mfetch.log" 2>/dev/null || true
  if [ "$_mf_rc" -eq 0 ]; then
    echo "DL_DONE manifests.git（增量 fetch 完成）"; echo "manifests 本地镜像已就绪并更新: $MREF"
  else
    echo "DL_DONE manifests.git 失败（直连 GitHub 超时？可配置仓库镜像前缀后重跑，见 GUIDE §6；本轮沿用本地数据，不影响检出）" >&2
    echo "manifests 本地镜像就绪（GitHub 暂不可达，沿用本地数据）: $MREF"
  fi
elif [ -d "$MREF" ]; then
  echo "manifests 本地镜像就绪（GitHub 暂不可达，沿用本地数据）: $MREF"
else
  echo "警告: manifests 本地镜像不可用，checkout.sh 将回退 https 直连真仓"
fi
echo "组清单（累积并集，只增不减）: $(tr '\n' ',' < "$MIRROR_ROOT_ABS/pool-groups.txt" | sed 's/,$//') → $MIRROR_ROOT_ABS/pool-groups.txt"; echo "① 初次检出（推荐封装脚本，自动切默认分支）: bash $MIRROR_ROOT_ABS/checkout.sh <目标目录>"; echo "   附录（等价裸命令，本地镜像 file:// 为主）: repo init -u file://$MIRROR_ROOT_ABS/manifests.git -b $_MBRANCH -m manifests/default.xml --reference=$MIRROR_ROOT_ABS/ --no-clone-bundle && repo sync -j4；清单镜像缺失时等价回退: repo init -u https://github.com/zeek-zhao/manifests.git -b $_MBRANCH -m manifests/default.xml --reference=$MIRROR_ROOT_ABS/ --no-clone-bundle && repo sync -j4"; echo "② 更新镜像: bash $MIRROR_ROOT_ABS/mirror-sync.sh；更新已有工作区: bash $MIRROR_ROOT_ABS/checkout.sh <工作区>（repo sync 到新钉 revision 并自动切分支）"; echo "③ 代理: bash $TOOLS_DIR/github-proxy-config.sh set"
echo "   附录（裸 git 更新）: cd <工作区> && repo sync -j4    # 真仓 default.xml 更新后 sync 即得新仓（-g 并集见 pool-groups.txt）"
if [ "${SKIP_PRIVATE:-0}" -gt 0 ]; then
  echo "未还原（$SKIP_PRIVATE 仓缺私钥，已跳过加密仓）"
fi
echo "提示: repo 在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录使用 file://"
if [ -n "${REPO_URL:-}" ]; then
  echo "提示: repo 源码走本地 mirror（REPO_URL=$REPO_URL）；检出建议加 --reference=$MIRROR_ROOT_ABS/ 加速"
else
  echo "提示: 首次 repo init 需下载 repo 源码；国内请 export REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo（storage.googleapis.com 墙外时用清华镜像）"
fi
echo "提示: 私有仓拉取/回推统一走 gh token（export GH_TOKEN=<PAT> 后运行本安装器与 repo sync；本机无需 ssh key）"; echo "单仓也可直接: git clone file://$MIRROR_ROOT_ABS/<owner>/<仓>.git"; echo "回推远端: cd <仓> && git remote set-url origin https://github.com/<owner>/<仓>.git && git push"; echo "更新 mirror: 重新运行本安装器（已落位仓自动复用，增量补齐新仓/新提交）"; echo "完成。落位产物: $MIRROR_ROOT_ABS/<owner>/<仓>.git；编排结果: $TOOLS_DIR/.orch-result.json"
write_restore_env "$MIRROR_ROOT_ABS/pool-restore.env"; echo "已生成: $MIRROR_ROOT_ABS/pool-restore.env（两阶段配置：编辑 POOL_GROUPS 后用 restore-run.sh 批量落位）"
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
  esac; export REPO_URL="file://$REPO_LAUNCH_MIRROR"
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
# F-99e：git URL 前缀重写已下线——github 代理统一用全局 insteadOf：
#   bash pool-tools/github-proxy-config.sh set <host> <key>   （或 unset/status）
# 代理/直连均不改写任何仓库 URL；本脚本仅保留 GH_TOKEN 认证注入。
return 0 2>/dev/null || true
ENVEOF
cat > "$MIRROR_ROOT_ABS/checkout.sh" <<CKEOF
#!/usr/bin/env bash
# 由 pool-installer.sh 自动生成（F-96）：
#   repo init -u https://github.com/zeek-zhao/manifests.git -b <branch> -m manifests/default.xml -g <组列表> --reference=<mirror>
# 组策略：-g 只同步选中组；组列表来自 pool-groups.txt（多次安装累积并集，只增不减）。
# 本地优先：fetch 保持 https://github.com/，--reference（git alternates）让对象先查
# 本地 mirror；镜像缺失的仓自动回退网络拉取——无需任何本地/远程切换处理。
set -euo pipefail
_CK_T0=\$SECONDS
MIRROR_ROOT="$MIRROR_ROOT_ABS"
BRANCH="$_MBRANCH"
GROUP_CSV="$GROUP_CSV"
DEST="\${1:-./workspace}"
_CHK_SRC="\${BASH_SOURCE[0]}"; case "\$_CHK_SRC" in /*) ;; *) _CHK_SRC="\$PWD/\$_CHK_SRC";; esac
_DEST_ABS="\$DEST"; case "\$_DEST_ABS" in /*) ;; *) _DEST_ABS="\$PWD/\$_DEST_ABS";; esac
source "\$MIRROR_ROOT/repo-env.sh"
mkdir -p "\$DEST" && cd "\$DEST"
# F-97 组名净化：pool-groups.txt 逐行取首个字段（cut -f1，兼容历史 TSV 行），
# 只保留合法组名（字母开头，字母/数字/点/横线/下划线），纯数字序号等垃圾条目
# 跳过并告警——合法组仍只增不减，坏条目不再流进 repo -g。
_SYNC_GROUPS=()
GF="\$MIRROR_ROOT/pool-groups.txt"
if [ -f "\$GF" ]; then
  while IFS= read -r _raw; do
    _g="\$(printf '%s' "\$_raw" | cut -f1 | tr -d '[:space:]')"
    [ -n "\$_g" ] || continue
    case "\$_g" in
      *[!A-Za-z0-9._-]*|[0-9]*|-*|.*)
        # 数字开头=历史序号垃圾；横线/点开头与含非法字符均不可能是组名
        echo "跳过无效组条目（组名净化：数字序号/非法字符）: \$_raw" >&2; continue ;;
    esac
    _SYNC_GROUPS+=("\$_g")
  done < "\$GF"
fi
if [ \${#_SYNC_GROUPS[@]} -eq 0 ]; then
  if [ -n "\$GROUP_CSV" ] && printf '%s' "\$GROUP_CSV" | grep -qE '^[A-Za-z][A-Za-z0-9._-]*(,[A-Za-z][A-Za-z0-9._-]*)*$'; then
    IFS=',' read -ra _SYNC_GROUPS <<< "\$GROUP_CSV"
  else
    echo "错误: \$GF 中无有效组名（仅数字序号等历史垃圾），请重新运行安装器选组后再执行本脚本" >&2
    exit 2
  fi
fi
GROUP_ARG="\$(IFS=,; echo "\${_SYNC_GROUPS[*]}")"
# F-97 清单源：本地 manifests.git 镜像优先（离线/直连不稳定可用），缺失回退 https 真仓
MURL="https://github.com/zeek-zhao/manifests.git"
if [ -d "\$MIRROR_ROOT/manifests.git" ]; then
  MURL="\$MIRROR_ROOT/manifests.git"
  echo "清单源: 本地镜像 manifests.git（结构自检通过；GitHub 直连不稳定时的离线兜底）"
else
  echo "清单源: https 真仓（本地镜像缺失，回退直连）"
fi
echo "checkout.sh（F-99h；安装器镜像 $IMAGE 版本 $VERSION 生成于 $(date '+%Y-%m-%d %H:%M:%S')）"
echo "脚本来源: \$_CHK_SRC；清单分支: \$BRANCH"
echo "同步分组: \$GROUP_ARG（组清单: \$GF，累积并集只增不减）"
# F-99h init 前自检：清单源里 manifests/default.xml 是否存在
# （旧版落位的种子把 default.xml 放在仓库根 → 提前给结构化报错而不是裸 fatal）
_MANIFEST_OK=1
if [ -d "\$MIRROR_ROOT/manifests.git" ]; then
  git -C "\$MIRROR_ROOT/manifests.git" cat-file -e "\$BRANCH:manifests/default.xml" 2>/dev/null || _MANIFEST_OK=0
fi
if [ "\$_MANIFEST_OK" -eq 0 ]; then
  {
    echo "== 原因分析 =="
    echo "本地清单镜像 \$MIRROR_ROOT/manifests.git 的 \$BRANCH 分支里没有 manifests/default.xml"
    echo "（旧版落位的种子把 default.xml 放在仓库根，清单结构与当前脚本版本不一致）。"
    echo "== 建议动作（任选其一）=="
    echo "1) 重新运行安装器更新落位产物（不删除既有镜像仓）: bash \$MIRROR_ROOT/pool-tools/pool-installer.sh --group <组列表> --yes"
    echo "2) 刷新本地清单镜像到新结构后重跑本脚本: bash \$MIRROR_ROOT/mirror-sync.sh"
  } >&2
  exit 3
fi
# F-106 repo --reference 兼容链接：repo 按 <reference>/<manifest-name>.git 找本地镜像仓
# （manifest name 带 .git → 找 <owner>/<repo>.git.git）。落位目录保持 <repo>.git 干净命名，
# 此处幂等补建同名符号链接（已存在则跳过），检出端协商本地对象零重复下载的关键。
( cd "\$MIRROR_ROOT" && find . -maxdepth 3 -type d -name '*.git' | while read -r _g; do
    case "\$_g" in *.git.git|./manifests.git) continue ;; esac
    [ -e "\$_g.git" ] || ln -s "\$(basename "\$_g")" "\$_g.git"
  done )
if ! repo init -u "\$MURL" -b "\$BRANCH" \
  -m "manifests/default.xml" -g "\$GROUP_ARG" --reference="\$MIRROR_ROOT/" --no-clone-bundle; then
  {
    echo "== 原因分析 =="
    echo "repo init 失败。常见原因："
    echo "- 本地清单镜像结构与当前脚本版本不一致（旧版落位）→ 重新运行安装器更新落位产物，或 bash \$MIRROR_ROOT/mirror-sync.sh 刷新 manifests.git；"
    echo "- 网络不可达（清单源回退 https 直连时）→ bash \$MIRROR_ROOT/pool-tools/github-proxy-config.sh set 配置代理后重试。"
    echo "== 建议动作 =="
    echo "按上述对应项处理后重跑: bash \$_CHK_SRC <工作区>"
  } >&2
  exit 3
fi
# F-99n：检出前不动任何文件系统（预创建 PO 目录会破坏 repo 的 init/clone 流程，
# 真机实证）；alternates 修复与协商 refs 预置在 sync 后执行（见下方 PY99N 块）。
if ! repo sync -j4; then
  echo "== 原因分析 == repo sync 失败：多为网络超时或镜像缺仓回退失败；建议 bash \$MIRROR_ROOT/mirror-sync.sh 更新镜像后重跑: bash \$_CHK_SRC <工作区>" >&2
  exit 3
fi
# F-99n：alternates 修复 + 协商 refs 预置（sync 后执行）。
# repo 自写的 alternates 是死指针：<mirror>/<name>.git.git/objects（name 已含 .git，
# repo 又追加 .git）——真身是 <mirror>/<name>/objects。这里逐仓追加正确真身行
# （不删 repo 原行，git 会忽略不存在的路径）；并向 projects/<path>.git 预置
# refs/mirror-seed/head（对象经 alternates 链可达）→ 下次 fetch 协商把镜像提交
# 当本地 have，重跑 sync 流量从 ~29MB/仓 降到 MB 级（github_https/gitee_https/
# gitlab_https 通用，-j 并发兼容）。.repo/manifests 与 .repo/repo 自身跳过；
# 镜像缺仓跳过（走网络回退）。本块只新增/追加，不删除任何对象。
_ALT_SEED="\$_DEST_ABS/.repo/mirror-hit.txt"
python3 - "\$MIRROR_ROOT" "\$_DEST_ABS" "\$_ALT_SEED" <<'PY99N'
import os, sys
import xml.etree.ElementTree as ET
mirror, root, seedf = sys.argv[1], sys.argv[2], sys.argv[3]
mroot = os.path.join(root, '.repo', 'manifests')
seen = set(); projects = []
def parse(path):
    if path in seen: return
    seen.add(path)
    try: tree = ET.parse(path)
    except Exception: return
    for el in tree.getroot().iter():
        tag = el.tag.rsplit('}', 1)[-1]
        if tag == 'include' and el.get('name'):
            nm = el.get('name')
            for cand in (os.path.join(mroot, nm), os.path.join(os.path.dirname(path), nm)):
                if os.path.isfile(cand): parse(cand); break
        elif tag == 'project' and el.get('name'):
            name = el.get('name'); pattr = el.get('path') or name
            if name not in [p[0] for p in projects]: projects.append((name, pattr))
parse(os.path.join(mroot, 'manifests', 'default.xml'))
import subprocess as sp
ok = 0
with open(seedf, 'w', encoding='utf-8') as fh:
    for (name, pattr) in projects:
        if name in ('manifests', 'repo') or '/' not in name: continue
        obj = os.path.join(mirror, name, 'objects')
        head = ''
        if os.path.isdir(obj):
            try:
                po = os.path.join(root, '.repo', 'project-objects', name + '.git')
                if os.path.isdir(po):
                    os.makedirs(os.path.join(po, 'objects', 'info'), exist_ok=True)
                    alt = os.path.join(po, 'objects', 'info', 'alternates')
                    old = open(alt, encoding='utf-8').read() if os.path.exists(alt) else ''
                    if obj not in old.splitlines():
                        open(alt, 'a', encoding='utf-8').write(obj + '\n')
                pg = os.path.join(root, '.repo', 'projects', pattr + '.git')
                if os.path.isdir(pg):
                    os.makedirs(os.path.join(pg, 'refs', 'mirror-seed'), exist_ok=True)
                    try:
                        head = sp.check_output(['git', '--git-dir', os.path.join(mirror, name), 'rev-parse', 'HEAD'], stderr=sp.DEVNULL).decode().strip()
                    except Exception:
                        head = ''
                    if head:
                        open(os.path.join(pg, 'refs', 'mirror-seed', 'head'), 'w', encoding='utf-8').write(head + '\n')
                else:
                    head = ''
                if os.path.isdir(po) or head: ok += 1
            except OSError as exc:
                print('warn: alternates/refs 预置失败 %s: %s' % (name, exc), file=sys.stderr)
        fh.write('%s\t%s\t%s\n' % (name, pattr, head or '-'))
print('alternates 修复与协商 refs 预置: %d 仓（对象本地命中；重跑 sync 近零流量）' % ok)
# F-101: alternates 相对路径化——把刚写的绝对路径行改写为相对 alternates 文件
# 所在目录的 relpath。mirror 与工作区整目录一起搬家后相对引用仍成立（宿主路径
# 环境变化的实证场景）；repo 自写的死指针行目标不存在 → 保留原绝对行（git 忽略）。
rcnt = 0
for (name, pattr) in projects:
    alt = os.path.join(root, '.repo', 'project-objects', name + '.git', 'objects', 'info', 'alternates')
    if not os.path.isfile(alt): continue
    adir = os.path.dirname(alt)
    lines = open(alt, encoding='utf-8').read().splitlines()
    out = []; changed = False
    for ln in lines:
        if ln and os.path.isabs(ln):
            rel = os.path.relpath(ln, adir)
            if os.path.isdir(os.path.normpath(os.path.join(adir, rel))):
                if not changed: print('debug: alternates 相对化 %s: %s -> %s' % (name, ln, rel))
                out.append(rel); changed = True; continue
            if ln.startswith(mirror):
                print('warn: alternates 行目标不存在（保留原绝对行）: %s' % ln, file=sys.stderr)
        out.append(ln)
    if changed:
        open(alt, 'w', encoding='utf-8').write('\n'.join(out) + '\n'); rcnt += 1
print('alternates 相对路径化: %d 仓（相对 alternates 文件所在目录解析；镜像与工作区整目录搬家仍有效）' % rcnt)
PY99N
# F-99e：sync 后自动把各仓切到默认分支（dest-branch → origin/HEAD → master/main），
# repo sync 的 detached HEAD 只是一次性钉 revision；切上分支后即可正常 git pull。
# F-99f：checkout-branch.sh 查找序（用户真机踩到只在 pool-tools/ 有）：
# ① checkout.sh 同目录 ② 同目录 pool-tools/ ③ kit 工具目录（生成期绝对路径）→ 都没有才提示并列出已查路径
_CB_SELF="\$(dirname "\$_CHK_SRC")"
_CB_LIST=("\$_CB_SELF/checkout-branch.sh" "\$_CB_SELF/pool-tools/checkout-branch.sh" "__KIT_TOOLS__/checkout-branch.sh")
_CB=""
for _c in "\${_CB_LIST[@]}"; do if [ -f "\$_c" ]; then _CB="\$_c"; break; fi; done
if [ -n "\$_CB" ]; then
  _DEST_OK="\$_DEST_ABS" && bash "\$_CB" "\$_DEST_OK" || echo "警告: checkout-branch 有仓未切上分支（明细见上），可单独重跑: bash \$_CB <工作区根>" >&2
else
  echo "提示: 未找到 checkout-branch.sh，已查: \${_CB_LIST[*]}（跳过自动切分支）；需要开发请手动运行 repo start 或: bash pool-tools/checkout-branch.sh <工作区根>" >&2
fi
# F-99n：检出统计块——逐仓对象来源（alternates 文件存在且指向 MIRROR=本地对象，
# 否则=网络回退）+ 仓数 + .repo 体积 + 耗时
_CK_TOTAL=0; _CK_LOCAL=0; _CK_ROWS=""
while IFS=\$'\t' read -r _mn _mp _mh; do
  # 只统计本次真正 sync 的仓（projects/<path>.git 已存在）；未同步组仓不计
  [ -d "\$_DEST_ABS/.repo/projects/\$_mp.git" ] || continue
  _CK_TOTAL=\$((_CK_TOTAL+1))
  _altf="\$_DEST_ABS/.repo/project-objects/\$_mn.git/objects/info/alternates"
  _alt_hit=""
  # F-101 后 alternates 行为相对路径（相对 alternates 文件所在目录解析），
  # 逐行解析并以「解析后目录存在」判定本地命中（兼容旧的绝对路径行）。
  if [ -f "\$_altf" ]; then
    while IFS= read -r _al; do
      [ -n "\$_al" ] || continue
      case "\$_al" in /*) ;; *) _al="\$(dirname "\$_altf")/\$_al" ;; esac
      if [ -d "\$_al" ]; then _alt_hit="\$_al"; break; fi
    done < "\$_altf"
  fi
  if [ -n "\$_alt_hit" ] && [ -d "\$_alt_hit" ]; then
    _CK_LOCAL=\$((_CK_LOCAL+1)); _CK_ROWS="\$_CK_ROWS  OK \$_mn [本地对象]\n"
  else
    _CK_ROWS="\$_CK_ROWS  OK \$_mn [网络回退]\n"
  fi
done < "\$_ALT_SEED"
_REPO_DU="\$(du -sh "\$_DEST_ABS/.repo" 2>/dev/null | cut -f1 || echo ?)"
printf '%b' "\$_CK_ROWS"
echo "【检出统计】仓数 \$_CK_TOTAL（本地对象命中 \$_CK_LOCAL / 网络回退 \$((_CK_TOTAL-_CK_LOCAL))）；.repo 体积 \$_REPO_DU；耗时 \$((SECONDS-_CK_T0))s；自查: cat .repo/project-objects/*/*.git.git/objects/info/alternates"
echo "检出完成: \$DEST（-g 分组同步；清单源本地镜像优先；对象本地 mirror 优先，镜像缺仓自动回退 https；已自动切默认分支）"
CKEOF
sed -i "s|__KIT_TOOLS__|$TOOLS_DIR|" "$MIRROR_ROOT_ABS/checkout.sh"; _INST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cp -f "$_INST_DIR/checkout-branch.sh" "$MIRROR_ROOT_ABS/checkout-branch.sh" 2>/dev/null; chmod +x "$MIRROR_ROOT_ABS/checkout.sh"; echo "已生成: $MIRROR_ROOT_ABS/repo-env.sh（新 shell 先 source 它，repo 即用本地源）"; echo "已生成: $MIRROR_ROOT_ABS/checkout.sh（一键检出: $MIRROR_ROOT_ABS/checkout.sh <目标目录>）"; echo "提示: repo 在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录使用 file://"
if [ -n "${REPO_URL:-}" ]; then
  echo "提示: repo 源码走本地 mirror（REPO_URL=$REPO_URL，已写入 repo-env.sh）；检出建议加 --reference=$MIRROR_ROOT_ABS/ 加速"
else
  echo "提示: 首次 repo init 需下载 repo 源码；国内请 export REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo（storage.googleapis.com 墙外时用清华镜像）"
fi
echo "提示: manifest 清单源=本地 manifests.git 镜像优先（离线兜底），缺失回退 https 真仓；--reference 走本地 mirror 对象优先，缺仓自动回退网络"