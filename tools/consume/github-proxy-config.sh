#!/usr/bin/env bash
# github-proxy-config.sh — F-99e：GitHub 代理统一配置（全局 git insteadOf，替代已下线的 GIT_URL_PREFIX）
# 用法:
#   bash github-proxy-config.sh set   [代理主机] [代理key]   # 也可用环境变量 GITHUB_PROXY_HOST/GITHUB_PROXY_KEY
#   bash github-proxy-config.sh unset                        # 撤销本脚本写入的全部 insteadOf 条目
#   bash github-proxy-config.sh status                       # 查看当前生效条目（key 掩码显示）
# set 写入 5 条全局 insteadOf（真实 URL 不落盘改写，git 传输时自动重写）：
#   <H>/gh/<K>/https://github.com/                 → https://github.com/
#   <H>/api/<K>/https://api.github.com/            → https://api.github.com/
#   <H>/raw/<K>/https://raw.githubusercontent.com/ → https://raw.githubusercontent.com/
#   <H>/raw/<K>/https://gist.githubusercontent.com/ → https://gist.githubusercontent.com/
#   <H>/codeload/<K>/https://codeload.github.com/  → https://codeload.github.com/
# 安全: 代理 key 属敏感值——脚本不 echo 明文，不写入仓库任何文件；status 中掩码显示。
#       key 经命令行参数传入对本机其他进程可见（ps），介意者改用环境变量传入。
set -uo pipefail
usage() { sed -n '2,13p' "$0" >&2; exit "${1:-2}"; }

MARK="github-proxy"
# 掩码显示：代理路径里的 token 段（/gh/<K>/ 中的 <K> 等）替换为 ***
mask_one() { sed -E 's#(/[0-9A-Za-z_.-]*/)[^/]*/https#\1***/https#g'; }

# 计算本脚本应写的 5 条 config key；$1=H $2=K（stdout 逐行）
proxy_keys() { local H="$1" K="$2"
  printf '%s\n' \
    "url.$H/gh/$K/https://github.com/.insteadOf" \
    "url.$H/api/$K/https://api.github.com/.insteadOf" \
    "url.$H/raw/$K/https://raw.githubusercontent.com/.insteadOf" \
    "url.$H/raw/$K/https://gist.githubusercontent.com/.insteadOf" \
    "url.$H/codeload/$K/https://codeload.github.com/.insteadOf"
}

# 撤销本脚本写入过的条目（按 github-proxy.keys 记录清单），不碰用户自己的 insteadOf
do_unset() {
  mapfile -t KEYS < <(git config --global --get-all "$MARK.keys" 2>/dev/null)
  if [ "${#KEYS[@]}" -eq 0 ]; then echo "unset: 无本脚本写入的代理配置（github-proxy.keys 为空），跳过"; return 0; fi
  n=0
  for k in "${KEYS[@]}"; do
    git config --global --unset-all "$k" >/dev/null 2>&1 && n=$((n+1)) || echo "unset: 条目已不存在，跳过: $(printf '%s' "$k" | mask_one)" >&2
  done
  git config --global --remove-section "$MARK" >/dev/null 2>&1
  echo "unset-ok: 已撤销 $n 条 insteadOf（github-proxy 段已清理）"
}

case "${1:-}" in
  set) ;;
  unset) do_unset; exit $?;;
  status)
    if ! git config --global --get "$MARK.installed" >/dev/null 2>&1; then
      echo "status: 未配置（运行 set 后生效）"; exit 0; fi
    echo "== github-proxy 全局 insteadOf 生效条目（key 已掩码）=="
    mapfile -t KEYS < <(git config --global --get-all "$MARK.keys" 2>/dev/null)
    for k in "${KEYS[@]}"; do
      v="$(git config --global --get "$k" 2>/dev/null)" || v="(缺失)"
      printf '%s → %s\n' "$(printf '%s' "$k" | mask_one)" "$v"
    done
    exit 0;;
  -h|--help) usage 0;;
  *) echo "未知子命令: $1" >&2; usage 2;;
esac

H="${2:-${GITHUB_PROXY_HOST:-}}"; K="${3:-${GITHUB_PROXY_KEY:-}}"
[ -n "$H" ] || { echo "错误: 缺少代理主机（第 2 参数或 GITHUB_PROXY_HOST）" >&2; usage 2; }
[ -n "$K" ] || { echo "错误: 缺少代理 key（第 3 参数或 GITHUB_PROXY_KEY；也可用环境变量避免 ps 泄露）" >&2; usage 2; }
command -v git >/dev/null 2>&1 || { echo "错误: 需要 git" >&2; exit 2; }
H="${H%/}"   # 尾斜杠防呆

# 幂等重设：先撤销旧条目
do_unset >/dev/null 2>&1 || true

# 写入 5 条 insteadOf + 记录清单（key 本身不记录到 MARK 段，只记条目名）
fail=0; n=0
while IFS= read -r k; do
  if git config --global "$k" "https://github.com/" >/dev/null 2>&1 \
     && git config --global --add "$MARK.keys" "$k" >/dev/null 2>&1; then
    n=$((n+1))
  else
    fail=1; break
  fi
done < <(proxy_keys "$H" "$K")
if [ "$fail" = 1 ] || [ "$n" -ne 5 ]; then
  echo "错误: git config 写入失败（检查代理主机/key 是否含 git config 非法字符），已写入 $n 条" >&2
  do_unset >/dev/null 2>&1 || true
  exit 1
fi
git config --global "$MARK.installed" "1"

# 回读校验 5 条生效
ok=0
while IFS= read -r k; do
  v="$(git config --global --get "$k" 2>/dev/null)" && [ "$v" = "https://github.com/" ] && ok=$((ok+1))
done < <(git config --global --get-all "$MARK.keys" 2>/dev/null)
echo "set-ok: 5 条 insteadOf 已写入全局配置（proxy=$(printf '%s' "$H" | mask_one)，回读校验 $ok/5，运行 'status' 查看）"
[ "$ok" -eq 5 ] && exit 0 || exit 1
