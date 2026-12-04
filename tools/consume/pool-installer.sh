#!/usr/bin/env bash
# pool-installer.sh — 镜像池独立安装器启动器（零仓库克隆；TSK-20261129-022 / B4）
# 依赖：bash + curl + python3（落位另需 git）；kit 解包统一走 kit_pull.py（registry HTTP API）。
# B4：本脚本降为启动器（bootstrap + 参数透传）；业务逻辑 plan→apply→verify 在 pool_orchestrator.py。
# 完整用法见 -h / --help（与 docs/GUIDE-restore-oneclick 命令示例一致）。
# T2：installer 不暴露 --repos（整组还原）；底层 pool_restore/pool_mirror 仍保留 --repo/--repos 供 CI/脚本直调。
set -euo pipefail
# unbound 兜底（M25-01：外部可选变量统一默认值，禁裸引用）
JWE_KEY="${JWE_KEY:-}"
POOL_KEY_DIR="${POOL_KEY_DIR:-}"
KEY_DIR_ARG="${KEY_DIR_ARG:-}"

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
MIRROR="" DATE_TAG="" LIST_ONLY=0 ASSUME_YES=0 FORCE=0 GROUP_ARG="" REPOS_ARG="" TOOLS_DIR="./pool-tools"
PKG="kit"; CTD="ctd-decoder"; KIT_REF=""
# B4：dry-run / plan-only 相关状态（计划阶段零下载）
DRY_RUN=0 PLAN_ONLY=0 SNAPSHOT_ARG=""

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
  --group <g[,g...]>      选择组（多组逗号分隔；非交互模式必填）
  --snapshot <file>       指定本地快照 JSON（默认用 kit 内 manifests-excel-snapshot.json）
  --key-dir <dir>         JWE 私钥目录/文件路径（jwe.key 或 key.txt）
  --mirror <prefix>       镜像代理前缀（registry API 前缀）
  --date <YYYYMMDD>       池镜像日期 tag
  --kit-ref <ref>         指定 kit 镜像引用（默认 :kit）
  --yes                   非交互模式（需配合 --group）
  --force                 强制重取工具包

示例:
  bash pool-installer.sh --dry-run --group robot,vue
  bash pool-installer.sh --group smoke --yes
  bash pool-installer.sh --list-only
  bash pool-installer.sh --key-dir ~/.secrets --force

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
  --mirror) MIRROR="$2"; shift;; --date) DATE_TAG="$2"; shift;; --yes) ASSUME_YES=1;;
  --force) FORCE=1;; --key-dir) KEY_DIR_ARG="$2"; shift;; --kit-ref) KIT_REF="$2"; shift;; --version) echo "pool-installer $VERSION"; exit 0;;
  *) echo "未知参数: $1"; exit 2;; esac; shift; done

# B4.3：stdin EOF 友好——非 TTY 且未进入任何非交互模式（--yes/--group/--list-only/dry-run）时，
# 打印用法并 exit 0；绝不再落到逐组 key 弹窗制造“密钥路径无效”假提示。
if [ ! -t 0 ] && [ "$ASSUME_YES" = 0 ] && [ "$LIST_ONLY" = 0 ] && [ "$PLAN_ONLY" = 0 ] && [ -z "$GROUP_ARG" ]; then
  usage
  exit 0
fi

# B4.2：计划阶段零下载——--dry-run/--plan-only 直接调 pool_orchestrator plan 后退出。
# 不拉 kit、不联网、不下载；同时输出组数/仓数/所需镜像与体积/是否需私钥/落位目录。
# --list-only/--dry-run 不受“非交互必须 --group”校验拦截（B4.4）。
if [ "$PLAN_ONLY" = 1 ]; then
  _orch=""; _snap=""
  for _candidate in "$_SELF_DIR/pool_orchestrator.py" "$TOOLS_DIR/pool_orchestrator.py" "tools/consume/pool_orchestrator.py"; do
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
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$TOOLS_DIR/mirror" --text
  else
    python3 "$_orch" plan --groups "$_groups" --snapshot "$_snap" --landing-root "$TOOLS_DIR/mirror"
  fi
  exit 0
fi

# B4.3：所有交互 read 统一走本 helper——stdin EOF（pty/CI 未输入）时打印用法并 exit 0。
ask() {  # $1=提示语  $2=变量名 → 成功回填变量；EOF → usage + exit 0
  if ! read -rp "$1" "$2"; then
    echo >&2
    usage
    exit 0
  fi
}

echo "== [1/6] 环境自检 =="
# kit 解包统一走 kit_pull.py（registry HTTP API），curl/python3 必需。
# git 仅落位裸仓需要，缺时提示但不阻断早期流程。
for c in curl python3; do
  command -v "$c" >/dev/null || { echo "缺少依赖: $c（必需）"; exit 1; }
