import sys; from pathlib import Path; _CHAIN_DIRS = ('common', 'generate', 'sync', 'build', 'consume')
def _find_tools_root(script_path):
    p = Path(script_path).resolve().parent
    if p.parent.name == 'tools' and p.name in _CHAIN_DIRS: return p.parent
    if p.name == 'tools': return p
    return p
def repo_root(script_path=None):
    root = _find_tools_root(script_path or __file__)
    if root.name == 'tools': return root.parent
    return root
