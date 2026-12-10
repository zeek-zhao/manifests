"""pool_registry.py — 池清单 schema 校验（审计整改 P1-3）

validate_pools_manifest(man, require_sem=False) -> list[str] 错误列表（空=通过）。
消费方（build 产出前、mirror --from-restore 读入后）调用；有错即 raise，防
半截清单静默流入下游（F-41 教训：字段缺失曾致 owner 过滤 0 命中）。
"""
# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import re


def pure_name(entry):
    """tar/层内文件用的纯仓库名（无 owner、无 .git）。P2-6：命名口径单一事实源。"""
    raw = str(entry.get("name") or "")
    pure = raw.rsplit("/", 1)[-1]
    return pure[:-4] if pure.endswith(".git") else pure

class PoolError(RuntimeError):
    """pool 工具族领域异常基类（P2-8 统一领域异常；消息=用户可读文案）。"""


class DiskError(PoolError):
    """B20/R07：磁盘类领域异常（水位不足/ENOSPC）——映射退出码 rc=9。"""


class RepoLimitError(PoolError):
    """B20/R08：仓库/桶尺寸约束违规（单仓超上限、big-* 桶多仓）——映射退出码 rc=10。"""


BIG_PREFIX = "big-"


def is_big_image(image):
    """B20/R08：是否人工例外桶（big-<仓名>）——豁免单仓上限，且只允许 1 仓。"""
    return str(image or "").strip().startswith(BIG_PREFIX)


def assert_repo_within_limit(name, size_mb, max_gb):
    """B20/R08：单仓实测体积硬上限——超限即报错（不静默跳过、不自动拆桶）。

    人工处置：把该仓在 Excel image 列写 big-<仓名>（唯一例外桶），重新生成快照后单桶发布。
    """
    if float(size_mb or 0) <= float(max_gb) * 1024:
        return
    raise RepoLimitError(
        "仓库 %s 实测 %.2fGB 超过单仓上限 %.0fGB（rc=10）。处置：在 Excel image 列写 "
        "big-%s（唯一例外桶，仅 1 仓）后重新生成快照并单桶发布；或从池中移出该仓。"
        % (name, float(size_mb) / 1024.0, float(max_gb), pure_name({"name": name})))


def assert_big_bucket(image, entries):
    """B20/R08：big-* 例外桶只允许 1 仓（超限仓人工隔离，不允许当普通多仓桶用）。"""
    if not is_big_image(image):
        return
    if len(entries) != 1:
        raise RepoLimitError(
            "big-* 桶 %s 只能承载 1 仓，实际 %d 仓（rc=10）。处置：big-* 仅用于单仓超上限例外，"
            "其余仓请回到按规则派生的桶。" % (image, len(entries)))


HEX40 = re.compile(r"^[0-9a-f]{40}$")
_REQUIRED_TOP = ("group", "image", "format", "repos")
_ENTRY_REQUIRED = ("name", "path")


def validate_pools_manifest(man, require_sem=False):
    """返回错误列表；require_sem=True 时额外要求语义字段（sem_path/branch）。"""
    errs = []
    if not isinstance(man, dict):
        return ["清单不是对象（dict）"]
    for k in _REQUIRED_TOP:
        if k not in man:
            errs.append("缺少顶层键 %s" % k)
    repos = man.get("repos")
    if not isinstance(repos, list) or not repos:
        errs.append("repos 必须为非空数组")
        return errs
    seen = set()
    for i, r in enumerate(repos):
        if not isinstance(r, dict):
            errs.append("repos[%d] 不是对象" % i)
            continue
        for k in _ENTRY_REQUIRED:
            if not r.get(k):
                errs.append("repos[%d].%s 缺失或为空" % (i, k))
        name = r.get("name") or ""
        if name in seen:
            errs.append("repos[%d] 重名: %s" % (i, name))
        seen.add(name)
        head = r.get("head")
        if head and not HEX40.match(str(head)):
            errs.append("repos[%d].head 非 40 位十六进制: %r" % (i, head))
        if require_sem and not r.get("sem_path"):
            errs.append("repos[%d].sem_path 缺失（要求语义字段）" % i)
    return errs