done
command -v git >/dev/null || echo "提示: 未找到 git（仅本地 mirror 落位需要，可稍后安装）"
echo "OK: curl/python3（kit 解包走 registry API）"

# 密钥环节（M27 目录化：只读引用用户给的目录，不复制不移动）
# K-3：探测函数保留在此，但“是否询问 JWE 私钥”后移到选组之后——仅当还原范围含加密仓时才问。
key_dir_probe() {  # $1=目录或密钥文件路径（Windows 反斜杠自动归一）→ 命中则 echo 密钥所在目录
  local p="${1//\\//}"
  [ -n "$p" ] || return 1
  if [ -f "$p" ]; then
    case "$(basename "$p")" in jwe.key|key.txt) dirname "$p"; return 0;; *) return 1;; esac
  fi
  { [ -f "$p/jwe.key" ] || [ -f "$p/key.txt" ]; } && { echo "$p"; return 0; }
  return 1
}
KEY_FOUND=""
# K-3/K-5：key 询问后移到选组之后——仅还原范围含加密仓时才问，交互模式必问完整路径（空输入重问）。
# JWE 私钥（还原 ghcr 加密层）与 GitHub PAT（拉取私有包/克隆 manifest/回推）是两类不同凭证，分层处理。
# --key-dir 给了就先探测（不询问）；交互询问推迟到 [5/6] 选组完成且确有加密仓时。
if [ -n "$KEY_DIR_ARG" ]; then
  KEY_FOUND=$(key_dir_probe "$KEY_DIR_ARG" || true)
  [ -n "$KEY_FOUND" ] || { echo "错误：--key-dir 指定路径未找到 jwe.key / key.txt"; exit 1; }
fi

echo "== [2/6] 代理配置 =="
probe() { local c; c=$(curl -sm 8 -o /dev/null -w "%{http_code}" "${1:-https://ghcr.io}/v2/" 2>/dev/null); [ "$c" = 200 ] || [ "$c" = 401 ]; }
echo "可选连接方式："
echo "  0) 直连 ghcr.io（推荐）"
i=1; for c in "${MIRROR_CANDIDATES[@]}"; do echo "  $i) 镜像代理 ${c%%:*}  ${c#*:}（registry API 前缀）"; i=$((i+1)); done
if probe ""; then echo "  （探测: ghcr.io 直连可用）"; else echo "  （探测: ghcr.io 直连失败，建议选代理）"; fi
# K-3：非交互模式必须给 --group；--key-dir 可选（全 public 组无需 JWE 私钥，缺 key 只跳过加密仓）。
# B4.4：--list-only 不被组校验拦截——它只需列组，无需 --group。
if [ "$ASSUME_YES" = 1 ] && [ "$LIST_ONLY" = 0 ] && [ -z "$GROUP_ARG" ]; then
  echo "非交互模式需要 --group（--key-dir 可选，全公开仓无需密钥）" >&2; exit 1
fi
if [ "$ASSUME_YES" = 1 ] || [ "$LIST_ONLY" = 1 ]; then
  echo "非交互模式：直连 ghcr.io（--key-dir 未给则仅还原公开仓）"
  pick=0
else
while :; do
  ask "选择连接方式编号（0=直连）: " pick
  case "$pick" in "") echo "不能为空，请重新输入"; continue ;; *[!0-9]*) echo "无效编号「$pick」，请重新输入"; continue ;; esac
  [ "$pick" -le "${#MIRROR_CANDIDATES[@]}" ] || { echo "编号超范围，请重新输入"; continue; }
  break
done
if [ "$pick" = 0 ]; then
  MIRROR=""
  echo "当前模式: 直连 ghcr.io"
else
  MIRROR="${MIRROR_CANDIDATES[$((pick-1))]%%:*}"
  echo "当前镜像源: $MIRROR（registry API 经 GHCR_BASE 走代理）"
fi
fi
# kit 与还原链统一走 registry API；GHCR_BASE 为唯一代理注入点。
# 选择代理时设 GHCR_BASE=https://<mirror>（直连为默认，可选代理走镜像站）。
export GHCR_BASE="${GHCR_BASE:-https://ghcr.io}"
if [ -n "$MIRROR" ] && [ "${GHCR_BASE}" = "https://ghcr.io" ]; then
  export GHCR_BASE="https://$MIRROR"
fi
# kit 镜像短名（O2：从 pool_config.IMAGE_REPO 派生，不再写死 owner/host）
PULL_REF="$IMAGE"

