"""_bootstrap —— 脚本分层后的 sys.path 兼容层。

背景（R7/§7.1 脚本分五条链 + common）：
  仓库内脚本物理分布在 tools/<chain>/ 子目录，彼此裸名 import（from pool_config import ...），
  以兼容 kit 扁平分发（consumer-kit.yml 把脚本 cp 到同一 kit/ 目录裸名运行）。

本模块做一件事：把「脚本根」及其所有 <chain> 子目录加入 sys.path，使裸名 import 在
仓库内（多目录）与 kit 内（扁平目录）两种布局下都能工作。所有可执行脚本顶部调用
ensure_sys_path(__file__)，公共库模块（common/*）被 import 时也会经此保证兄弟可见。

不写任何配置/密钥，纯路径处理。
"""
import os
import sys
from pathlib import Path

_CHAIN_DIRS = ("common", "generate", "sync", "build", "consume")


def _find_tools_root(script_path):
    """从脚本位置向上定位 tools/ 根（仓库内）或脚本自身目录（kit 扁平）。"""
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
    """把脚本根 + 所有 chain 子目录加入 sys.path（幂等），返回脚本根 Path。"""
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
    """仓库根目录（tools/ 的父）；kit 扁平场景返回脚本根自身。"""
    root = _find_tools_root(script_path or __file__)
    if root.name == "tools":
        return root.parent
    return root
