"""_bootstrap —— 脚本分层后的 sys.path 兼容层。"""
import sys
from pathlib import Path

_CHAIN_DIRS = ("common", "generate", "sync", "build", "consume")

def _find_tools_root(script_path):
    p = Path(script_path).resolve().parent
    # 仓库内：脚本在 tools/<chain>/ 下 → parent 是 tools/，其下有多个 chain 子目录
    if p.parent.name == "tools" and p.name in _CHAIN_DIRS:
        return p.parent
    # 脚本直接在 tools/ 下（历史/兼容）
    if p.name == "tools":
        return p
    # kit 扁平分发：脚本同目录即根（无 chain 子目录）
    return p

def ensure_sys_path(script_path=None):
    root = _find_tools_root(script_path or __file__)
    candidates = [root]
    for d in _CHAIN_DIRS:
        child = root / d
        if child.is_dir():
            candidates.append(child)
    for c in candidates:
        s = str(c)
        if s not in sys.path:
            sys.path.insert(0, s)
    return root

def repo_root(script_path=None):
    root = _find_tools_root(script_path or __file__)
    if root.name == "tools":
        return root.parent
    return root