echo "== [3/6] 拉取工具包并解出 =="
# kit 默认拉固定 tag :kit（CI sync 最新稳定版）；--date 仅作用于池镜像 tag（M31：默认最新功能）
IMG_REF="${KIT_REF:-${PULL_REF}:kit}"
# 完整性校验（M26-01：关键文件缺失自动降级强制重取；M26-02：复用时 checksums 仅警告）
# C-1：kit 打包清单以 config.yaml(kit.files) 为权威源；kit 脱离仓库运行时回退内嵌默认。
KIT_FILES="pool_restore.py pool_mirror.py pool_installer.py pool-installer.sh ctd-decoder README.txt checksums.txt"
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
[ -n "$_kit_from_yaml" ] && KIT_FILES="$_kit_from_yaml"
kit_ok() { for f in $KIT_FILES; do [ -f "$TOOLS_DIR/$f" ] || return 1; done; return 0; }
if [ -d "$TOOLS_DIR" ] && [ "$FORCE" = 0 ]; then
  if ! kit_ok; then
    echo "检测到 $TOOLS_DIR 不完整（缺关键文件，可能为密钥放置目录或旧版布局）——自动降级为强制重取"
    FORCE=1
  elif ! (cd "$TOOLS_DIR" && sha256sum -c checksums.txt >/dev/null 2>&1); then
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
import io, json, os, sys, tarfile, urllib.request
ref, dest = sys.argv[1], sys.argv[2]
base = os.environ.get("GHCR_BASE", "https://ghcr.io")
BOOT = {"kit_pull.py", "pool_config.py", "pool_restore.py"}  # P0：kit_pull 顶层 import 闭包
# repo_path 去掉 registry host 前缀（与 kit_pull.py / pool_restore 同口径）
repo = ref.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[-1]
tag = ref.rsplit(":", 1)[1]
accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
def fetch(url, tok=None):
    req = urllib.request.Request(url, headers={"Accept": accept})
    if tok: req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
tok = fetch(base + "/token?service=ghcr.io&scope=repository:%s:pull" % repo)["token"]
man = fetch(base + "/v2/%s/manifests/%s" % (repo, tag), tok)
if "manifests" in man:
    cand = [m for m in man["manifests"] if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
    if len(cand) != 1: raise SystemExit("kit index 无法唯一定位平台层")
    man = fetch(base + "/v2/%s/manifests/%s" % (repo, cand[0]["digest"]), tok)
got = set()
for layer in man.get("layers", []):
    req = urllib.request.Request(base + "/v2/%s/blobs/%s" % (repo, layer["digest"]),
                                 headers={"Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=120) as r:
        raw = r.read()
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

if [ "$FORCE" = 1 ] || [ ! -d "$TOOLS_DIR" ]; then
  mkdir -p "$TOOLS_DIR"
  while :; do
    # T1：bootstrap 只取 kit_pull.py（最小引导），全量解包统一走 kit_pull.py（流式 + 单一实现）
    if kit_bootstrap "$IMG_REF" "$TOOLS_DIR" && \
       python3 "$TOOLS_DIR/kit_pull.py" "$IMG_REF" "$TOOLS_DIR"; then break; fi
    [ "$ASSUME_YES" = 1 ] && { echo "--yes: 工具包重取失败即退出"; exit 1; }
    ask "工具包拉取/解包失败，重试(r) 或 退出(q): " _a
    case "$_a" in r|R) continue ;; q|Q) exit 1 ;; *) echo "输入 r 重试 / q 退出" ;; esac
  done
  (cd "$TOOLS_DIR" && sha256sum -c checksums.txt) || echo "警告: checksums 校验未通过（跨机差异请忽略）"
  [ -f "$TOOLS_DIR/ctd-decoder" ] && chmod +x "$TOOLS_DIR/ctd-decoder" 2>/dev/null || true
  [ -f "$TOOLS_DIR/pool-installer.sh" ] && chmod +x "$TOOLS_DIR/pool-installer.sh" 2>/dev/null || true
  echo "工具已就绪: $TOOLS_DIR"
  # 密钥保留提示（M26-03：解包为合并拷贝，用户放置的 key 不受影响）
  if [ -f "$TOOLS_DIR/key.txt" ] || [ -f "$TOOLS_DIR/jwe.key" ]; then
    echo "密钥保留: $TOOLS_DIR 中的 key.txt / jwe.key 未被覆盖——加密仓可还原"
  fi
else
  echo "复用 $TOOLS_DIR（--force 重取）"
fi

