import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
_kit_dirs = ("pool-tools", "__pycache__")
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir()
                          if p.is_dir() and p.name not in _kit_dirs]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
import os
CONFIG_PATH = _ROOT / "config" / "config.yaml"
def _load_yaml():
    try:
        import yaml
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except (ImportError, OSError, ValueError):
        return {}
_CFG = _load_yaml()
def _g(section, key, default):
    sec = _CFG.get(section) or {}
    val = sec.get(key)
    return default if val is None else val
GHCR_BASE = os.environ.get("GHCR_BASE") or _g("registry", "base", "https://ghcr.io")  # M23：installer 经 env 注入 mirror 前缀
TIMEOUT_TOKEN = int(_g("registry", "timeout_token", 30))    # registry token 交换（秒）
TIMEOUT_JSON = int(_g("registry", "timeout_json", 120))     # manifest/list JSON 拉取（秒）
TIMEOUT_BLOB = int(_g("registry", "timeout_blob", 600))     # blob 大对象下载（秒）
TIMEOUT_SYNC = int(_g("registry", "timeout_sync", 300))     # registry 副通道（packages API 等）（秒）
OWNER = os.environ.get("POOL_OWNER") or _g("owner", "name", "zeek-zhao")  # env POOL_OWNER 可覆写；脚本/镜像名/basic auth 共用
IMAGE_REPO = "ghcr.io/" + OWNER + "/manifests"  # F1：统一由 owner 派生，不再读写死的 registry.image_repo
KEEP_VERSIONS = int(_g("retention", "keep_versions", 3))     # cleanup_history 每组保留版本数（用户拍板：keep=3）
IMAGE_SPLIT_GB = float(_g("thresholds", "image_split_gb", 8.0))   # B20/R08：桶体积告警阈值（GB，仅告警）
REPO_MAX_GB = float(_g("thresholds", "repo_max_gb", 8.0))
BIG_PREFIX = "big-"
RESTORE_JOBS = int(_g("concurrency", "restore_jobs", 4))
MIRROR_JOBS = int(_g("concurrency", "mirror_jobs", 4))
REPO_SYNC_J = int(_g("concurrency", "repo_sync_j", 4))
BACKOFF_SECONDS = tuple(_g("retry", "backoff_seconds", (5, 15, 45, 90, 120)))  # 断连指数退避（秒）
GOPROXY = _g("build", "goproxy", "https://proxy.golang.org,direct")  # go run 代理（env GOPROXY 可覆写）
WORKBOOK = _g("paths", "workbook", "config/data/manifests.xlsx")
SNAPSHOT = _g("paths", "snapshot", "config/data/manifests-excel-snapshot.json")
MANIFEST_ROOT = _g("paths", "manifest_root", "manifests")
BUILD_CTX = _g("paths", "build_ctx", "out/pool")
JWE_PUBLIC_KEY = _g("paths", "jwe_public_key", "config/keys/jwe.pub")
JWE_PRIVATE_KEY_HINT = _g("paths", "jwe_private_key", "config/keys/jwe.key")
DECODER = _g("paths", "decoder", "ctd-decoder")
CONTAINERD_SOCKET = _g("paths", "containerd_socket", "/run/pool/containerd.sock")
CTR_ENC = _g("paths", "ctr_enc", "ctr-enc")
CRED_GITHUB_API_ENV = _g("credentials", "github_api_env", "GH_TOKEN")
CRED_GHCR_ENV = _g("credentials", "ghcr_env", "GH_PAT")
def cred_ghcr_env_name():
    return CRED_GHCR_ENV
def cred_ghcr_token():
    return os.environ.get(CRED_GHCR_ENV, "").strip()
def cred_api_env_name():
    return "%s（或 GITHUB_TOKEN）" % CRED_GITHUB_API_ENV
def cred_api_token():
    return (os.environ.get(CRED_GITHUB_API_ENV) or os.environ.get("GITHUB_TOKEN") or "").strip()
DATA_START_ROW = int(_g("manifest_gen", "data_start_row", 2))
def groups():
    return [str(x) for x in _g("lists", "groups", [])]
def lfs_repos():
    return [str(x) for x in _g("lists", "lfs_repos", [])]
def retired_images():
    val = _g("lists", "retired_images", None)
    if val is None:
        return ["smoke", "ai", "app", "blog", "devops"]
    return [str(x) for x in val]
_DEFAULT_PROXIES = [
    ("ghcr.nju.edu.cn", "南京大学镜像站（默认推荐）"),
    ("docker.m.daocloud.io", "DaoCloud 镜像站"),
    ("ghfast.top", "GhFast 加速"),
    ("docker.1ms.run", "1MS 镜像站"),
]
def proxy_candidates():
    items = _g("lists", "proxy_candidates", None)
    if not items:
        return list(_DEFAULT_PROXIES)
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append((str(item.get("host", "")), str(item.get("desc", ""))))
        elif isinstance(item, str):
            parts = item.split(None, 1)
            out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return [x for x in out if x[0]]
def kit_files():
    return [str(x) for x in _g("kit", "files", [])]
def installer_version():
    return str(_g("installer", "version", "v1.3"))
def kit_tag():
    return str(_g("installer", "kit_tag", "kit"))
def _repo_is_private(repo):
    return str((repo or {}).get("仓库属性", "")).strip() == "private"
def image_has_encrypted(repositories, image):
    for r in repositories or []:
        if str((r or {}).get("image", "")).strip() == image and _repo_is_private(r):
            return True
    return False
def image_encryption_map(repositories):
    out = {}
    for r in repositories or []:
        im = str((r or {}).get("image", "")).strip()
        if im:
            out[im] = out.get(im, False) or _repo_is_private(r)
    return out
