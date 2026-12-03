"""pool_config.py — 集中配置（审计整改 P1-2）

全池工具共享的常量与可调参数唯一来源。
禁止在各工具内重复定义同类常量；env 覆写仅在此模块发生。
"""
import os

# --- Registry 访问 ---
GHCR_BASE = os.environ.get("GHCR_BASE", "https://ghcr.io")  # M23：installer 经 env 注入 mirror 前缀
TIMEOUT_TOKEN = 30    # registry token 交换（秒）
TIMEOUT_JSON = 120    # manifest/list JSON 拉取（秒）
TIMEOUT_BLOB = 600    # blob 大对象下载（秒）
TIMEOUT_SYNC = 300    # registry 副通道（packages API 等）（秒）

# --- 历史保留 ---
KEEP_VERSIONS = 3     # cleanup_history 每组保留版本数（用户拍板：keep=3）