echo "== [4/6] 仓库清单（本地快照优先，registry 回退）=="
# O5：复用目录可能残留上次运行的陈旧缓存清单——每次启动先清理，杜绝 stale 读取
rm -f "$TOOLS_DIR"/.groups.txt "$TOOLS_DIR"/.groups.err "$TOOLS_DIR"/.list-*.txt \
      "$TOOLS_DIR"/.list-owner-*.txt 2>/dev/null || true
# T7：清单读本地快照（manifests-excel-snapshot.json 随 kit 分发），不动态逐组拉 registry。
# 组全集仍走 registry --list-groups（1 次 API，判断哪些组实际有镜像，避免展示未发布组）。
SNAPSHOT_JSON="$TOOLS_DIR/manifests-excel-snapshot.json"
if [ -n "$GROUP_ARG" ]; then IFS=, read -ra POOL_GROUPS <<< "$GROUP_ARG"; else
  GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --list-groups > "$TOOLS_DIR/.groups.txt" 2>"$TOOLS_DIR/.groups.err" || {
    echo "组清单获取失败："; cat "$TOOLS_DIR/.groups.err"; exit 1; }
  mapfile -t POOL_GROUPS < "$TOOLS_DIR/.groups.txt"
fi
[ "$LIST_ONLY" = 1 ] && { echo "--list-only: 结束"; exit 0; }
declare -A GROUP_COUNTS=()
declare -A GROUP_REPOS=()
IDX=0
for g in "${POOL_GROUPS[@]}"; do
  IDX=$((IDX+1))
  # T7：优先快照派生清单；快照缺该组时回退 registry --list（离线 kit 无 API 亦可展示）。
  if [ -f "$SNAPSHOT_JSON" ] && PYTHONPATH="$TOOLS_DIR" python3 -c '
import sys
from pool_installer import snapshot_group_listing
rows = snapshot_group_listing(sys.argv[1], sys.argv[2])
open(sys.argv[3], "w", encoding="utf-8").write("\n".join(rows) + ("\n" if rows else ""))
' "$SNAPSHOT_JSON" "$g" "$TOOLS_DIR/.list-$g.txt" 2>/dev/null && [ -s "$TOOLS_DIR/.list-$g.txt" ]; then
    :  # 快照命中，.list-$g.txt 已写
  else
    GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" --image "manifests:$g" --list > "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true
  fi
  GROUP_COUNTS[$g]=$(grep -c "^  - " "$TOOLS_DIR/.list-$g.txt" 2>/dev/null || true)
  if [ "${GROUP_COUNTS[$g]}" = 0 ]; then
    echo "$IDX) $g（0 仓，清单获取失败）"
  else
    echo "$IDX) $g（${GROUP_COUNTS[$g]} 仓）"
  fi
done
if [ -n "$GROUP_ARG" ]; then
  IFS=, read -ra SELECTED <<< "$GROUP_ARG"; MULTI=0; [ "${#SELECTED[@]}" -gt 1 ] && MULTI=1
