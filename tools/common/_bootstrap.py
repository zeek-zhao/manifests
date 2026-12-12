import sys
from pathlib import Path
_CHAIN_DIRS = ("common", "generate", "sync", "build", "consume")
def _find_tools_root(script_path):
    p = Path(script_path).resolve().parent
    if p.parent.name == "tools" and p.name in _CHAIN_DIRS:
        return p.parent
    if p.name == "tools":
        return p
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
