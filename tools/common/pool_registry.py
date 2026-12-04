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
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir()]):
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