else
  # T3：owner 并入普通编号（排在组列表末尾 = N+1），删除特殊 0；与其它组组合时由编号越界自然拦截。
  OWNER_PICK=$(( ${#POOL_GROUPS[@]} + 1 ))
  echo "可选组（编号，可多选：空格分隔如 1 2 3）："
  echo "  $OWNER_PICK) owner——我的全部仓库（公开+私有，跨组收集，只能单独选）"
  while :; do
    ask "选择组编号: " picks
    case "$picks" in "") echo "不能为空，请重新输入"; continue ;; esac
    if [ "$picks" = "$OWNER_PICK" ]; then
      OWNER_PREFIX="$(echo "$IMAGE" | cut -d/ -f2)"
      echo "-- owner 模式：收集 $OWNER_PREFIX 名下全部仓库（by-owner XML 权威清单）--"
      # Q1/T5：owner 仓名从 by-owner/<owner>.xml（快照 name 列同源）读取，绕开线上 pools-manifest
      # origin 字段缺失导致的漏匹配（实测 36 vs 62）。XML 随 kit 分发；缺失即提示更新 kit，不留兼容层。
      OWNER_XML="$TOOLS_DIR/by-owner/$OWNER_PREFIX.xml"
      if [ ! -f "$OWNER_XML" ]; then
        echo "错误：owner 权威清单缺失 $OWNER_XML —— 请用最新 kit 重解包（--force）后重试" >&2
        continue
      fi
      OWNER_NAMES=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_owner_xml
print("\n".join(parse_owner_xml(open(sys.argv[1], encoding="utf-8").read())))' "$OWNER_XML")
      [ -n "$OWNER_NAMES" ] || { echo "错误：owner XML 未解析出任何仓名（$OWNER_XML）" >&2; continue; }
      # T4：owner 模式不再强制问 PAT——公开仓匿名可拉；私有仓加密层只需 JWE 私钥，PAT 仅回推时才需要。
      # 若确需 PAT（如后续回推私有仓），可在环境变量注入 GH_PAT，本流程不再交互索取。
      OWNER_LIST=""; OWNER_GROUPS=()
      for g in "${POOL_GROUPS[@]}"; do
        # 复用 [4/6] 已生成的 .list-$g.txt（快照派生或 registry 回退），按 owner 纯名白名单过滤——T7：不再逐组重拉 API
        gr=""
        while IFS= read -r nm; do
          [ -n "$nm" ] || continue
          echo "$OWNER_NAMES" | grep -Fxq "$nm" || continue
          OWNER_LIST="$OWNER_LIST $nm"; gr="$gr,$nm"
        done < <(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_listing
print("\n".join(parse_listing(open(sys.argv[1], encoding="utf-8").read())))' "$TOOLS_DIR/.list-$g.txt")
        if [ -n "$gr" ]; then
          OWNER_GROUPS+=("$g"); GROUP_REPOS[$g]="${gr#,}"
        fi
      done
      [ -n "$(echo "$OWNER_LIST" | tr -d ' ')" ] || { echo "owner 名下无池内仓库（XML 有仓但池镜像未覆盖）"; continue; }
      REPOS_ARG=$(echo "$OWNER_LIST" | tr ' ' '\n' | sed '/^$/d' | paste -sd, -)
      echo "owner 模式（Q1）：by-owner XML 白名单 $(echo "$OWNER_NAMES" | wc -l) 仓，池内命中 ${#OWNER_GROUPS[@]} 组 $(echo "$OWNER_LIST" | wc -w) 仓"
      echo "命中仓: $REPOS_ARG"
      SELECTED=("${OWNER_GROUPS[@]}"); MULTI=1 OWNER_MODE=1  # owner=跨组分段还原（每段只还原该组 owner 仓）
      # Q2/T2：交互流程不做逐仓勾选——每组直接全选该组 owner 仓（GROUP_REPOS 已按白名单预置）
      break
    fi
    SEL_JSON=$(GHCR_BASE="$GHCR_BASE" PYTHONPATH="$TOOLS_DIR" python3 -c 'import sys
from pool_installer import parse_group_selection
groups = [l.strip() for l in open(sys.argv[2], encoding="utf-8") if l.strip()]
r, e = parse_group_selection(sys.argv[1], groups)
print("\n".join(r) if r else "ERR:" + (e or "未知错误"))' "$picks" "$TOOLS_DIR/.groups.txt")
    case "$SEL_JSON" in ERR:*) echo "${SEL_JSON#ERR:}"; [ "$ASSUME_YES" = 1 ] && exit 1; continue ;; *) break ;; esac
  done
  if [ -n "${SEL_JSON:-}" ]; then  # owner 模式不经 SEL_JSON（SELECTED 已按有仓组设置）
    mapfile -t SELECTED <<< "$SEL_JSON"
    MULTI=0; [ "${#SELECTED[@]}" -gt 1 ] && MULTI=1
    [ "$MULTI" = 1 ] && echo "多组模式：${#SELECTED[@]} 组（整组还原）" || echo "当前组: ${SELECTED[0]}"
  fi
fi

_ok_sum=0
for GROUP in "${SELECTED[@]}"; do
  echo "-- $GROUP 组仓库清单（本地快照）--"
  cat "$TOOLS_DIR/.list-$GROUP.txt" 2>/dev/null || echo "（无缓存清单）"

  echo "== [5/6] 还原范围（T2：整组还原，installer 不暴露 --repos）=="
  # T2：installer 一律整组还原，不暴露 --repos 子集；owner 模式例外——REPOS_ARG 为
  # by-owner XML 白名单内部过滤结果（非用户传参），仍透传给底层 pool_restore/mirror。
  if [ -n "${OWNER_MODE:-}" ]; then
    REPOS_ARG="${GROUP_REPOS[$GROUP]:-}"
  else
    REPOS_ARG=""
  fi
  [ -n "$REPOS_ARG" ] && echo "本组还原范围: $REPOS_ARG（owner 白名单）" || echo "本组还原范围: 全组"
  GROUP_REPOS[$GROUP]="$REPOS_ARG"   # 每组范围留档（落位透传用）

  # K-3：JWE 私钥询问后移到选组之后——仅当本组还原范围含加密仓时才问；全 public 组不弹 key。
  # B4.2/E2：一次询问 key，不逐组重复弹窗——KEY_ASKED 一旦置 1（即使用户回车跳过）后续组不再问。
  if [ -z "$KEY_FOUND" ] && [ "${KEY_ASKED:-0}" = 0 ]; then
    _need_key=$(GHCR_BASE="$GHCR_BASE" python3 - "$TOOLS_DIR/.list-$GROUP.txt" "$REPOS_ARG" <<'PY'
import sys
names = set()
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("  - "):
        parts = line[4:].strip().split(" / ")
        nm, enc = parts[0].strip(), (parts[2].strip() if len(parts) > 2 else "")
        if enc == "加密":
            names.add(nm)
sel = [r.strip() for r in (sys.argv[2] or "").split(",") if r.strip()]
print("1" if (not sel or any(n in names for n in sel)) else "0")
PY
)
    if [ "$_need_key" = 1 ]; then
      echo "-- $GROUP 组还原范围含加密仓，需要 JWE 私钥（≠ GitHub PAT，见分层说明）--"
      # K-5：JWE 私钥只用于还原 ghcr 加密层；GitHub PAT 仅在用户显式选远端 manifest 或回推代码时按环境变量读取，本脚本不交互索取。
      echo "凭证分层：JWE 私钥(jwe.key/key.txt)=解 ghcr 加密镜像层；GitHub PAT=拉私有包/克隆远端 manifest/回推代码，二者互不可替代（本脚本不询问 PAT）。"
      KEY_ASKED=1   # B4.2：提示已触发即标记，后续组不再重复弹窗
      if [ "$ASSUME_YES" = 1 ]; then
        echo "非交互模式：--key-dir 未提供且还原范围含加密仓——将跳过加密仓、仅还原公开仓" >&2
      else
        while :; do
          ask "请输入 key 文件完整路径（JWE 私钥 jwe.key / key.txt；回车=本次不还原加密仓、仅还原公开仓）: " _kd
          [ -n "$_kd" ] || { echo "未提供密钥——本次仅可还原公开仓"; break; }
          KEY_FOUND=$(key_dir_probe "$_kd" || true)
          if [ -n "$KEY_FOUND" ]; then
            echo "密钥状态: 已就绪（只读引用 $KEY_FOUND）——加密仓可还原"
            break
          fi
          echo "该路径未找到 jwe.key / key.txt，无效，请重新输入（或回车跳过）"
        done
      fi
    else
      echo "-- $GROUP 组还原范围均为公开仓，无需 JWE 私钥（跳过密钥询问）--"
    fi
  fi

# ===== C3/Q2：manifest 对齐——默认引用本地 by-owner XML，去掉无必要的裸克隆 =====
# Q2：交互态默认直接引用 kit 内置的 by-owner/<owner>.xml 清单（还原产物与清单对齐），
# 不再为了「列 XML/分支」裸克隆一个 manifest 仓（重且易断）。仅当用户显式选 R 才走远端克隆。
MANIFEST_URL=""; MANIFEST_XML=""; MANIFEST_BRANCH=""
MANIFEST_GIT="$TOOLS_DIR/.manifest-ask.git"
_OWNER_PREFIX="$(echo "$IMAGE" | cut -d/ -f2)"
LOCAL_OWNER_XML="$TOOLS_DIR/by-owner/$_OWNER_PREFIX.xml"
if [ "$ASSUME_YES" = 0 ]; then
  echo "== manifest 对齐（repo mirror 布局）=="
  if [ -f "$LOCAL_OWNER_XML" ]; then
    echo "  0) 使用本地清单 by-owner/$_OWNER_PREFIX.xml（kit 内置，推荐，无需联网）"
  else
    echo "  0) 使用本地清单（未找到 $LOCAL_OWNER_XML，将不带清单对齐）"
  fi
  echo "  R) 远端 manifest 仓（需联网裸克隆，仅确需远端对齐时选）"
  while :; do
    ask "选择 [0=本地/R=远端，回车=0]: " MS
    [ -z "$MS" ] && MS=0
    case "$MS" in
      0)
        if [ -f "$LOCAL_OWNER_XML" ]; then
          MANIFEST_XML="by-owner/$_OWNER_PREFIX.xml"   # 相对 TOOLS_DIR，仅提示用；URL 留空=本地
          echo "manifest 对齐：使用本地 by-owner/$_OWNER_PREFIX.xml（不联网、不克隆）"
        else
          echo "manifest 对齐：无本地清单，产物保持池目录结构"
        fi
        break ;;
      R|r)
        # 显式远端：列候选仓 → 裸克隆 → 列 XML/分支（C3：仅此路径联网）
        echo "manifest 仓候选："
        _MCANDS=(); _mi=1
        for g in "${SELECTED[@]}"; do
          [ -f "$TOOLS_DIR/.list-$g.txt" ] || continue
          while IFS= read -r line; do
            case "$line" in "  - "*manifest*)
              nm=$(printf '%s' "$line" | sed 's/^  - \([^ ]*\).*/\1/')
              echo "  $_mi) $nm（池内）"; _MCANDS+=("$nm"); _mi=$((_mi+1)) ;;
            esac
          done < "$TOOLS_DIR/.list-$g.txt"
        done
        echo "  M) 手动输入 GitHub URL"
        while :; do
          ask "选择编号或输入 M: " MS
          [ -n "$MS" ] && break
          echo "不能为空，请重新输入"
        done
        if [ "$MS" = "M" ] || [ "$MS" = "m" ]; then
          MU=""
          while :; do ask "GitHub URL（如 https://github.com/org/manifests.git）: " MU; [ -n "$MU" ] && break; echo "不能为空"; done
          MANIFEST_URL="$MU"
        else
          [[ "$MS" =~ ^[0-9]+$ ]] || { echo "无效输入「$MS」"; continue; }
          nm=""
          [ "$MS" -ge 1 ] && [ "$MS" -le ${#_MCANDS[@]} ] && nm="${_MCANDS[$((MS-1))]}"
          [ -n "$nm" ] || { echo "编号越界，请重新选择"; continue; }
          MANIFEST_URL="https://github.com/$_OWNER_PREFIX/$nm.git"
        fi
        rm -rf "$MANIFEST_GIT"
        _clone_url="$MANIFEST_URL"
        [ -n "${GH_PAT:-}" ] && _clone_url="$(printf '%s' "$MANIFEST_URL" | sed "s#https://#https://x-access-token:$GH_PAT@#")"
        if git clone --bare --quiet "$_clone_url" "$MANIFEST_GIT" 2>/dev/null; then
          mapfile -t _XMLS < <(git -C "$MANIFEST_GIT" ls-tree --name-only HEAD '*.xml' 2>/dev/null)
          if [ "${#_XMLS[@]}" -eq 0 ]; then echo "该仓无 *.xml 清单文件，请换仓"; continue; fi
          echo "可用 XML 清单："; _xi=1; for x in "${_XMLS[@]}"; do echo "  $_xi) $x"; _xi=$((_xi+1)); done
          while :; do
            ask "选择 XML 编号: " MX
            [ -n "$MX" ] && [[ "$MX" =~ ^[0-9]+$ ]] && [ "$MX" -ge 1 ] && [ "$MX" -le ${#_XMLS[@]} ] && { MANIFEST_XML="${_XMLS[$((MX-1))]}"; break; }
            echo "无效编号，请重新输入"
          done
          mapfile -t _BRS < <(git -C "$MANIFEST_GIT" for-each-ref --format='%(refname:short)' refs/heads 2>/dev/null)
          echo "可用分支："; _bi=1; for b in "${_BRS[@]}"; do echo "  $_bi) $b"; _bi=$((_bi+1)); done
          while :; do
            ask "选择分支编号: " MB
            [ -n "$MB" ] && [[ "$MB" =~ ^[0-9]+$ ]] && [ "$MB" -ge 1 ] && [ "$MB" -le ${#_BRS[@]} ] && { MANIFEST_BRANCH="${_BRS[$((MB-1))]}"; break; }
            echo "无效编号，请重新输入"
          done
          echo "manifest 对齐：$MANIFEST_URL（$MANIFEST_XML @ $MANIFEST_BRANCH）"
          break
        else
          echo "manifest 仓克隆失败（URL 或权限问题）：$MANIFEST_URL —— 请重选"
          continue
        fi ;;
      *) echo "无效输入「$MS」，请输入 0 或 R" ;;
    esac
  done
else
  echo "（非交互模式：跳过 manifest 对齐问询，产物保持池目录结构）"
fi

echo "== [6/6] 还原与落位 =="
_KEYF=""
for _kd in "$KEY_FOUND" "$TOOLS_DIR"; do
  [ -f "$_kd/jwe.key" ] && { _KEYF="$_kd/jwe.key"; break; }
done
[ -f "$KEY_FOUND" ] && [ -z "$_KEYF" ] && _KEYF="$KEY_FOUND"
# M31-06 / K-1 / K-2：下载前按还原范围校验密钥；退出码 2=密钥不可用(终止)、3=缺 key(跳过加密仓)。
_CHECK_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --check-key --decoder "$TOOLS_DIR/$CTD")
[ -n "$REPOS_ARG" ] && _CHECK_ARGS+=(--repos "$REPOS_ARG")
[ -n "$_KEYF" ] && _CHECK_ARGS+=(--key "$_KEYF")
set +e
GHCR_BASE="$GHCR_BASE" python3 "$TOOLS_DIR/pool_restore.py" "${_CHECK_ARGS[@]}"
_check_rc=$?
set -e
case "$_check_rc" in
  0) : ;;  # 全 public 子集或试解通过
  3) echo "提示：$GROUP 组缺 JWE 私钥——本次跳过加密仓、仅还原公开仓（可用 --key-dir 提供密钥后重跑）" ;;
  *) echo "错误：$GROUP 组密钥校验未通过（密钥不可用/损坏）——终止（请核对密钥后重跑）"; exit 1 ;;
esac
RESTORE_ARGS=(--image "manifests:$GROUP" --meta "manifests:$GROUP-meta" --out "$TOOLS_DIR/restore/$GROUP" --jobs 4)
[ -n "$REPOS_ARG" ] && RESTORE_ARGS+=(--repos "$REPOS_ARG")
[ -n "$MANIFEST_URL" ] && RESTORE_ARGS+=(--manifest-url "$MANIFEST_URL" --manifest-xml "$MANIFEST_XML" --manifest-branch "$MANIFEST_BRANCH")
[ -n "$_KEYF" ] && RESTORE_ARGS+=(--key "$_KEYF" --decoder "$TOOLS_DIR/$CTD")
python3 "$TOOLS_DIR/pool_restore.py" "${RESTORE_ARGS[@]}"
  # C2：逐组小结仓数读 [4/6] 已缓存的清单，不再发第三次 registry --list API。
  _gok=${GROUP_COUNTS[$GROUP]:-0}
  echo "[$GROUP 逐组小结] 还原产物: $TOOLS_DIR/restore/$GROUP（仓数 $_gok，读本地缓存）"
  _ok_sum=$((_ok_sum+1))
done
echo "== 汇总：完成 $_ok_sum/${#SELECTED[@]} 组 =="
if [ "$ASSUME_YES" = 0 ]; then
  while :; do
    ask "是否将还原产物落位为裸仓（目标目录 $TOOLS_DIR/mirror/，repo file:// 可用）? [y/n，请输入]: " yn
    case "$yn" in y|Y|n|N) break ;; *) echo "无效，请输入 y 或 n";; esac
  done
else
  yn=y
fi
if [ -d "$MANIFEST_GIT" ]; then
  rm -rf "$TOOLS_DIR/restore/manifests.git"
  mv "$MANIFEST_GIT" "$TOOLS_DIR/restore/manifests.git"
  echo "manifest 仓已落盘: $TOOLS_DIR/restore/manifests.git"
fi
if [ "${yn:-n}" = y ]; then
  MIRROR_ROOT_ABS="$(cd "$TOOLS_DIR" && pwd)/mirror"
  for g in "${SELECTED[@]}"; do
    echo "-- 落位 $g 组（复用还原产物，零二次下载）--"
    _mr=()
    [ -n "${GROUP_REPOS[$g]:-}" ] && _mr=(--repos "${GROUP_REPOS[$g]}")
    python3 "$TOOLS_DIR/pool_mirror.py" --from-restore "$TOOLS_DIR/restore/$g" --mirror-root "$MIRROR_ROOT_ABS" --flat --fetch-base "file://$MIRROR_ROOT_ABS/" "${_mr[@]}"
    echo "落位完成[$g]: $MIRROR_ROOT_ABS/（清单 mirror-manifest.txt / pool-manifest.xml）"
  done
  echo "提示: repo 工具在 /mnt/...（Windows 挂载盘）内 init 会 PermissionError，建议在 WSL 原生目录（如 ~/）中使用 file:// manifest；单仓可直接："
  echo "  git clone file://$MIRROR_ROOT_ABS/<仓>.git"
  echo "落位为移动语义：还原目录 projects/ 已移空，裸仓仅保留 $MIRROR_ROOT_ABS 一份（单份拷贝）"
  echo "mirror 更新: 重新运行本安装器即可（拉取新日期 tag 后原子覆盖 $MIRROR_ROOT_ABS）"
  _push_owner="${POOL_OWNER:-$(echo "$IMAGE" | cut -d/ -f2)}"
  echo "本地仓回推远端: cd <仓> && git remote set-url origin https://github.com/$_push_owner/<仓>.git（凭据按 GitHub 惯例）后 git push"
fi
if [ "${yn:-n}" = y ]; then echo "完成。落位产物: $MIRROR_ROOT_ABS/（清单 mirror-manifest.txt）；还原清单: $TOOLS_DIR/restore/<组>/pools-manifest.json"; else echo "完成。还原产物: $TOOLS_DIR/restore/<组>/（未落位，可重跑选 y）"; fi
